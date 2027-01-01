"""Exercise the Qt editing and reading workflow with an isolated workbook."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QSettings, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QTabWidget

import university_tracker_qt as tracker
from tracker_details import ExpandedEditor, ProgramReader, checklist_items


class LongTextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.object(tracker, "data_root", return_value=self.root))
        self.enterContext(patch.object(tracker, "QSettings", return_value=QSettings(
            str(self.root / "test.ini"), QSettings.Format.IniFormat)))
        self.record = dict.fromkeys(tracker.HEADERS, "")
        self.record.update({"Country": "Italy", "University": "Test University", "Program Name": "Science",
                            "Required Documents": "• Passport\n2. Transcript\n\n• Passport"})

    def display(self, widget):
        # Clean up Qt objects before the interpreter tears down QApplication.
        self.addCleanup(self.app.sendPostedEvents, None, QEvent.Type.DeferredDelete)
        self.addCleanup(widget.deleteLater)
        self.addCleanup(widget.close)
        widget.show()
        self.app.processEvents()
        return widget

    def test_legacy_workbook_can_gain_tasks_without_changing_descriptions(self):
        store = tracker.UniversityStore()
        old = tracker.Workbook()
        old.active.append(["University", "Program Name", "Country", "Required Documents"])
        old.active.append(["Test University", "Science", "Italy", self.record["Required Documents"]])
        old.save(store.legacy_path)
        old.close()
        store.load()
        form = self.display(tracker.RecordDialog(None, store.records[0]))

        def edit():
            dialog = self.app.activeModalWidget()
            tasks = dialog.checklist
            tasks.import_lines()
            tasks.tasks.item(1).setCheckState(Qt.CheckState.Checked)
            tasks.tasks.setCurrentRow(1)
            tasks.notes.setPlainText("Certified copy\nترجمه")
            tasks.new_item.setText("CV")
            QTest.keyClick(tasks.new_item, Qt.Key.Key_Return)
            dialog.accept()

        QTimer.singleShot(0, edit)
        form.check_buttons["Required Documents"].click()
        form.fields["Notes"].setPlainText("= Literal text\n" + "Long paragraph\n" * 1500 + "Done")
        store.records = [form.values()]
        store.save()
        saved = tracker.UniversityStore().records[0]
        self.assertEqual(saved["Required Documents"], self.record["Required Documents"])
        self.assertEqual(saved["Notes"], form.fields["Notes"].toPlainText())
        items = checklist_items(saved["Document Checklist"])
        self.assertEqual([entry["title"] for entry in items], ["Passport", "Transcript", "CV"])
        self.assertEqual(items[1], {"title": "Transcript", "notes": "Certified copy\nترجمه", "ready": True})
        self.assertIn("1 of 3 ready", form.check_buttons["Required Documents"].text())

    def test_cancel_discards_text_and_tasks_and_apply_is_staged(self):
        form = self.display(tracker.RecordDialog(None, self.record))

        def cancel():
            dialog = self.app.activeModalWidget()
            dialog.checklist.import_lines()
            dialog.text.setPlainText("Discard this edit")
            dialog.reject()

        QTimer.singleShot(0, cancel)
        form.expand("Required Documents")
        self.assertEqual(form.values(), self.record)

        def apply():
            dialog = self.app.activeModalWidget()
            dialog.text.setPlainText("New notes")
            dialog.accept()

        QTimer.singleShot(0, apply)
        form.expand("Notes")
        self.assertEqual(form.values()["Notes"], "New notes")
        form.reject()
        self.assertEqual(self.record["Notes"], "")

    def test_form_fits_content_then_scrolls_and_shrinks(self):
        form = self.display(tracker.RecordDialog(None, self.record))
        form.findChild(QTabWidget).setCurrentIndex(2)
        field = form.fields["Required Documents"]
        self.app.processEvents()
        start = field.height()
        field.setPlainText("row\n" * 8)
        self.app.processEvents()
        self.assertGreater(field.height(), start)
        self.assertEqual(field.verticalScrollBar().maximum(), 0)
        field.setPlainText("row " * 4000)
        self.app.processEvents()
        self.assertGreater(field.verticalScrollBar().maximum(), 0)
        field.clear()
        self.app.processEvents()
        self.assertEqual(field.height(), start)

    def test_editor_shortcuts_lists_and_zoom(self):
        editor = self.display(ExpandedEditor(None, "Notes", "", "Passport\nTranscript"))
        editor.text.selectAll()
        editor.format_list(True)
        self.assertEqual(editor.text.toPlainText(), "1. Passport\n2. Transcript")
        editor.text.undo()
        self.assertEqual(editor.text.toPlainText(), "Passport\nTranscript")
        original = editor.text.font().pointSize()
        editor.zoom(2)
        self.assertGreater(editor.text.font().pointSize(), original)
        QTest.keyClick(editor.text, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
        editor.query.setText("transcript")
        QTest.keyClick(editor.query, Qt.Key.Key_Return)
        self.assertEqual(editor.text.textCursor().selectedText(), "Transcript")
        self.assertTrue(editor.isVisible())

    def test_reader_finds_text_in_collapsed_sections_and_escapes_markup(self):
        self.record["Required Documents"] = "<official> & certified"
        self.record["Prerequisite Checklist"] = '[{"title":"Math","notes":"Algebra","ready":true}]'
        reader = self.display(ProgramReader(None, self.record, tracker.GROUPS))
        self.assertTrue(reader.text.isReadOnly())
        self.assertIn("<official> & certified", reader.text.toPlainText())
        reader.collapse_all()
        self.assertNotIn("Algebra", reader.text.toPlainText())
        reader.query.setText("algebra")
        reader.find()
        self.assertEqual(reader.text.textCursor().selectedText(), "Algebra")

    def test_preview_remembers_width_and_csv_update_preserves_omitted_columns(self):
        window = self.display(tracker.TrackerWindow())
        self.record["Document Checklist"] = '[{"title":"CV","ready":true,"notes":"PDF"}]'
        window.store.records = [self.record.copy()]
        window.navigate("Applications")
        window.application_table.selectRow(0)
        self.app.processEvents()
        self.assertIn("1 of 1 ready", window.detail_body.toPlainText())
        split = window.application_split
        split.moveSplitter(split.width() // 2, 1)
        width = split.sizes()[1]
        window.toggle_preview()
        second = self.display(tracker.TrackerWindow())
        second.navigate("Applications")
        self.assertTrue(second.preview.isHidden())
        second.toggle_preview()
        self.app.processEvents()
        self.assertEqual(second.application_split.sizes()[1], width)
        path = self.root / "import.csv"
        path.write_text("Country,University,Program Name,City\nItaly,Test University,Science,Padua\n")
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")), \
                patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes), \
                patch.object(QMessageBox, "information"):
            window.import_csv()
        saved = tracker.UniversityStore().records[0]
        self.assertEqual(saved["City"], "Padua")
        self.assertEqual(saved["Document Checklist"], self.record["Document Checklist"])
        self.assertEqual(saved["Required Documents"], self.record["Required Documents"])

    def test_oversized_text_never_replaces_saved_data(self):
        store = tracker.UniversityStore()
        store.records = [self.record.copy()]
        store.save()
        store.records[0]["Required Documents"] = "a" * 32768
        with self.assertRaisesRegex(ValueError, "Required Documents"):
            store.save()
        self.assertEqual(tracker.UniversityStore().records, [self.record])
