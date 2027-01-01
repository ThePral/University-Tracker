"""Pixel scrolling for the tracker's long forms, lists, tables and text views."""
from __future__ import annotations

import math

from PySide6.QtCore import QElapsedTimer, QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QListWidget, QScrollArea, QTableWidget, QTextEdit, QWidget,
)

VIEWS = (QScrollArea, QTableWidget, QListWidget, QTextEdit)


class _Motion(QTimer):
    """One running timer per moving bar. Wheel bursts extend the destination."""

    def __init__(self, bar):
        super().__init__(bar)
        self.setTimerType(Qt.TimerType.PreciseTimer)
        self.setInterval(16)
        self.elapsed = QElapsedTimer()
        self.timeout.connect(self.advance)
        bar.sliderPressed.connect(self.stop)
        bar.actionTriggered.connect(self.stop)
        bar.rangeChanged.connect(self.stop)

    def move(self, distance, immediate):
        bar = self.parent()
        current = bar.value()
        start = current
        if self.isActive() and not immediate and current == self.last:
            if (self.target - current) * distance > 0:
                start = self.target
        self.target = min(bar.maximum(), max(bar.minimum(), start + distance))
        if immediate or self.target == current:
            self.stop()
            bar.setValue(self.target)
        elif not self.isActive():
            self.last = current
            self.elapsed.start()
            self.start()
        return self.target != current

    def advance(self):
        bar = self.parent()
        if bar.value() != self.last or not bar.isVisible():
            self.stop()
            return
        # Exponential ease-out remains consistent if a busy frame takes longer.
        remaining = (self.target - self.last) * math.exp(-self.elapsed.restart() / 48)
        self.last = self.target - math.trunc(remaining)
        if self.last == self.target:
            self.stop()
        bar.setValue(self.last)


class SmoothScrolling(QObject):
    def __init__(self, owner, enabled=True):
        super().__init__(owner)
        self.enabled = enabled
        QApplication.instance().installEventFilter(self)

    def set_enabled(self, enabled):
        self.enabled = enabled
        if not enabled:
            for timer in self.parent().findChildren(_Motion):
                timer.stop()

    def _owns(self, widget):
        # QWidget.isAncestorOf stops at window boundaries, including our dialogs.
        owner = self.parent()
        while widget is not None:
            if widget is owner:
                return True
            widget = widget.parentWidget()
        return False

    def eventFilter(self, widget, event):
        kind = event.type()
        if kind == QEvent.Type.Show and isinstance(widget, (QTableWidget, QListWidget)):
            if self._owns(widget):
                mode = QAbstractItemView.ScrollMode.ScrollPerPixel
                widget.setVerticalScrollMode(mode)
                widget.setHorizontalScrollMode(mode)
        if kind != QEvent.Type.Wheel or not self.enabled or not isinstance(widget, QWidget):
            return False
        view = widget.parentWidget()
        if not isinstance(view, VIEWS) or widget != view.viewport() or not self._owns(view):
            return False
        if event.modifiers() not in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ShiftModifier):
            return False

        # Touchpads already provide motion and inertia. Apply those deltas directly.
        pixels = event.pixelDelta()
        direct = not pixels.isNull()
        delta = pixels if direct else event.angleDelta()
        sideways = abs(delta.x()) > abs(delta.y())
        horizontal = sideways or event.modifiers() == Qt.KeyboardModifier.ShiftModifier
        amount = delta.x() if sideways else delta.y()
        if not amount:
            return False
        if not direct:
            lines = QApplication.wheelScrollLines()
            if not lines:
                return False
            step = max(20, view.fontMetrics().lineSpacing() * 1.5)
            amount = round(amount * lines * step / 120)
        # At the edge of a nested text editor, continue in the surrounding form.
        while view is not None:
            if isinstance(view, VIEWS):
                # The board's outer area only scrolls sideways.
                across = horizontal or (isinstance(view, QScrollArea)
                                        and view.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
                bar = view.horizontalScrollBar() if across else view.verticalScrollBar()
                if bar.maximum() > bar.minimum() and bar.isVisible() and not bar.isSliderDown():
                    if not hasattr(bar, "_wheel_motion"):
                        bar._wheel_motion = _Motion(bar)
                    distance = amount if across and view.isRightToLeft() else -amount
                    if bar._wheel_motion.move(distance, direct):
                        event.accept()
                        return True
            view = view.parentWidget()
        return False
