"""Calendar, tasks, and application board for the Qt workspace."""
from __future__ import annotations

import calendar
from datetime import date, timedelta
from pathlib import Path

from PySide6.QtCore import QDate, QEvent, QPoint, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication, QAbstractItemView, QCheckBox, QDateEdit, QDialog, QFileDialog, QFormLayout, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox,
    QPushButton, QScrollArea, QSizePolicy, QSpinBox, QTextEdit, QVBoxLayout, QWidget,
)

from tracker_details import button, plain_label
from tracker_schedule import (
    ALERT, DEFAULT, KINDS, OFF, PRIMARY, calendar_file, program_name, write_item,
)
from tracker_workspace import icon


COLORS = {"Task": "#8767DA", "Application": "#3579EC", "Scholarship": "#1B987C",
          "Documents": "#DE8C26", "Interview": "#DE5980", "Enrollment": "#1089AF",
          "Deposit": "#BC6352", "Other": "#6687AA"}


def as_qdate(day):
    return QDate(day.year, day.month, day.day)


def day_label(day, today):
    if day is None:
        return "No date"
    delta = (day - today).days
    if delta == 0:
        return "Today"
    if delta == 1:
        return "Tomorrow"
    return f"{-delta}d overdue" if delta < 0 else f"In {delta}d"


def combo_size(combo, width=135):
    combo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
    combo.setMinimumWidth(width)


class PlannerDateEdit(QDateEdit):
    def __init__(self):
        super().__init__()
        self.glyph = QLabel(self)
        self.glyph.setPixmap(icon("Calendar", "#6394D9").pixmap(18, 18))
        self.glyph.setStyleSheet("background:transparent;")
        self.glyph.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.glyph.setGeometry(self.width()-24, (self.height()-18)//2, 18, 18)
        self.glyph.raise_()


class ItemEditor(QDialog):
    """Edit a primary application date or a program-specific task or milestone."""
    def __init__(self, window, event, initial, program_index=0, kind="Task"):
        super().__init__(window)
        self.owner = window
        self.entry = event
        self.primary = bool(event and not event.key)
        self.setWindowTitle("Edit " + event.kind.lower() if event else "Add to planner")
        self.resize(560, 495)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)
        layout.addWidget(plain_label(self.windowTitle(), "detailTitle"))
        form = QFormLayout()
        form.setVerticalSpacing(10)
        layout.addLayout(form)
        self.program = window._combo([program_name(r) for r in window.store.records])
        combo_size(self.program)
        self.program.setCurrentIndex(event.index if event else program_index)
        self.program.setEnabled(not event)
        self.program.setToolTip(self.program.currentText())
        self.program.currentTextChanged.connect(self.program.setToolTip)
        form.addRow("Program", self.program)
        self.kind = window._combo(list(KINDS))
        self.kind.setCurrentText(event.kind if event else kind)
        self.title = QLineEdit(event.title if event else "")
        self.title.setPlaceholderText("e.g. Request an official transcript")
        if not self.primary:
            form.addRow("Type", self.kind)
            form.addRow("Title", self.title)
        date_row = QHBoxLayout()
        date_row.setSpacing(10)
        self.due = window.new_date_picker()
        self.due.setDisplayFormat("ddd, dd MMM yyyy")
        self.due.setMinimumWidth(215)
        self.due.setToolTip("Choose the due date")
        self.due.setDate(as_qdate(event.due if event and event.due else initial))
        self.undated = QCheckBox("No due date")
        self.undated.setChecked(bool(event and not event.due))
        date_row.addWidget(self.due, 1)
        date_row.addWidget(self.undated)
        form.addRow("Due", date_row)
        alert_row = QHBoxLayout()
        self.mode = window._combo(["Use default", "Off", "Custom"])
        lead = event.lead if event else DEFAULT
        self.mode.setCurrentIndex(lead + 2 if lead < 0 else 2)
        self.days = QSpinBox()
        self.days.setRange(0, 365)
        self.days.setValue(lead if lead >= 0 else window.lead_days.value())
        self.days.setSuffix(" days before")
        self.days.setSpecialValueText("On due date")
        alert_row.addWidget(self.mode)
        alert_row.addWidget(self.days, 1)
        form.addRow("Reminder", alert_row)
        self.notes = QTextEdit()
        self.notes.setAcceptRichText(False)
        self.notes.setPlainText(event.notes if event else "")
        self.notes.setPlaceholderText("Notes, links or instructions…")
        layout.addWidget(self.notes, 1)
        self.completed = QCheckBox("Completed")
        self.completed.setChecked(bool(event and event.done))
        self.completed.setHidden(self.primary)
        footer = QHBoxLayout()
        footer.addWidget(self.completed)
        footer.addStretch()
        footer.addWidget(button("Cancel", self.reject, "secondaryButton"))
        footer.addWidget(button("Save", self.accept, "primaryButton"))
        layout.addLayout(footer)
        self.kind.currentIndexChanged.connect(self.update_options)
        self.undated.toggled.connect(self.update_options)
        self.mode.currentIndexChanged.connect(self.update_options)
        self.update_options()
        (self.notes if self.primary else self.title).setFocus()

    def update_options(self):
        task = not self.primary and self.kind.currentText() == "Task"
        self.undated.setVisible(task)
        dated = not (task and self.undated.isChecked())
        self.due.setEnabled(dated)
        self.mode.setEnabled(dated)
        self.days.setVisible(dated and self.mode.currentIndex() == 2)

    def accept(self):
        title = self.title.text().strip()
        if not title:
            self.title.setFocus()
            QMessageBox.warning(self, "Missing title", "Give this item a title.")
            return
        lead = (DEFAULT, OFF, self.days.value())[self.mode.currentIndex()]
        due = self.due.date().toString("yyyy-MM-dd") if self.due.isEnabled() else ""
        notes = self.notes.toPlainText().strip()
        index = self.program.currentIndex()
        record = self.owner.store.records[index].copy()
        try:
            if self.primary:
                record["Application Deadline"] = due
                record["Deadline Reminder"] = notes
                record[ALERT] = str(lead) if lead != DEFAULT else ""
            else:
                write_item(record, self.entry.key if self.entry else "",
                           dict(title=title, kind=self.kind.currentText(), due=due,
                                notes=notes, done=self.completed.isChecked(), lead=lead))
        except ValueError as exc:
            QMessageBox.warning(self, "Check planner item", str(exc))
            return
        self.owner.store.records[index] = record
        if self.owner._save_refresh("Planner updated"):
            self.saved_day = self.due.date().toPython() if due else None
            super().accept()


