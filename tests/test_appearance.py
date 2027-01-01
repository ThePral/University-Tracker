"""Settings, icon conversion and wheel interaction regression tests."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QColor, QImage, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QScrollArea, QTableWidget, QTextEdit, QWidget

import university_tracker_qt as t
from tracker_icons import SIZES, icon_bytes, window_icon
from tracker_scrolling import SmoothScrolling


class AppearanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.prefs = QSettings(str(self.root / "test.ini"), QSettings.Format.IniFormat)
        self.enterContext(patch.object(t, "QSettings", return_value=self.prefs))
        self.enterContext(patch.object(t, "data_root", return_value=self.root))
        self.addCleanup(self.app.setWindowIcon, self.app.windowIcon())
        self.source = self.root / "wide picture.png"
        image = QImage(80, 40, QImage.Format.Format_RGB32)
        image.fill(QColor("red"))
        self.assertTrue(image.save(str(self.source)))

    def test_icon_sizes_and_aspect_ratio(self):
        artwork = window_icon(icon_bytes(self.source))
        self.assertEqual(sorted(s.width() for s in artwork.availableSizes()), list(SIZES))
        frame = artwork.pixmap(128).toImage()
        self.assertEqual(frame.pixelColor(64, 64), QColor("red"))
        self.assertEqual(frame.pixelColor(64, 10).alpha(), 0)
        ico = self.root / "converted.ico"
        ico.write_bytes(icon_bytes(self.source))
        self.assertFalse(window_icon(icon_bytes(ico)).isNull())

    def test_change_restore_and_reset(self):
        first = t.TrackerWindow()
        self.addCleanup(first.deleteLater)
        with patch.object(t.QFileDialog, "getOpenFileName", return_value=(str(self.source), "")):
            first.choose_icon()
            saved = self.prefs.value("customIcon")
            self.assertEqual(bytes(saved), icon_bytes(self.source))
            self.source.write_bytes(b"invalid")
            with patch.object(t.QMessageBox, "warning") as warning:
                first.choose_icon()
                warning.assert_called_once()
            self.assertEqual(self.prefs.value("customIcon"), saved)
        first.smooth_scroll.setChecked(False)
        self.prefs.sync()
        second = t.TrackerWindow()
        self.addCleanup(second.deleteLater)
        self.assertFalse(second.scrolling.enabled)
        for artwork in (second.windowIcon(), self.app.windowIcon(), second.tray.icon()):
            self.assertEqual(artwork.pixmap(32).toImage().pixelColor(16, 16), QColor("red"))
        with patch.object(t.sys, "frozen", True, create=True), patch.object(t, "app_root", return_value=self.root), \
                patch("tracker_icons.sys.platform", "test"):
            (self.root / "installed-mode.txt").touch()
            second._apply_icon(bytes(saved))
            shortcut = self.root / "Shortcut.ico"
            self.assertEqual(shortcut.read_bytes(), bytes(saved))
            second.reset_icon()
            self.assertEqual(shortcut.read_bytes(), second.default_icon)
        self.assertFalse(self.prefs.contains("customIcon"))


def wheel(view, angle=-120, pixels=0, modifiers=Qt.KeyboardModifier.NoModifier):
    event = QWheelEvent(QPointF(15, 15), QPointF(15, 15), QPoint(0, pixels), QPoint(0, angle),
                        Qt.MouseButton.NoButton, modifiers, Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(view.viewport(), event)


class ScrollingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.root = QWidget()
        self.addCleanup(self.root.deleteLater)
        self.addCleanup(self.root.close)
        self.control = SmoothScrolling(self.root)
        self.table = QTableWidget(200, 15, self.root)
        self.table.resize(310, 220)
        self.root.show()
        self.app.processEvents()

    def test_wheel_bursts_reverse_and_clamp(self):
        table = self.table
        bar = table.verticalScrollBar()
        self.assertEqual(table.verticalScrollMode(), table.ScrollMode.ScrollPerPixel)
        wheel(table)
        self.assertEqual(bar.value(), 0)
        QTest.qWait(45)
        midway = bar.value()
        self.assertGreater(midway, 0)
        QTest.qWait(280)
        step = bar.value()
        self.assertGreater(step, midway)
        wheel(table)
        wheel(table)
        QTest.qWait(320)
        self.assertEqual(bar.value(), step * 3)
        wheel(table)
        wheel(table, 120)
        QTest.qWait(300)
        self.assertEqual(bar.value(), step * 2)
        bar.setValue(bar.maximum() - 9)
        wheel(table)
        QTest.qWait(230)
        self.assertEqual(bar.value(), bar.maximum())

    def test_direct_pixels_shift_and_disable(self):
        wheel(self.table, pixels=-17)
        self.assertEqual(self.table.verticalScrollBar().value(), 17)
        wheel(self.table, modifiers=Qt.KeyboardModifier.ShiftModifier)
        QTest.qWait(75)
        horizontal = self.table.horizontalScrollBar()
        self.assertGreater(horizontal.value(), 0)
        self.control.set_enabled(False)
        stopped = horizontal.value()
        QTest.qWait(130)
        self.assertEqual(horizontal.value(), stopped)
        wheel(self.table)
        self.assertGreater(self.table.verticalScrollBar().value(), 17)

    def test_nested_text_hands_off_to_dialog_form(self):
        dialog = QDialog(self.root)
        outer = QScrollArea(dialog)
        content = QWidget()
        content.resize(250, 1100)
        inner = QTextEdit(content)
        inner.resize(180, 120)
        inner.setPlainText("requirements\n" * 80)
        outer.setWidget(content)
        outer.resize(300, 200)
        dialog.show()
        self.app.processEvents()
        wheel(inner)
        self.assertEqual(inner.verticalScrollBar().value(), 0)
        QTest.qWait(80)
        self.assertGreater(inner.verticalScrollBar().value(), 0)
        self.assertEqual(outer.verticalScrollBar().value(), 0)
        inner.verticalScrollBar().setValue(inner.verticalScrollBar().maximum())
        wheel(inner, pixels=-27)
        self.assertEqual(outer.verticalScrollBar().value(), 27)
