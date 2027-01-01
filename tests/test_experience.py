"""Two independent local profiles, real SQLite copies and offscreen insights."""
import csv
from datetime import date, timedelta
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEvent, QLockFile, QSettings
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

import university_tracker_qt as t
from tracker_budget import BUDGET, draft, serialize
from tracker_decision import DEFAULT_WEIGHTS
from tracker_insights import analyze, breakdown, bucket, finances, overview
from tracker_schedule import schedule, write_item
from tracker_sync import FolderSync, SHARED_FILE
from tracker_sync_ui import SyncDialog

TODAY = date(2027, 1, 1)
PROFILE = {"GPA": "3.5", "GPA scale": "4", "IELTS": "7"}


def program(name, stage="Researching", country="Italy"):
    record = dict.fromkeys(t.HEADERS, "")
    record.update({"University": name, "Country": country, "Program Name": "Physics",
                   "Minimum GPA": "3", "GPA Scale": "4", "IELTS Requirement": "6.5",
                   "GRE Requirement": "Optional", "Priority": "High", "Research Fit": "Excellent",
                   "Application Status": stage,
                   "Document Checklist": '[{"title":"CV","ready":false,"notes":""}]'})
    return t.Program(record)


class TwoProfiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "Shared"
        self.folder.mkdir()
        self.target = self.folder / SHARED_FILE
        self.settings = QSettings(str(self.root / "prefs.ini"), QSettings.Format.IniFormat)
        with patch.object(t, "data_root", return_value=self.root / "one"):
            self.a = t.UniversityStore()
        with patch.object(t, "data_root", return_value=self.root / "two"):
            self.b = t.UniversityStore()
        self.a.records = [program("Padua")]
        self.a.save()
        self.first = FolderSync(self.a, self.settings)
        self.second = FolderSync(self.b, self.settings)

    def publish(self):
        self.first.sync(self.first.preview(self.folder), "Publish")

    def receive(self):
        self.second.sync(self.second.preview(self.folder), "Receive")

    def test_round_trip_including_trash_versions_and_checklist_links(self):
        self.a.records.append(program("Bonn"))
        self.a.discard({1})
        self.a.save()
        path = self.root / "cv.txt"
        path.write_bytes(b"v1")
        doc = self.a.attach([path])[0]
        self.a.link(doc, self.a.records[0].uid, 0)
        path.write_bytes(b"v2")
        self.a.add_version(doc, path)
        self.publish()
        self.assertEqual(self.second.folder(), "")
        self.assertEqual(self.second.preview(self.folder).actions, ("Receive",))
        self.receive()
        self.assertEqual(self.second.preview(self.folder).actions, ())
        self.assertEqual(self.b.trash, self.a.trash)
        self.assertEqual(self.b.documents(), self.a.documents())
        self.assertEqual(self.b.contents(doc, 2), b"v2")
        self.b.records[0]["Notes"] = "New on second device"
        self.b.save()
        self.assertEqual(self.second.preview(self.folder).actions, ("Publish",))
        self.second.sync(self.second.preview(self.folder), "Publish")
        self.assertEqual(self.first.preview(self.folder).actions, ("Receive",))
        self.a.frequency = "Off"
        self.first.sync(self.first.preview(self.folder), "Receive")
        self.assertEqual(self.a.records, self.b.records)
        self.assertEqual(self.a.read(self.a.snapshots()[0])[0][0]["Notes"], "")
        self.assertEqual(self.first.preview(self.folder).actions, ())
        self.first.disconnect()
        self.assertEqual(self.first.folder(), "")
        self.assertTrue(self.target.exists())
        self.assertTrue(self.second.folder())

    def test_conflict_preserves_previous_copy_and_detects_stale_preview(self):
        self.publish()
        self.receive()
        self.b.records[0]["Notes"] = "Local"
        self.b.save()
        preview = self.second.preview(self.folder)
        self.a.records[0]["Notes"] = "Shared"
        self.a.save()
        self.publish()
        with self.assertRaisesRegex(ValueError, "changed"):
            self.second.sync(preview, "Publish")
        conflict = self.second.preview(self.folder)
        self.assertEqual(set(conflict.actions), {"Publish", "Receive"})
        self.assertEqual(list(conflict.differences()), [("Different", "Padua · Physics · Italy")])
        self.second.sync(conflict, "Publish")
        previous = list((self.folder / "Previous copies").glob("*.sqlite3"))
        self.assertIn("Shared", [self.a.read(path)[0][0]["Notes"] for path in previous])
        self.assertEqual(self.a.read(self.target)[0][0]["Notes"], "Local")

    def test_diff_includes_document_revisions_and_new_program(self):
        path = self.root / "cv.txt"
        path.write_bytes(b"original")
        doc = self.a.attach([path])[0]
        self.publish()
        self.receive()
        self.a.records.append(program("Rome"))
        self.a.save()
        self.a.add_version(doc, path)
        self.publish()
        changes = list(self.second.preview(self.folder).differences())
        self.assertIn(("Different", "File · cv.txt"), changes)
        self.assertIn(("Only shared", "Rome · Physics · Italy"), changes)

    def test_busy_and_interrupted_transfer_preserve_both_databases(self):
        self.publish()
        self.a.records[0]["Notes"] = "Keep me"
        self.a.save()
        preview = self.first.preview(self.folder)
        lock = QLockFile(str(self.folder / ".UniversityTracker.lock"))
        self.assertTrue(lock.tryLock(0))
        try:
            with self.assertRaisesRegex(ValueError, "busy"):
                self.first.sync(preview, "Publish")
        finally:
            lock.unlock()
        with patch.object(self.a, "backup", side_effect=OSError("full")), self.assertRaises(OSError):
            self.first.sync(preview, "Publish")
        self.assertEqual(self.a.read(self.target)[0][0]["Notes"], "")
        self.assertEqual(self.a.read(self.a.path)[0][0]["Notes"], "Keep me")
        self.assertEqual(self.first.preview(self.folder).actions, ("Publish",))

    def test_invalid_sources_and_live_folder_are_blocked(self):
        with self.assertRaises(ValueError):
            self.first.preview(self.a.folder)
        self.target.write_bytes(b"unrelated")
        with self.assertRaises(sqlite3.DatabaseError):
            self.first.preview(self.folder)
        self.assertEqual(self.target.read_bytes(), b"unrelated")
        (self.folder / "UniversityTracker-sync conflict.sqlite3").touch()
        with self.assertRaisesRegex(ValueError, "extra"):
            self.first.preview(self.folder)

    def test_wrong_revision_receive_aborts_without_replacing_local_data(self):
        self.publish()
        self.b.records.append(program("Rome"))
        self.b.save()
        with self.assertRaisesRegex(ValueError, "changed"):
            self.b.restore(self.target, expected_revision="outdated")
        self.b.load()
        self.assertEqual(self.b.records[0]["University"], "Rome")

    def test_stale_local_window_and_unapproved_direction(self):
        self.publish()
        with self.assertRaises(ValueError):
            self.first.sync(self.first.preview(self.folder), "Publish")
        with patch.object(t, "data_root", return_value=self.root / "one"):
            t.UniversityStore().save()
        with self.assertRaisesRegex(ValueError, "Reload"):
            self.first.preview(self.folder)


