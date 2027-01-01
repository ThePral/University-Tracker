"""Regression coverage for the v1.2 workspace and recovery features."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QSettings, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

import university_tracker_qt as tracker
from tracker_workspace import Bar, QuickSearch


def program(name, country="Italy", status=""):
    record = dict.fromkeys(tracker.HEADERS, "")
    record.update({"University": name, "Country": country, "Program Name": "Computer Science",
                   "Application Status": status, "Notes": "Research funding",
                   "Document Checklist": '[{"title":"CV","notes":"Two pages","ready":true}]'})
    return record


class StorageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.enterContext(patch.object(tracker, "data_root", return_value=self.folder))
        self.store = tracker.UniversityStore()
        self.store.records = [program("Padua")]
        self.store.save()

    def test_legacy_sheet_load_and_recycle_only_workbook(self):
        book = tracker.Workbook()
        book.active.append(["University", "Country", "Program Name", "Notes"])
        book.active.append(["Padua", "Italy", "Science", "Keep me"])
        book.save(self.store.legacy_path)
        book.close()
        self.store.records, self.store.trash = self.store.read_excel(self.store.legacy_path)
        self.assertEqual(self.store.records[0]["Favorite"], "")
        self.store.discard({0})
        self.store.save()
        self.store.load()
        self.assertFalse(self.store.records)
        self.assertEqual(len(self.store.trash), 1)
        self.assertEqual(self.store.recover({0}), 1)
        self.store.save()
        self.assertEqual(tracker.UniversityStore().records[0]["Notes"], "Keep me")

    def test_recovery_preserves_flags_and_notes_and_skips_conflicts(self):
        first = self.store.records[0]
        first["Pinned"] = first["Favorite"] = "Yes"
        self.store.records.append(program("Turin"))
        self.store.discard({0, 1})
        self.store.records.append(program("Turin"))
        self.store.save()
        self.store.load()
        self.assertEqual(self.store.recover({0, 1}), 1)
        self.store.save()
        saved = tracker.UniversityStore()
        self.assertEqual(saved.records[1], first)
        self.assertEqual(saved.trash[0]["University"], "Turin")

    def test_restore_keeps_the_current_workbook_even_if_backups_off(self):
        self.store.discard({0})
        self.store.save()
        earlier = self.store.snapshots()[0]
        self.store.frequency = "Off"
        self.store.restore_snapshot(earlier)
        self.assertEqual(self.store.records, [program("Padua")])
        self.assertEqual(self.store.trash, [])
        records, trash = self.store.read(self.store.snapshots()[0])
        self.assertEqual(records, [])
        self.assertEqual(trash[0]["University"], "Padua")

    def test_daily_policy_and_retention_leave_user_backups_alone(self):
        self.store.frequency = "Once a day"
        self.store.save()
        self.store.save()
        self.assertEqual(len(self.store.snapshots()), 1)
        manual = self.store.backups / "manual.xlsx"
        manual.write_bytes(b"user file")
        self.store.frequency = "Every save"
        self.store.retention = 2
        for i in range(3):
            self.store.records[0]["Notes"] = str(i)
            self.store.save()
        self.assertEqual(len(self.store.snapshots()), 2)
        self.assertEqual(manual.read_bytes(), b"user file")
        self.assertEqual(self.store.read(self.store.snapshots()[0])[0][0]["Notes"], "1")
        self.store.frequency = "Off"
        files = self.store.snapshots()
        self.store.save()
        self.assertEqual(files, self.store.snapshots())

    def test_reject_unrelated_backup_without_touching_original(self):
        self.store.save()
        book = tracker.Workbook()
        book.active.append(["Name", "Other"])
        book.save(self.store.snapshots()[0])
        book.close()
        before = self.store.path.read_bytes()
        with self.assertRaises(ValueError):
            self.store.restore_snapshot(self.store.snapshots()[0])
        self.assertEqual(before, self.store.path.read_bytes())
        self.assertEqual(self.store.records, [program("Padua")])


class WorkspaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.enterContext(patch.object(tracker, "data_root", return_value=root))
        settings = QSettings(str(root / "preferences.ini"), QSettings.Format.IniFormat)
        self.enterContext(patch.object(tracker, "QSettings", return_value=settings))
        store = tracker.UniversityStore()
        store.records = [program("Padua"), program("Pisa", status="Applied"), program("Bonn", "Germany")]
        store.save()
        self.window = self.open_window()

    def open_window(self):
        window = tracker.TrackerWindow()
        # Clean up Qt objects before the interpreter tears down QApplication.
        self.addCleanup(self.app.sendPostedEvents, None, QEvent.Type.DeferredDelete)
        self.addCleanup(window.deleteLater)
        self.addCleanup(window.close)
        window.show()
        self.app.processEvents()
        return window

    def test_star_pin_sort_filter_and_edit(self):
        w = self.window
        w.navigate("Applications")
        w.application_table.selectRow(1)
        w.flag_buttons["Favorite"].click()
        w.flag_buttons["Pinned"].click()
        w.sort_combo.setCurrentText("A–Z")
        w.refresh_applications()
        self.assertEqual(w.filtered[0][1]["University"], "Pisa")
        w.favorite_filter.click()
        self.assertEqual(len(w.filtered), 1)
        saved = tracker.UniversityStore().records[1]
        form = tracker.RecordDialog(w, saved)
        self.assertEqual(form.values()["Pinned"], "Yes")
        self.assertEqual(form.values()["Favorite"], "Yes")
        form.close()

    def test_deletion_save_failure_and_restore(self):
        w = self.window
        w.navigate("Applications")
        w.application_table.selectRow(0)
        self.enterContext(patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes))
        with patch.object(w.store, "snapshot", side_effect=PermissionError), \
                patch.object(QMessageBox, "critical") as error:
            w.delete_records()
            error.assert_called_once()
        self.assertEqual(w.store.trash, [])
        self.assertEqual(len(w.store.records), 3)
        w.application_table.selectRow(1)
        w.delete_records()
        w.navigate("Recycle bin")
        self.assertEqual(w.bin_table.rowCount(), 1)
        w.bin_table.selectRow(0)
        w.recover_button.click()
        self.assertEqual(w.bin_table.rowCount(), 0)
        self.assertEqual(len(tracker.UniversityStore().records), 3)

    def test_chart_drilldown_resets_other_filters(self):
        w = self.window
        w.search.setText("missing")
        w.favorite_filter.setChecked(True)
        rows = w.country_chart.findChildren(Bar)
        next(b for b in rows if b.name == "Germany").click()
        self.assertEqual(w.current_page, "Applications")
        self.assertEqual([r["University"] for _, r in w.filtered], ["Bonn"])
        w.navigate("Dashboard")
        next(b for b in w.stage_chart.findChildren(Bar) if b.name == "Unspecified").click()
        self.assertEqual(len(w.filtered), 2)

    def test_global_keyboard_search_ignores_local_filters(self):
        w = self.window
        w.search.setText("Italy")
        search = QuickSearch(w, w.store.records, w.pages)
        search.show()
        self.app.processEvents()
        search.query.setText("funding bonn")
        QTest.keyClick(search.query, Qt.Key.Key_Return)
        self.assertEqual(search.choice, 2)
        w.activateWindow()
        self.app.processEvents()

        def select_settings():
            dialog = self.app.activeModalWidget()
            if isinstance(dialog, QuickSearch):
                dialog.query.setText("settings")
                QTest.keyClick(dialog.query, Qt.Key.Key_Return)

        QTimer.singleShot(20, select_settings)
        QTest.keyClick(w, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(w.current_page, "Settings")

    def test_preferences_and_column_reset_survive_restart(self):
        w = self.window
        w.navigate("Applications")
        table = w.application_table
        table.horizontalHeader().moveSection(1, 0)
        table.setColumnWidth(0, 215)
        w.columns[table].show_column(2, False)
        w.theme_choice.setCurrentText("Dark")
        w.collapse.click()
        w.frequency.setCurrentText("Once a day")
        w.retention.setCurrentText("20")
        QTest.qWait(220)
        w.refresh_all()
        other = self.open_window()
        other.navigate("Applications")
        t = other.application_table
        self.assertTrue(other.dark and other.compact)
        self.assertEqual(other.store.frequency, "Once a day")
        self.assertEqual(other.store.retention, 20)
        self.assertEqual(t.columnWidth(0), 215)
        self.assertTrue(t.isColumnHidden(2))
        self.assertEqual(t.horizontalHeader().logicalIndex(0), 1)
        other.reset_columns()
        self.assertFalse(t.isColumnHidden(2))
        self.assertEqual(t.horizontalHeader().logicalIndex(0), 0)