class DayButton(QPushButton):
    """A date cell with an event count and one dot per event type."""
    def __init__(self, calendar_page):
        super().__init__()
        self.page = calendar_page
        self.day = date.today()
        self.events = []
        self.outside = False
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        self.setMinimumHeight(45)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(lambda: self.page.select_date(self.day))

    def display(self, day, outside, events):
        self.day, self.outside, self.events = day, outside, events
        details = [day.strftime("%A, %d %B %Y")]
        details.extend(f"{e.kind} · {e.title} · {e.program}" for e in events)
        self.setToolTip("\n".join(details))
        self.setAccessibleName(f"{details[0]}, {len(events)} items")
        self.update()

    def paintEvent(self, event):
        dark = self.page.window_owner.dark
        selected = self.day == self.page.selected
        today = self.day == date.today()
        bg, ink, weak, edge = (("#192B40", "#E3EDFF", "#8AA3BF", "#2C425C") if dark
                               else ("#FFFFFF", "#183E66", "#8397AE", "#DFE9F5"))
        if selected:
            bg, ink = "#2563D9", "#FFFFFF"
        elif self.underMouse() or today:
            bg = "#274462" if dark else "#EBF3FF"
        if self.hasFocus() or today:
            edge = "#68A4F9"
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(edge), 2 if today or self.hasFocus() else 1))
        painter.setBrush(QColor(bg))
        painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 8, 8)
        font = self.font()
        font.setBold(today or selected)
        painter.setFont(font)
        painter.setPen(QColor(weak if self.outside and not selected else ink))
        area = self.rect().adjusted(7, 5, -7, -5)
        top = Qt.AlignmentFlag.AlignTop
        painter.drawText(area, top | Qt.AlignmentFlag.AlignLeft, str(self.day.day))
        if self.events:
            if area.width() >= 44:
                painter.drawText(area, top | Qt.AlignmentFlag.AlignRight, str(len(self.events)))
            painter.setPen(Qt.PenStyle.NoPen)
            kinds = list(dict.fromkeys(e.kind for e in self.events))
            for i, kind in enumerate(kinds[:max(1, area.width() // 9)]):
                painter.setBrush(QColor("#FFFFFF" if selected else COLORS[kind]))
                painter.drawEllipse(8+i*9, self.height()-14, 6, 6)
        painter.end()


class Planner(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window_owner = window
        self.selected = date.today()
        self.events = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        controls = QHBoxLayout()
        self.view = window._combo(["Month", "Week", "Agenda", "Tasks"])
        self.view.setAccessibleName("Calendar view")
        self.view.setMinimumWidth(136)
        controls.addWidget(self.view)
        self.type_filter = window._combo(["All types", PRIMARY, *KINDS])
        self.type_filter.setAccessibleName("Filter by type")
        self.type_filter.setMinimumWidth(166)
        controls.addWidget(self.type_filter)
        self.include_done = button("Show completed", self.refresh)
        self.include_done.setCheckable(True)
        controls.addWidget(self.include_done)
        controls.addStretch()
        controls.addWidget(button("Export .ics", self.export))
        add = button(" Add item", self.add_item, "primaryButton")
        add.setIcon(icon("plus", "#FFFFFF"))
        controls.addWidget(add)
        layout.addLayout(controls)
        self.warning = plain_label("", "hint")
        layout.addWidget(self.warning)
        self.navigation = QWidget()
        nav = QHBoxLayout(self.navigation)
        nav.setContentsMargins(0, 6, 0, 6)
        self.period = QLabel()
        self.period.setObjectName("detailTitle")
        nav.addWidget(self.period)
        nav.addStretch()
        nav.addWidget(button("Previous", lambda: self.shift(-1)))
        nav.addWidget(button("Today", lambda: self.select_date(date.today())))
        nav.addWidget(button("Next", lambda: self.shift(1)))
        layout.addWidget(self.navigation)
        self.body = QGridLayout()
        self.body.setSpacing(14)
        layout.addLayout(self.body, 1)
        self.grid = QFrame()
        self.grid.setObjectName("panel")
        grid = QGridLayout(self.grid)
        grid.setContentsMargins(10, 8, 10, 12)
        grid.setSpacing(3)
        self.days = []
        for col, day in enumerate(calendar.day_abbr):
            label = plain_label(day.upper(), "hint")
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setFixedHeight(28)
            grid.addWidget(label, 0, col)
        for i in range(42):
            cell = DayButton(self)
            self.days.append(cell)
            grid.addWidget(cell, 1+i//7, i%7)
        self.panel = QFrame()
        self.panel.setObjectName("panel")
        details = QVBoxLayout(self.panel)
        details.setContentsMargins(14, 12, 14, 12)
        self.heading = plain_label("", "sectionTitle")
        details.addWidget(self.heading)
        self.items = QListWidget()
        self.items.setObjectName("plannerList")
        self.items.setWordWrap(True)
        self.items.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.items.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.items.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.items.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.items.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.items.itemDoubleClicked.connect(self.edit)
        self.items.currentItemChanged.connect(self.update_actions)
        details.addWidget(self.items, 1)
        footer = QHBoxLayout()
        self.edit_button = button("Edit", self.edit)
        self.done_button = button("Complete", self.toggle_done)
        self.remove_button = button("Remove", self.remove)
        for control in (self.edit_button, self.done_button, self.remove_button):
            footer.addWidget(control)
        details.addLayout(footer)
        self.view.currentIndexChanged.connect(self.change_view)
        self.type_filter.currentIndexChanged.connect(self.refresh)
        self.include_done.setToolTip("Include completed tasks and milestones")
        self.change_view()

    def change_view(self):
        view = self.view.currentText()
        self.body.removeWidget(self.grid)
        self.body.removeWidget(self.panel)
        self.body.setRowStretch(0, 0)
        self.body.setRowStretch(1, 0)
        self.body.setColumnStretch(0, 0)
        self.body.setColumnStretch(1, 0)
        self.grid.setVisible(view in ("Month", "Week"))
        self.navigation.setVisible(view in ("Month", "Week"))
        self.type_filter.setVisible(view != "Tasks")
        if view == "Month":
            self.body.addWidget(self.grid, 0, 0)
            self.body.addWidget(self.panel, 0, 1)
            self.body.setColumnStretch(0, 3)
            self.body.setColumnStretch(1, 2)
        elif view == "Week":
            self.body.addWidget(self.grid, 0, 0)
            self.body.addWidget(self.panel, 1, 0)
            self.body.setRowStretch(1, 1)
        else:
            self.body.addWidget(self.panel, 0, 0)
        self.refresh()

    def select_date(self, day):
        if 1 < day.year < 9999:
            self.selected = day
            self.refresh()

    def shift(self, direction):
        if self.view.currentText() == "Month":
            new = as_qdate(self.selected).addMonths(direction)
        else:
            new = as_qdate(self.selected).addDays(7*direction)
        if 1 < new.year() < 9999:
            self.select_date(new.toPython())

    def update_events(self, events, errors):
        self.events = events
        self.warning.setVisible(bool(errors))
        self.warning.setText("Check planner data for " + ", ".join(sorted(set(errors))))
        self.refresh()

    def refresh(self, *_):
        view = self.view.currentText()
        month = view == "Month"
        active = [e for e in self.events if (not e.done or self.include_done.isChecked()) and
                  (e.kind == "Task" if view == "Tasks" else
                   not self.type_filter.currentIndex() or e.kind == self.type_filter.currentText())]
        anchor = self.selected.replace(day=1) if month else self.selected
        start = anchor - timedelta(days=anchor.weekday())
        by_day = {}
        for e in active:
            by_day.setdefault(e.due, []).append(e)
        if view in ("Month", "Week"):
            for i, cell in enumerate(self.days):
                cell.setVisible(month or i < 7)
                if not month and i >= 7:
                    continue
                day = start + timedelta(days=i)
                cell.display(day, month and day.month != anchor.month, by_day.get(day, []))
            self.period.setText(anchor.strftime("%B %Y") if month else
                                f"{start:%d %b} – {start + timedelta(days=6):%d %b %Y}")
            if month:
                active = by_day.get(self.selected, [])
            else:
                active = sorted((e for e in active if e.due and start <= e.due < start+timedelta(days=7)),
                                key=lambda e: (e.due != self.selected, e.due))
        label = self.selected.strftime("%a, %d %B") if month else {
            "Week": "Selected week", "Agenda": "All dates", "Tasks": "Tasks"}[view]
        self.heading.setText(f"{label}  ·  {len(active)}")
        self.items.clear()
        for event in active:
            prefix = "Completed" if event.done else day_label(event.due, date.today())
            when = f"   ·   {event.due:%d %b %Y}" if event.due and not month else ""
            program = event.program.replace(" · ", "\n", 1) if month else event.program
            symbol = "task" if event.done else "Calendar" if event.kind != "Task" else "pending"
            item = QListWidgetItem(icon(symbol, COLORS[event.kind]),
                                   f"{event.kind}   ·   {prefix}{when}\n{event.title}\n{program}")
            item.setToolTip(f"{event.program}\n{event.title}\n{event.notes}".strip())
            item.setData(Qt.ItemDataRole.UserRole, event)
            self.items.addItem(item)
        if active:
            self.items.setCurrentRow(0)
        else:
            empty = QListWidgetItem("Nothing scheduled here.\nChoose Add item to get started.")
            empty.setFlags(Qt.ItemFlag.NoItemFlags)
            self.items.addItem(empty)
        self.update_actions()

    def current(self):
        item = self.items.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def update_actions(self, *_):
        event = self.current()
        self.edit_button.setEnabled(event is not None)
        self.done_button.setEnabled(bool(event and event.key))
        self.done_button.setText("Reopen" if event and event.done else "Complete")
        self.remove_button.setEnabled(bool(event and event.key))

    def add_item(self, *_):
        self.open_editor()

    def edit(self, *_):
        if self.current():
            self.open_editor(self.current())

    def open_editor(self, event=None, program_index=None):
        window = self.window_owner
        if not window.store.records:
            QMessageBox.information(self, "Add a program", "Add a program first to link a task or deadline.")
            return
        kind = self.type_filter.currentText()
        if program_index is not None or self.view.currentText() == "Tasks" or kind not in KINDS:
            kind = "Task"
        initial = self.selected if program_index is None and self.view.currentText() in ("Month", "Week") else date.today()
        dialog = ItemEditor(window, event, initial, program_index or 0, kind)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.type_filter.setCurrentIndex(0)
            if dialog.completed.isChecked():
                self.include_done.setChecked(True)
                self.refresh()
            if not dialog.saved_day:
                self.view.setCurrentText("Tasks")
            elif self.view.currentText() == "Tasks" and dialog.kind.currentText() != "Task":
                self.view.setCurrentText("Agenda")
            if dialog.saved_day:
                self.select_date(dialog.saved_day)
        dialog.deleteLater()

    def save_change(self, event, change):
        window = self.window_owner
        record = window.store.records[event.index]
        try:
            write_item(record, event.key, change)
        except ValueError as exc:
            QMessageBox.warning(self, "Check planner data", str(exc))
            return
        window._save_refresh("Planner updated")

    def toggle_done(self):
        event = self.current()
        if event and event.key:
            self.save_change(event, {"done": not event.done})

    def remove(self):
        event = self.current()
        if event and event.key and QMessageBox.question(
                self, "Remove planner item", "Remove this item? Only programs go to the recycle bin.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            self.save_change(event, None)

    def export(self):
        events = [e for e in self.events if e.due and not e.done]
        if not events:
            QMessageBox.information(self, "No dated items", "Add a date to an open task or program first.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export all open dates and notes",
                                             "university_tracker.ics", "Calendar (*.ics)")
        if path:
            try:
                self.window_owner.store.check_destination(Path(path))
                Path(path).write_bytes(calendar_file(events, self.window_owner.lead_days.value()))
                self.window_owner.statusBar().showMessage(f"Exported {len(events)} calendar entries", 5000)
            except (OSError, ValueError) as exc:
                QMessageBox.warning(self, "Cannot export calendar", str(exc))


class Lane(QListWidget):
    """Accept moves only from this board."""

    def __init__(self, board, stage):
        super().__init__()
        self.board, self.stage = board, stage
        self.setObjectName("boardLane")
        self.setAccessibleName(stage)
        self.setWordWrap(True)
        self.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.origin = None
        self.setSpacing(4)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self.move_menu)
        self.itemDoubleClicked.connect(lambda item: board.edit(item.data(Qt.ItemDataRole.UserRole)))

    def move_menu(self, point):
        item = self.itemAt(point)
        if item:
            self.board.menu(item.data(Qt.ItemDataRole.UserRole), self.viewport().mapToGlobal(point))

    def keyPressEvent(self, event):
        item = self.currentItem()
        if item and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.board.menu(item.data(Qt.ItemDataRole.UserRole),
                            self.viewport().mapToGlobal(self.visualItemRect(item).center()))
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        self.origin = None
        if event.button() == Qt.MouseButton.LeftButton and self.itemAt(event.position().toPoint()):
            self.origin = event.position().toPoint()

    def mouseReleaseEvent(self, event):
        self.origin = None
        super().mouseReleaseEvent(event)

    def mouseMoveEvent(self, event):
        if self.origin is not None and event.buttons() & Qt.MouseButton.LeftButton:
            if (event.position().toPoint()-self.origin).manhattanLength() >= QApplication.startDragDistance():
                item = self.itemAt(self.origin)
                self.origin = None
                if item is not None:
                    self.board.start_move(self, item, event.globalPosition().toPoint())
            return
        super().mouseMoveEvent(event)


class Board(QWidget):
    def __init__(self, window, stages):
        super().__init__()
        self.window_owner = window
        self.stages = stages
        self.lanes = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        tools = QHBoxLayout()
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Find a program or country…")
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self.refresh)
        tools.addWidget(self.filter, 1)
        self.jump = window._combo(["Jump to stage", *stages])
        self.jump.activated.connect(self.jump_to)
        tools.addWidget(self.jump)
        tools.addWidget(button("Move selected", self.move_selected))
        layout.addLayout(tools)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        layout.addWidget(self.scroll, 1)
        self.footer = plain_label("", "hint")
        layout.addWidget(self.footer)
        self.selected = None
        self.drag_index = None
        self.target = None
        self.preview = QLabel(self)
        self.preview.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.preview.hide()
        self.edge_timer = QTimer(self)
        self.edge_timer.setInterval(30)
        self.edge_timer.timeout.connect(self.scroll_edge)

    def start_move(self, lane, item, point):
        self.drag_index = item.data(Qt.ItemDataRole.UserRole)
        self.preview.setPixmap(lane.viewport().grab(lane.visualItemRect(item)))
        self.preview.adjustSize()
        self.preview.show()
        self.preview.raise_()
        QApplication.instance().installEventFilter(self)
        self.position_card(point)
        self.edge_timer.start()

    def position_card(self, point):
        self.pointer = point
        self.preview.move(self.mapFromGlobal(point) + QPoint(10, 10))
        viewport = self.scroll.viewport()
        target = None
        if viewport.rect().contains(viewport.mapFromGlobal(point)):
            for lane in self.lanes.values():
                column = lane.parentWidget()
                if column.rect().contains(column.mapFromGlobal(point)):
                    target = lane
                    break
        if target is not self.target:
            if self.target:
                self.target.setStyleSheet("")
            self.target = target
            if target:
                target.setStyleSheet("QListWidget#boardLane {border:2px solid #4485F5; border-radius:8px;}")

    def scroll_edge(self):
        viewport = self.scroll.viewport()
        p = viewport.mapFromGlobal(self.pointer)
        if viewport.rect().contains(p):
            delta = -18 if p.x() < 44 else 18 if p.x() > viewport.width()-44 else 0
            if delta:
                bar = self.scroll.horizontalScrollBar()
                bar.setValue(bar.value()+delta)
                self.position_card(self.pointer)

    def end_move(self):
        QApplication.instance().removeEventFilter(self)
        self.edge_timer.stop()
        self.preview.hide()
        if self.target:
            self.target.setStyleSheet("")
        self.target = self.drag_index = None

    def eventFilter(self, obj, event):
        if self.drag_index is None:
            return False
        if event.type() == QEvent.Type.MouseMove:
            self.position_card(event.globalPosition().toPoint())
            return True
        if event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
            self.position_card(event.globalPosition().toPoint())
            target, index = self.target, self.drag_index
            self.end_move()
            if target:
                self.move(index, target.stage)
            return True
        if event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            self.end_move()
            return True
        if event.type() in (QEvent.Type.ApplicationDeactivate, QEvent.Type.WindowDeactivate):
            self.end_move()
        return False

    def hideEvent(self, event):
        if self.drag_index is not None:
            self.end_move()
        super().hideEvent(event)

    def build(self, stages):
        content = QWidget()
        row = QHBoxLayout(content)
        row.setContentsMargins(0, 0, 0, 4)
        row.setSpacing(12)
        self.lanes.clear()
        for stage in stages:
            column = QFrame()
            column.setObjectName("panel")
            column.setMinimumWidth(245)
            box = QVBoxLayout(column)
            box.setContentsMargins(8, 12, 8, 6)
            title = plain_label(stage, "laneTitle")
            box.addWidget(title)
            lane = Lane(self, stage)
            lane.title = title
            lane.itemSelectionChanged.connect(lambda current=lane: self.select(current))
            box.addWidget(lane, 1)
            self.lanes[stage] = lane
            row.addWidget(column)
        self.scroll.setWidget(content)
        self.jump.clear()
        self.jump.addItems(["Jump to stage", *stages])

    def select(self, lane):
        if not lane.selectedItems():
            return
        self.selected = lane.selectedItems()[0].data(Qt.ItemDataRole.UserRole)
        for other in self.lanes.values():
            if lane is not other:
                other.clearSelection()

    def jump_to(self, index):
        if index:
            self.scroll.ensureWidgetVisible(self.lanes[self.jump.itemText(index)], 8, 0)
            self.jump.setCurrentIndex(0)

    def refresh(self, *_):
        if self.drag_index is not None:
            self.end_move()
        records = self.window_owner.store.records
        stages = list(self.stages)
        for r in records:
            stage = r.get("Application Status")
            if stage and stage not in stages:
                stages.append(stage)
        if list(self.lanes) != stages:
            self.build(stages)
        self.selected = None
        for lane in self.lanes.values():
            lane.clear()
        query = self.filter.text().strip().casefold()
        totals = {}
        for e in self.window_owner.events:
            if e.kind == "Task":
                tasks = totals.setdefault(e.index, [0, 0])
                tasks[0] += int(e.done)
                tasks[1] += 1
        shown = 0
        for i, record in sorted(enumerate(records), key=lambda p: p[1].get("Pinned") != "Yes"):
            if query not in program_name(record).casefold():
                continue
            stage = record.get("Application Status") or self.stages[0]
            lines = [record["University"], record["Program Name"]]
            meta = [record.get("Country"), record.get("Priority")]
            lines.append("  ·  ".join(filter(None, meta)))
            if record.get("Application Deadline"):
                lines.append("Apply by " + record["Application Deadline"])
            if i in totals:
                done, count = totals[i]
                lines.append(f"Tasks   {done} / {count} complete")
            item = QListWidgetItem("\n".join(lines))
            if record.get("Pinned") == "Yes":
                item.setIcon(icon("pin", "#488AF0", True))
            elif record.get("Favorite") == "Yes":
                item.setIcon(icon("star", "#E5A123", True))
            item.setData(Qt.ItemDataRole.UserRole, i)
            item.setToolTip(program_name(record))
            self.lanes[stage].addItem(item)
            shown += 1
        for stage, lane in self.lanes.items():
            lane.title.setText(f"{stage}   ·   {lane.count()}")
        self.footer.setText(f"{shown} programs   ·   Double-click to edit. Right-click or press Space to move. "
                            "Programs without a status appear in Not Started.")

    def move_selected(self):
        if self.selected is None:
            self.footer.setText("Select a program card first.")
            return
        control = self.sender()
        self.menu(self.selected, control.mapToGlobal(control.rect().bottomLeft()))

    def menu(self, index, point):
        menu = QMenu(self)
        edit = menu.addAction("Edit program")
        task = menu.addAction("Add task or date")
        menu.addSeparator()
        actions = {menu.addAction("Move to " + stage): stage for stage in self.stages}
        chosen = menu.exec(point)
        if chosen == edit:
            self.edit(index)
        elif chosen == task:
            self.window_owner.planner.open_editor(program_index=index)
        elif chosen in actions:
            self.move(index, actions[chosen])
        menu.deleteLater()

    def edit(self, index):
        self.window_owner._edit_index(index)

    def move(self, index, stage):
        window = self.window_owner
        if not 0 <= index < len(window.store.records) or stage not in self.lanes:
            return
        record = window.store.records[index]
        if record.get("Application Status") == stage:
            return
        record["Application Status"] = stage
        record["Last Checked"] = date.today().isoformat()
        if window._save_refresh(f"Moved {record['University']} to {stage}"):
            lane = self.lanes[stage]
            self.scroll.ensureWidgetVisible(lane, 8, 0)
            for row in range(lane.count()):
                if lane.item(row).data(Qt.ItemDataRole.UserRole) == index:
                    lane.setCurrentRow(row)
                    lane.scrollToItem(lane.item(row))
                    break


PLANNER_STYLE = """
QLabel#laneTitle {color:#24547D; font-weight:700; padding:4px 7px;}
QListWidget#plannerList, QListWidget#boardLane {background:transparent; color:#1B3E63; border:none; outline:none;}
QListWidget#plannerList::item, QListWidget#boardLane::item {
    background:#F3F7FE; border:1px solid #D9E6F5; border-radius:8px; padding:12px; margin-bottom:5px;}
QListWidget#plannerList::item:hover, QListWidget#boardLane::item:hover {background:#E6F0FF; color:#14375C;}
QListWidget#plannerList::item:selected, QListWidget#boardLane::item:selected {
    background:#DBEBFF; color:#11375E; border:1px solid #619DF1;}
QSpinBox {background:white; border:1px solid #D2DFF0; border-radius:6px; padding:7px;}
QCheckBox {background:transparent; spacing:7px;}
QCheckBox::indicator {width:14px; height:14px; border:1px solid #7191BB; background:white; border-radius:4px;}
QCheckBox::indicator:checked {background:#2769E2; border:3px solid #B2D0FF; width:10px; height:10px;}
QDateEdit#plannerDate {border-radius:7px; color:#183E66; background:white; border:1px solid #D2DFF0; padding:8px;}
QDateEdit#plannerDate::drop-down {width:28px; border:none;}
QDateEdit#plannerDate::down-arrow {image:none; width:0; height:0;}
"""

PLANNER_DARK = """
QLabel#laneTitle {color:#D1E5FE;}
QCheckBox::indicator:unchecked {background:#223B58; border-color:#A3BEDC;}
QCheckBox::indicator:checked {background:#92C8FF; border-color:#426891;}
QDateEdit#plannerDate {background:#132338; color:#E3EDFF; border-color:#405A78;}
QToolButton#comboArrow:disabled {background:#223B58;}
QSpinBox {background:#132338; color:#E3EDFF; border-color:#405A78;}
QListWidget#plannerList, QListWidget#boardLane {color:#E1ECFF;}
QListWidget#plannerList::item, QListWidget#boardLane::item {background:#223B58; border-color:#405A78;}
QListWidget#plannerList::item:hover, QListWidget#boardLane::item:hover {background:#2B4768; color:white;}
QListWidget#plannerList::item:selected, QListWidget#boardLane::item:selected {
    background:#315994; color:white; border:1px solid #76B1FF;}
"""