class Analysis(unittest.TestCase):
    def test_counts_decisions_and_missing_denominators(self):
        records = [program("A", "Applied"), program("B", "Accepted"), program("C", "Rejected"),
                   program("D", "Waitlisted"), program("E", "Withdrawn")]
        self.assertEqual(overview(records), (5, 4, 1, 2, 0, 5))
        self.assertEqual(breakdown(records, "Country")[0][-2:], ["50%", "0%"])
        records[0]["Document Checklist"] = ""
        self.assertEqual(breakdown(records[:1], "Country")[0][-2:], ["—", "—"])
        self.assertEqual(breakdown([], "Country"), [])

    def test_medians_and_funding_coverage_separate_currencies(self):
        records = [program("A"), program("B"), program("C")]
        for r, code, tuition in zip(records, ("EUR", "EUR", "USD"), (200, 600, 1000)):
            p = draft(r)
            p["currency"] = code
            for key in ("tuition", "living", "other", "fee", "stipend", "grant"):
                p[key]["amount"] = "0"
            p["tuition"]["amount"] = str(tuition)
            p["grant"].update(state="Confirmed", amount="400")
            r[BUDGET] = serialize(p)
        self.assertEqual(finances(records), [["EUR", "2", "100.00", "75%", "0.00"],
                                            ["USD", "1", "600.00", "40%", "0.00"]])

    def test_workload_boundaries_expiry_and_filtered_indices(self):
        self.assertEqual([bucket(i) for i in (-1, 0, 7, 8, 30, 60, 61, None)],
                         ["Overdue", "Today", "1–7 days", "8–30 days", "8–30 days", "31–60 days", "Later", "Undated"])
        records = [program("A"), program("B"), program("C", "Rejected")]
        for record in records:
            record["Application Deadline"] = TODAY.isoformat()
            write_item(record, "", dict(kind="Task", title="Finished", due=TODAY.isoformat(),
                                        notes="", done=True, lead=1))
        events, _ = schedule(records, t.parse_deadline, t.TERMINAL)
        docs = [{"name": "English score", "expires": TODAY.isoformat(), "links": [(records[1].uid, "")]}]
        workload, _, advice, ranked, _ = analyze(records, {1, 2}, events, docs, PROFILE, DEFAULT_WEIGHTS, TODAY)
        self.assertEqual(workload, {"Today": 1})
        self.assertEqual({a.index for a in advice}, {1})
        self.assertEqual(advice[0].urgency, 0)
        self.assertIn("Renew English score", [a.action for a in advice])
        self.assertEqual([row[0].uid for row in ranked], [records[1].uid])

    def test_saved_weight_changes_first_choice_and_excludes_ineligible_or_past(self):
        records = [program("A"), program("B"), program("C"), program("D"), program("E", "Applied")]
        records[0]["Priority"] = "Low"
        records[1]["Research Fit"] = "Poor"
        records[2]["Minimum GPA"] = "3.9"
        records[3]["Application Deadline"] = (TODAY - timedelta(days=1)).isoformat()
        events, _ = schedule(records, t.parse_deadline, t.TERMINAL)
        for key, expected in (("Research fit", "A"), ("Priority", "B")):
            weights = dict.fromkeys(DEFAULT_WEIGHTS, 0)
            weights[key] = 100
            _, _, advice, matches, _ = analyze(records, set(range(5)), events, [], PROFILE, weights, TODAY)
            self.assertEqual(len(matches), 2)
            self.assertEqual(matches[0][0]["University"], expected)
            self.assertTrue(any(a.index == 2 and a.action == "Check GPA" for a in advice))


class ExperienceUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.object(t, "data_root", return_value=self.root))
        prefs = QSettings(str(self.root / "test.ini"), QSettings.Format.IniFormat)
        self.enterContext(patch.object(t, "QSettings", return_value=prefs))
        for key, value in PROFILE.items():
            prefs.setValue("eligibility/" + key, value)
        store = t.UniversityStore()
        store.records = [program("Padua"), program("Bonn", country="Germany"), program("Pisa")]
        store.save()
        self.window = t.TrackerWindow()
        self.addCleanup(self.app.sendPostedEvents, None, QEvent.Type.DeferredDelete)
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.close)
        self.window.show()
        self.app.processEvents()

    def test_filters_navigation_and_csv(self):
        w = self.window
        w.show_next_steps()
        view = w.insights
        self.assertEqual(view.tabs.currentIndex(), 3)
        view.filters["Country"].setCurrentText("Italy")
        self.assertEqual(len(view.selected), 2)
        self.assertEqual({a.index for a in view.advice}, {0, 2})
        target = self.root / "report.csv"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(target), "")):
            view.export()
        with target.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.reader(stream))
        self.assertTrue(any("Padua" in str(row) for row in rows))
        self.assertFalse(any("Bonn" in str(row) for row in rows))
        view.compare_matches()
        self.assertEqual(w.current_page, "Compare")
        self.assertEqual({r["University"] for r in w.comparison_records()}, {"Pisa", "Padua"})

    def test_sync_requires_confirmation_and_disconnect_retains_copy(self):
        dialog = SyncDialog(self.window)
        folder = self.root / "sync"
        folder.mkdir()
        dialog.folder = str(folder)
        dialog.inspect()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            dialog.transfer("Publish")
        self.assertFalse((folder / SHARED_FILE).exists())
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            dialog.transfer("Publish")
        self.assertEqual(dialog.status.text(), "Up to date")
        dialog.disconnect()
        self.assertTrue((folder / SHARED_FILE).exists())
        self.assertFalse(dialog.service.folder())
