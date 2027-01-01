"""Isolated upgrade, recovery, attachment and Qt interaction tests."""
import json
import os
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEvent, QSettings
from PySide6.QtGui import QPainter, QPdfWriter
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

import university_tracker_qt as tracker
from tracker_documents import Preview, expiry_reminders
from tracker_schedule import PLAN, write_item


def program(name):
    record = dict.fromkeys(tracker.HEADERS, "")
    record.update({"University": name, "Country": "Italy", "Program Name": "Science",
                   "Favorite": "Yes", "Pinned": "Yes", "Notes": "=Literal\nسفارت",
                   "Document Checklist": '[{"title":"CV","notes":"PDF","ready":false}]'})
    write_item(record, "", dict(kind="Task", title="Submit CV", due="2028-01-10",
                                done=False, notes="", lead=3))
    return record


class LibraryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.object(tracker, "data_root", return_value=self.root))
        self.store = tracker.UniversityStore()
        self.file = self.root / "résumé.txt"
        self.file.write_bytes(b"original")

    def test_upgrade_once_preserves_excel_bin_planner_and_literal_text(self):
        s = self.store
        s.records = [program("Padua"), program("Bologna")]
        s.discard({1})
        path = self.root / "export.xlsx"
        s.export_excel(path)
        path.rename(s.legacy_path)
        original = s.legacy_path.read_bytes()
        saved = tracker.UniversityStore()
        self.assertEqual(saved.records, s.records)
        self.assertEqual(saved.trash, s.trash)
        self.assertTrue(saved.records[0][PLAN])
        self.assertEqual(saved.path.read_bytes()[:16], b"SQLite format 3\x00")
        saved.records[0]["University"] = "New name"
        saved.save()
        self.assertEqual(tracker.UniversityStore().records[0]["University"], "New name")
        self.assertEqual(original, s.legacy_path.read_bytes())
        with self.assertRaises(ValueError):
            saved.export_excel(s.legacy_path)

    def test_invalid_migration_leaves_source_and_creates_no_database(self):
        book = tracker.Workbook()
        book.active.append(["University", "Program Name", "Country", "Document Checklist"])
        book.active.append(["Padua", "Math", "Italy", "invalid"])
        book.save(self.store.legacy_path)
        book.close()
        before = self.store.legacy_path.read_bytes()
        with self.assertRaises(ValueError):
            self.store.load()
        self.assertFalse(self.store.path.exists())
        self.assertEqual(before, self.store.legacy_path.read_bytes())

    def test_shared_links_rename_bin_purge_and_unlink(self):
        s = self.store
        s.records = [program("Padua"), program("Bologna")]
        s.save()
        first, second = [r.uid for r in s.records]
        doc = s.attach([self.file], first)[0]
        s.link(doc, first, 0)
        s.link(doc, second)
        tasks = json.loads(s.records[0]["Document Checklist"])
        token = tasks[0]["token"]
        tasks[0]["title"] = "Updated CV"
        s.records[0]["Document Checklist"] = json.dumps(tasks)
        s.records[0]["Program Name"] = "Mathematics"
        s.discard({0})
        s.save()
        s.load()
        self.assertCountEqual(s.documents()[0]["links"], [(first, token), (second, "")])
        s.recover({0})
        s.save()
        self.assertEqual(s.records[-1].uid, first)
        s.records[-1]["Document Checklist"] = ""
        s.save()
        self.assertIn((first, ""), s.documents()[0]["links"])
        s.unlink(doc, second, "")
        s.discard({1})
        s.trash.clear()
        s.save()
        self.assertFalse(s.documents()[0]["links"])
        self.assertEqual(s.contents(doc, 1), b"original")

    def test_self_contained_backup_and_restore_to_new_machine(self):
        s = self.store
        s.records = [program("Padua")]
        s.save()
        uid = s.records[0].uid
        doc = s.attach([self.file], uid)[0]
        self.file.write_bytes(b"revision")
        s.add_version(doc, self.file)
        self.file.unlink()
        s.update_document(doc, "My CV", "CV", "2028-01-23")
        backup = self.root / "manual.sqlite3"
        s.backup(backup)
        s.delete_document(doc)
        self.assertEqual(s.documents(), [])
        s.restore_snapshot(s.snapshots()[0])
        self.assertEqual(s.contents(doc, 2), b"revision")
        with patch.object(tracker, "data_root", return_value=self.root / "new"):
            target = tracker.UniversityStore()
            target.restore(backup)
            target.load()
            self.assertEqual(s.documents(), target.documents())
            self.assertEqual(target.records[0].uid, uid)
            self.assertEqual(target.contents(doc, 1), b"original")
            self.assertEqual(target.contents(doc, 2), b"revision")
            self.assertEqual(target.documents()[0]["links"], [(uid, "")])

    def test_invalid_document_restore_rolls_back_all_tables(self):
        s = self.store
        doc = s.attach([self.file])[0]
        backup = self.root / "damaged.sqlite3"
        s.backup(backup)
        with closing(sqlite3.connect(backup)) as db, db:
            db.execute("DELETE FROM versions")
        s.records = [program("Rome")]
        s.save()
        with self.assertRaisesRegex(ValueError, "Missing document"):
            s.restore(backup)
        s.load()
        self.assertEqual(len(s.records), 1)
        self.assertEqual(s.records[0]["University"], "Rome")
        self.assertEqual(s.contents(doc, 1), b"original")

    def test_failed_batch_stale_window_and_failed_snapshot(self):
        s = self.store
        with patch("tracker_storage.MAX_FILE", 2), self.assertRaises(ValueError):
            s.attach([self.file])
        self.assertFalse(s.path.exists())
        s.attach([self.file])
        second = tracker.UniversityStore()
        with self.assertRaises(ValueError):
            s.attach([self.file, self.root / "missing"])
        self.assertEqual(len(s.documents()), 1)
        with patch.object(s, "snapshot", side_effect=PermissionError), self.assertRaises(PermissionError):
            s.delete_document(s.documents()[0]["id"])
        self.assertEqual(len(s.documents()), 1)
        s.attach([self.file])
        with self.assertRaisesRegex(ValueError, "Reload"):
            second.save()
        self.assertEqual(len(tracker.UniversityStore().documents()), 2)

    def test_reminder_window_due_day_and_deduplication(self):
        today = date.today()
        doc = {"id": "id", "name": "Test", "expires": (today + timedelta(days=2)).isoformat()}
        self.assertFalse(dict(expiry_reminders([doc], today, 1, set())))
        sent = dict(expiry_reminders([doc], today, 2, set()))
        self.assertEqual(len(sent), 1)
        self.assertFalse(dict(expiry_reminders([doc], today, 2, sent)))
        self.assertTrue(dict(expiry_reminders([doc], today + timedelta(days=2), 2, sent)))
        self.assertFalse(dict(expiry_reminders([doc], today + timedelta(days=3), 2, sent)))

    def test_pdf_page_and_application_workflow(self):
        app = QApplication.instance() or QApplication([])
        settings = QSettings(str(self.root / "prefs.ini"), QSettings.Format.IniFormat)
        self.enterContext(patch.object(tracker, "QSettings", return_value=settings))
        self.store.records = [program("Padua")]
        self.store.save()
        window = tracker.TrackerWindow()
        def cleanup():
            window.close()
            window.deleteLater()
            app.sendPostedEvents(None, QEvent.Type.DeferredDelete)

        self.addCleanup(cleanup)
        window.show()
        docs = window.documents
        docs.open_program(window.store.records[0].uid)
        app.processEvents()
        docs.add_files([self.file])
        self.assertEqual(docs.links.count(), 1)
        self.assertEqual(docs.files.count(), 1)
        pdf = self.root / "sample.pdf"
        writer = QPdfWriter(str(pdf))
        painter = QPainter(writer)
        painter.drawText(100, 200, "Sample")
        painter.end()
        del writer
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(pdf), "")):
            docs.add_version()
        self.assertEqual(docs.history.count(), 2)
        self.assertEqual(docs.filename.text(), pdf.name)
        dialog = Preview(window, pdf.name, window.store.contents(docs.current()["id"], 2))
        dialog.show()
        app.processEvents()
        self.assertEqual(dialog.view.document().pageCount(), 1)
        dialog.close()
        dialog.deleteLater()
        app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        docs.history.setCurrentIndex(1)
        target = self.root / "copy.txt"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(target), "")):
            docs.export()
        self.assertEqual(target.read_bytes(), b"original")
        record = window.store.records[0].copy()
        record["University"] = "New name"
        window._replace_record(0, dict(record))
        self.assertIn("New name", docs.links.item(0).text())
        docs.unlink()
        self.assertEqual(docs.files.count(), 0)
        docs.open_program(None)
        self.assertEqual(docs.files.count(), 1)
        docs.search.setText("sample.pdf")
        self.assertEqual(docs.files.count(), 1)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            docs.delete()
        self.assertFalse(window.store.documents())
