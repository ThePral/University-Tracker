"""Calendar, board and reminder workflows using an isolated v1.3 workbook."""
import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QSettings, Qt, QTimer, QPoint
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

import university_tracker_qt as tracker
from tracker_planner import ItemEditor, as_qdate
from tracker_schedule import (
    ALERT, PLAN, Event, calendar_file, read_items, reminder_batch, schedule, write_item,
)


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        self.today = date(2027, 1, 1)
        self.item = Event(0, "abc", "Università · MSc", "Task", "Send CV", self.today,
                          "Paris, France; proof\n" + "ترجمه" * 50, False, -2)

    def test_alert_window_and_deduplication(self):
        before = self.today - timedelta(days=5)
        self.assertFalse(reminder_batch([self.item], before, 3, set()))
        sent = set(reminder_batch([self.item], before, 7, set()))
        self.assertEqual(len(sent), 1)
        self.assertFalse(reminder_batch([self.item], before + timedelta(days=1), 7, sent))
        self.assertTrue(reminder_batch([self.item], self.today, 7, sent))
        self.assertFalse(reminder_batch([self.item], self.today + timedelta(days=1), 7, set()))

    def test_calendar_escape_fold_alarm_and_skip(self):
        from dataclasses import replace
        events = [self.item, replace(self.item, done=True), replace(self.item, due=None),
                  replace(self.item, key="xyz", lead=-1)]
        data = calendar_file(events, 3)
        for line in data.split(b"\r\n"):
            self.assertLessEqual(len(line), 75)
            line.decode()
        unfolded = data.replace(b"\r\n ", b"").decode()
        self.assertIn("DTSTART;VALUE=DATE:20270101", unfolded)
        self.assertIn("Paris\\, France\\; proof\\n" + "ترجمه"*50, unfolded)
        self.assertEqual(unfolded.count("BEGIN:VEVENT"), 2)
        self.assertEqual(unfolded.count("BEGIN:VALARM"), 1)
        self.assertIn("TRIGGER:-P3D", unfolded)
        self.assertIn(self.item.uid(), unfolded)
        self.assertEqual(len(reminder_batch(events, self.today, 0, set())), 1)

    def test_corrupt_plan_is_reported_and_not_overwritten(self):
        record = {PLAN: "[bad", "University": "Example", "Application Deadline": "2027-02-03"}
        events, errors = schedule([record], tracker.parse_deadline, tracker.TERMINAL)
        self.assertEqual(len(events), 1)
        self.assertTrue(errors)
        with self.assertRaises(ValueError):
            tracker.validate_cells(record)
        with self.assertRaises(ValueError):
            write_item(record, "", {})
        self.assertEqual(record[PLAN], "[bad")


class PlannerUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.enterContext(patch.object(tracker, "data_root", return_value=root))
        self.settings = QSettings(str(root / "settings.ini"), QSettings.Format.IniFormat)
        self.enterContext(patch.object(tracker, "QSettings", return_value=self.settings))
        store = tracker.UniversityStore()
        self.today = date.today()
        for name in ("Padua", "Pisa"):
            record = dict.fromkeys(tracker.HEADERS, "")
            record.update({"Country": "Italy", "University": name, "Program Name": "MSc",
                           "Application Status": "Researching", "Application Deadline": self.today.isoformat()})
            store.records.append(record)
        store.save()
        self.w = tracker.TrackerWindow()
        # Clean up Qt objects before the interpreter tears down QApplication.
        self.addCleanup(self.app.sendPostedEvents, None, QEvent.Type.DeferredDelete)
        self.addCleanup(self.w.deleteLater)
        self.addCleanup(self.w.close)
        self.w.resize(1200, 740)
        self.w.show()
        self.w.navigate("Calendar")
        self.planner = self.w.planner
        self.app.processEvents()

    def add_task(self, undated=False):
        dialog = ItemEditor(self.w, None, self.today)
        dialog.show()
        dialog.title.setText("Send transcript")
        dialog.program.setCurrentIndex(1)
        dialog.undated.setChecked(undated)
        dialog.accept()
        self.assertTrue(dialog.result())

    def test_modal_create_cancel_edit_and_restore_task(self):
        def create():
            dialog = self.app.activeModalWidget()
            dialog.title.setText("Research scholarship")
            dialog.kind.setCurrentText("Scholarship")
            dialog.due.setDate(as_qdate(self.today + timedelta(days=4)))
            dialog.mode.setCurrentText("Custom")
            dialog.days.setValue(2)
            dialog.accept()

        QTimer.singleShot(0, create)
        self.planner.add_item()
        self.assertEqual(self.planner.selected, self.today + timedelta(days=4))
        event = self.planner.current()
        self.assertEqual((event.kind, event.lead), ("Scholarship", 2))
        edit = ItemEditor(self.w, event, self.today)
        edit.title.setText("Discard")
        edit.reject()
        self.assertEqual(self.w.deadline_table.rowCount(), 3)
        self.assertEqual(self.w.dashboard_table.rowCount(), 3)
        self.planner.toggle_done()
        self.assertEqual(self.w.deadline_table.rowCount(), 2)
        self.planner.include_done.click()
        self.assertTrue(self.planner.current().done)
        self.planner.toggle_done()
        store = tracker.UniversityStore()
        data = store.records[0][PLAN]
        self.assertEqual(read_items(data)[0]["title"], "Research scholarship")
        self.assertFalse(read_items(data)[0]["done"])
        form = tracker.RecordDialog(self.w, store.records[0])
        self.assertEqual(form.values()[PLAN], data)
        form.close()
        store.discard({0})
        store.save()
        store.load()
        store.recover({0})
        self.assertEqual(store.records[-1][PLAN], data)

    def test_undated_task_edit_delete_and_failed_save(self):
        self.add_task(True)
        self.w.show_tasks()
        self.assertIsNone(self.planner.current().due)
        self.assertEqual(self.w.deadline_table.rowCount(), 2)
        with patch.object(self.w.store, "save", side_effect=PermissionError), \
                patch.object(QMessageBox, "critical") as error:
            self.planner.toggle_done()
            error.assert_called_once()
        self.assertFalse(self.planner.current().done)
        edit = ItemEditor(self.w, self.planner.current(), self.today)
        edit.undated.setChecked(False)
        edit.accept()
        self.assertEqual(self.w.deadline_table.rowCount(), 3)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            self.planner.remove()
        self.assertFalse(tracker.UniversityStore().records[1][PLAN])

    def test_primary_reminder_and_notifications(self):
        dialog = ItemEditor(self.w, self.w.events[0], self.today)
        dialog.show()
        dialog.notes.setPlainText("Remember passport")
        dialog.mode.setCurrentText("Off")
        dialog.accept()
        record = tracker.UniversityStore().records[0]
        self.assertEqual(record[ALERT], "-1")
        self.assertEqual(record["Deadline Reminder"], "Remember passport")
        with patch.object(self.w.tray, "isVisible", return_value=True), \
                patch.object(self.w.tray, "showMessage") as notify:
            self.w.check_reminders()
            self.w.check_reminders()
            notify.assert_called_once()
            self.assertIn("Pisa", notify.call_args.args[1])
            self.assertNotIn("Padua", notify.call_args.args[1])

    def test_date_navigation_filters_and_calendar_export(self):
        self.planner.select_date(date(2028, 1, 31))
        self.planner.shift(1)
        self.assertEqual(self.planner.selected, date(2028, 2, 29))
        self.planner.view.setCurrentText("Week")
        self.planner.shift(1)
        self.assertEqual(self.planner.selected, date(2028, 3, 7))
        self.add_task()
        self.planner.view.setCurrentText("Agenda")
        self.planner.type_filter.setCurrentText("Task")
        self.assertEqual(self.planner.items.count(), 1)
        path = self.w.store.folder / "test.ics"
        with patch("tracker_planner.QFileDialog.getSaveFileName", return_value=(str(path), "")):
            self.planner.export()
        self.assertEqual(path.read_bytes().count(b"BEGIN:VEVENT"), 3)

    def test_drag_cancel_and_move_between_lanes(self):
        self.add_task()
        self.w.navigate("Board")
        self.app.processEvents()
        board = self.w.board
        source, target = board.lanes["Researching"], board.lanes["Preparing Documents"]
        for cancel in (True, False):
            point = source.visualItemRect(source.item(1)).center()
            end = target.viewport().rect().center()
            QTest.mousePress(source.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point)
            QTest.mouseMove(source.viewport(), point+QPoint(30, 0))
            QTest.mouseMove(target.viewport(), end)
            if cancel:
                QTest.keyClick(source, Qt.Key.Key_Escape)
            QTest.mouseRelease(target.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end)
            self.app.processEvents()
            expected = "Researching" if cancel else "Preparing Documents"
            self.assertEqual(tracker.UniversityStore().records[1]["Application Status"], expected)
        board.move(1, "Applied")
        self.assertEqual(self.w.deadline_table.rowCount(), 2)
        self.assertEqual(len([e for e in self.w.events if e.kind == "Task"]), 1)
        self.assertEqual(board.lanes["Applied"].count(), 1)
        board.filter.setText("Padua")
        self.assertEqual(board.lanes["Applied"].count(), 0)
