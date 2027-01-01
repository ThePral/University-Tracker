"""University Tracker desktop application, built with PySide6."""
from __future__ import annotations

import csv
import io
import os
import re
import sys
import webbrowser
from datetime import date, datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from PySide6.QtCore import QByteArray, QDate, QEvent, QObject, QPropertyAnimation, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QIcon, QKeySequence, QPainter, QPalette, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCalendarWidget, QComboBox, QDateEdit, QDialog, QDialogButtonBox, QFileDialog,
    QAbstractItemView, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListView, QMainWindow,
    QMenu, QMessageBox, QPushButton, QScrollArea, QSizePolicy, QStackedWidget,
    QTabWidget, QTableWidget, QTableWidgetItem, QListWidget, QListWidgetItem,
    QCheckBox, QSpinBox, QSystemTrayIcon, QSplitter, QTextBrowser, QTextEdit, QToolButton, QVBoxLayout, QWidget,
)
from tracker_budget import BUDGET, comparison as budget_comparison, read_budget
from tracker_budget_ui import Budgets
from tracker_decision import checks, verdict
from tracker_decision_ui import Eligibility, WeightedComparison, load_profile
from tracker_icons import IMAGE_FILTER, default_icon, icon_bytes, update_shortcut, window_icon
from tracker_scrolling import SmoothScrolling
from tracker_insights_ui import Insights
from tracker_sync import FolderSync
from tracker_sync_ui import SyncDialog
from tracker_documents import Documents, expiry_reminders
from tracker_storage import Database, FILE_NAME, Program, temporary_path
from tracker_schedule import PLANNER_FIELDS, reminder_batch, schedule, validate_plan
from tracker_planner import Board, Planner, PlannerDateEdit, PLANNER_STYLE, PLANNER_DARK
from tracker_workspace import ColumnLayout, DARK_STYLE, Distribution, QuickSearch, WORKSPACE_STYLE, icon
from tracker_details import (
    CELL_LIMIT, CHECKLISTS, DETAIL_STYLE, ExpandedEditor, GrowingText, ProgramReader,
    button, checklist_items, field_html, is_dark, plain_label, progress,
)

APP_NAME = "University Tracker"
APP_VERSION = "2.0.1"
FLAGS = ("Favorite", "Pinned")
TRASH_SHEET = "_TrackerRecycleBin"
DELETED = "Deleted at"
BACKUP_OPTIONS = ("Every save", "Once a day", "Off")
HEADERS = [
    "Country", "University", "City", "University Type", "University Website",
    "International Students Accepted?", "International Student Notes", "Degree Level",
    "Program Name", "Department / Faculty", "AI Specialization?", "English-Taught?",
    "Program Duration", "Intake", "Application Deadline", "Minimum GPA", "GPA Scale",
    "IELTS Requirement", "TOEFL Requirement", "Other English Requirements", "GRE Requirement",
    "Other Standardized Tests", "Bachelor's Prerequisites", "Required Documents",
    "Statement of Purpose (SOP)", "Recommendation Letters", "CV / Resume", "Portfolio Required?",
    "Interview Required?", "Tuition Fee", "Tuition Currency", "Application Fee",
    "Application Fee Currency", "Scholarship Available?", "Scholarship Name", "Funding Type",
    "Funding Amount", "Funding Currency", "Full / Partial Funding", "Tuition Waiver?",
    "Research Assistantship (RA)?", "Teaching Assistantship (TA)?", "Assistantship Details",
    "Monthly / Annual Stipend", "Stipend Currency", "Estimated Living Cost",
    "Living Cost Currency", "Other Funding Conditions", "Application Portal", "Research Areas",
    "Potential Supervisors", "Research Fit", "University Ranking", "Priority",
    "Application Status", "Deadline Reminder", "Notes", "Last Checked", *CHECKLISTS.values(), *FLAGS, *PLANNER_FIELDS, BUDGET,
]
GROUPS = {
    "University": ["Country", "University", "City", "University Type", "University Website",
                   "International Students Accepted?", "International Student Notes"],
    "Program": ["Degree Level", "Program Name", "Department / Faculty", "AI Specialization?",
                "English-Taught?", "Program Duration", "Intake", "Application Deadline"],
    "Admission": ["Minimum GPA", "GPA Scale", "IELTS Requirement", "TOEFL Requirement",
                  "Other English Requirements", "GRE Requirement", "Other Standardized Tests",
                  "Bachelor's Prerequisites", "Required Documents", "Statement of Purpose (SOP)",
                  "Recommendation Letters", "CV / Resume", "Portfolio Required?", "Interview Required?"],
    "Funding": ["Tuition Fee", "Tuition Currency", "Application Fee", "Application Fee Currency",
                "Scholarship Available?", "Scholarship Name", "Funding Type", "Funding Amount",
                "Funding Currency", "Full / Partial Funding", "Tuition Waiver?",
                "Research Assistantship (RA)?", "Teaching Assistantship (TA)?", "Assistantship Details",
                "Monthly / Annual Stipend", "Stipend Currency", "Estimated Living Cost",
                "Living Cost Currency", "Other Funding Conditions"],
    "Research & Application": ["Application Portal", "Research Areas", "Potential Supervisors",
                "Research Fit", "University Ranking", "Priority", "Application Status",
                "Deadline Reminder", "Notes", "Last Checked"],
}
YES_NO = {"International Students Accepted?", "AI Specialization?", "English-Taught?",
          "Statement of Purpose (SOP)", "CV / Resume", "Portfolio Required?",
          "Interview Required?", "Scholarship Available?", "Tuition Waiver?",
          "Research Assistantship (RA)?", "Teaching Assistantship (TA)?"}
OPTIONS = {
    "University Type": ["Public", "Private", "Research University", "Other"],
    "Degree Level": ["Bachelor's", "Master's", "PhD", "Other"],
    "Funding Type": ["Full Scholarship", "Partial Scholarship", "Tuition Waiver", "RA", "TA",
                     "RA + TA", "Fellowship", "Self-Funded", "Multiple Options", "Other"],
    "Full / Partial Funding": ["Full", "Partial", "Tuition Only", "Living Expenses Only", "Unknown"],
    "Research Fit": ["Excellent", "Very Good", "Good", "Moderate", "Poor", "Unknown"],
    "Priority": ["High", "Medium", "Low", "Backup"],
    "Application Status": ["Not Started", "Researching", "Preparing Documents", "Ready to Apply",
                           "Applied", "Interview", "Accepted", "Rejected", "Waitlisted", "Withdrawn"],
}
STAGES = OPTIONS["Application Status"]
TERMINAL = {"Applied", "Accepted", "Rejected", "Withdrawn"}
TEXT_FIELDS = {"International Student Notes", "Other English Requirements", "Bachelor's Prerequisites",
               "Required Documents", "Other Funding Conditions", "Assistantship Details",
               "Research Areas", "Potential Supervisors", "Deadline Reminder", "Notes"}
COMPARE_FIELDS = ["Degree Level", "Application Deadline", "Application Status",
                  "Eligibility checks", "Budget period", "Estimated expenses", "Confirmed funding", "Net cost", "Minimum GPA",
                  "GPA Scale", "IELTS Requirement", "TOEFL Requirement", "Tuition Fee",
                  "Tuition Currency", "Application Fee", "Application Fee Currency",
                  "Scholarship Available?", "Scholarship Name", "Funding Type", "Funding Amount",
                  "Funding Currency", "Full / Partial Funding", "Research Fit", "Priority"]


def chevron_icon(color: str = "#60778F") -> QIcon:
    pixmap = QPixmap(16, 16)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor(color), 1.8, Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.drawLine(3, 6, 8, 11)
    painter.drawLine(8, 11, 13, 6)
    painter.end()
    return QIcon(pixmap)


class ElegantComboBox(QComboBox):
    """Consistent, comfortably sized combo box used throughout the app."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self._mouse_action = None
        self.setMinimumHeight(38)
        self.setMaxVisibleItems(10)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        popup = self.view()
        popup.setMouseTracking(True)
        popup.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        if isinstance(popup, QListView):
            popup.setUniformItemSizes(True)
            popup.setSpacing(3)
        self.arrow_button = QToolButton(self)
        self.arrow_button.setObjectName("comboArrow")
        self.arrow_button.setIcon(chevron_icon())
        self.arrow_button.setIconSize(QSize(13, 13))
        self.arrow_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.arrow_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.arrow_button.setToolTip("Show options")
        self.arrow_button.clicked.connect(self.showPopup)
        self.set_popup_theme()
        self.arrow_button.raise_()

    def showPopup(self):
        self.set_popup_theme()
        super().showPopup()

    def set_popup_theme(self, accent="#2563EB", hover="#F0F6FE", selected="#DCEBFF",
                        text="#24425F", arrow="#60778F"):
        base, border = "#FFFFFF", "#C9D9EA"
        if is_dark(self):
            base, border = "#132338", "#405A78"
            hover, selected, text, arrow = "#223B58", "#315994", "#E3EDFF", "#B3C9E3"
        self.arrow_button.setIcon(chevron_icon(arrow))
        self.view().setStyleSheet(f"""
            QListView {{
                color: {text}; background: {base};
                border: 1px solid {border}; border-radius: 10px;
                padding: 6px; outline: 0;
            }}
            QListView::item {{
                min-height: 30px; padding: 8px 12px; margin: 2px 3px;
                border-radius: 6px;
            }}
            QListView::item:hover {{ color: {text}; background: {hover}; }}
            QListView::item:selected {{ color: {text}; background: {selected}; border-left: 3px solid {accent}; }}
            QScrollBar:vertical {{ background: #F1F5FA; width: 9px; margin: 3px 2px; border-radius: 4px; }}
            QScrollBar::handle:vertical {{ background: #B9CBE0; min-height: 28px; border-radius: 4px; margin: 1px; }}
            QScrollBar::handle:vertical:hover {{ background: {accent}; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; border: 0; }}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
        """)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        width = 31
        self.arrow_button.setGeometry(self.width() - width - 1, 1, width, max(0, self.height() - 2))
        self.arrow_button.raise_()

    def mousePressEvent(self, event):
        # Open on release instead of press. On some Windows/Qt styles the popup
        # steals the still-held mouse and treats the opening click as a choice.
        if event.button() == Qt.MouseButton.LeftButton:
            self._mouse_action = "close" if self.view().isVisible() else "open"
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._mouse_action:
            action, self._mouse_action = self._mouse_action, None
            event.accept()
            if action == "open" and self.rect().contains(event.position().toPoint()):
                QTimer.singleShot(0, self.showPopup)
            elif action == "close":
                self.hidePopup()
            return
        super().mouseReleaseEvent(event)


def app_root() -> Path:
    return Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent


def data_root() -> Path:
    """Installed copies use per-user storage; source and portable copies stay local."""
    root = app_root()
    if getattr(sys, "frozen", False) and (root / "installed-mode.txt").is_file():
        local_app_data = os.environ.get("LOCALAPPDATA")
        return (Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local") / APP_NAME
    return root


def safe_sheet_name(country: str) -> str:
    return re.sub(r'[\\/*?:\[\]]', '', str(country or "Unknown").strip())[:31] or "Unknown"


def text_value(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (datetime, date)):
        return value.strftime("%Y-%m-%d")
    return str(value).strip()


def parse_deadline(value) -> date | None:
    raw = text_value(value)
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            pass
    return None


def record_key(record: dict) -> tuple[str, str, str]:
    return tuple(record.get(field, "").strip().casefold()
                 for field in ("University", "Program Name", "Country"))


def validate_cells(record):
    validate_plan(record)
    read_budget(record)
    for name, value in record.items():
        if isinstance(value, str) and len(value) > CELL_LIMIT:
            raise ValueError(f"{name} exceeds Excel’s {CELL_LIMIT:,}-character limit. Please shorten it.")
        if name in CHECKLISTS.values():
            try:
                checklist_items(value)
            except ValueError as exc:
                raise ValueError(f"Invalid {name} for {record.get('University')}. Check the checklist data.") from exc


class UniversityStore(Database):
    """SQLite data and compatibility with earlier tracker workbooks."""
    validate = staticmethod(validate_cells)

    def __init__(self):
        self.folder = data_root() / "Excel_Sheets"
        self.folder.mkdir(parents=True, exist_ok=True)
        self.path = self.folder / FILE_NAME
        self.legacy_path = self.folder / "universities.xlsx"
        self.backups = self.folder / "Backups"
        self.frequency = BACKUP_OPTIONS[0]
        self.retention = 10
        self.load()

    @staticmethod
    def read_excel(path, *, partial=False):
        records, trash = [], []
        recognized = False
        workbook = load_workbook(path, data_only=True, read_only=True)
        try:
            for sheet in workbook.worksheets:
                index = {cell.value: i for i, cell in enumerate(sheet[1]) if cell.value}
                if {"Country", "University", "Program Name"} <= index.keys():
                    recognized = True
                else:
                    raise ValueError("The selected file is not a University Tracker workbook.")
                deleted = sheet.title == TRASH_SHEET and DELETED in index
                fields = [*HEADERS, DELETED] if deleted else HEADERS
                for row in sheet.iter_rows(min_row=2, values_only=True):
                    item = {h: text_value(row[index[h]]) if h in index and index[h] < len(row) else ""
                            for h in fields}
                    if any(item.values()):
                        if partial:
                            item = {h: v for h, v in item.items() if h in index}
                        (trash if deleted else records).append(item)
            if not recognized:
                raise ValueError("The selected backup contains no tracker sheets.")
            return records, trash
        finally:
            workbook.close()

    def discard(self, indexes):
        stamp = datetime.now().isoformat(sep=" ", timespec="seconds")
        for i, record in enumerate(self.records):
            if i in indexes:
                deleted = record.copy()
                deleted[DELETED] = stamp
                self.trash.append(deleted)
        self.records = [r for i, r in enumerate(self.records) if i not in indexes]

    def recover(self, indexes):
        existing = {record_key(r) for r in self.records}
        recovered = set()
        for i, record in enumerate(self.trash):
            if i in indexes and record_key(record) not in existing:
                restored = record.copy()
                restored.pop(DELETED, None)
                self.records.append(restored)
                existing.add(record_key(record))
                recovered.add(i)
        self.trash = [r for i, r in enumerate(self.trash) if i not in recovered]
        return len(recovered)

    def export_excel(self, path):
        self.check_destination(path)
        workbook = Workbook()
        workbook.remove(workbook.active)
        grouped: dict[str, tuple[str, list[dict]]] = {}
        for record in self.records:
            base = safe_sheet_name(record.get("Country", "Unknown"))
            if base.casefold() == TRASH_SHEET.casefold():
                base += "_country"
            candidate, suffix = base, 2
            while candidate.casefold() in grouped and grouped[candidate.casefold()][0] != candidate:
                candidate = f"{base[:27]}_{suffix}"
                suffix += 1
            grouped.setdefault(candidate.casefold(), (candidate, []))[1].append(record)
        if not grouped:
            grouped["universities"] = ("Universities", [])
        if self.trash:
            grouped[TRASH_SHEET.casefold()] = (TRASH_SHEET, self.trash)
        for name, items in grouped.values():
            sheet = workbook.create_sheet(name)
            fields = HEADERS
            if name == TRASH_SHEET:
                sheet.sheet_state = "hidden"
                fields = [*HEADERS, DELETED]
            sheet.append(fields)
            for record in items:
                validate_cells(record)
                sheet.append([record.get(header, "") for header in fields])
                for cell in sheet[sheet.max_row]:
                    if isinstance(cell.value, str):
                        cell.data_type = "s"
                    cell.alignment = Alignment(vertical="top", wrap_text=True)
            for cell in sheet[1]:
                cell.fill = PatternFill("solid", fgColor="173F6B")
                cell.font = Font(color="FFFFFF", bold=True)
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            sheet.freeze_panes = "A2"
            sheet.auto_filter.ref = f"A1:{get_column_letter(len(fields))}{max(sheet.max_row, 1)}"
            sheet.row_dimensions[1].height = 34
            for col, header in enumerate(fields, 1):
                sheet.column_dimensions[get_column_letter(col)].width = min(max(len(header) + 3, 14), 30)
        try:
            with temporary_path(path.parent) as pending:
                workbook.save(pending)
                os.replace(pending, path)
        finally:
            workbook.close()


class DeadlineCalendarFilter(QObject):
    """Open an empty deadline picker on the current month rather than year 1900."""
    def __init__(self, picker: QDateEdit):
        super().__init__(picker)
        self.picker = picker

    def eventFilter(self, watched, event):
        if (event.type() == QEvent.Type.Show
                and self.picker.date() == self.picker.minimumDate()):
            QTimer.singleShot(0, self._show_current_month)
        return False

    def _show_current_month(self):
        if self.picker.date() != self.picker.minimumDate():
            return
        today = QDate.currentDate()
        calendar = self.picker.calendarWidget()
        calendar.setCurrentPage(today.year(), today.month())


class DeadlinePickerWidget(QWidget):
    """Optional date field with a styled popup calendar and a one-click clear action."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("deadlineField")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(7)
        self.picker = QDateEdit()
        self.picker.setObjectName("deadlinePicker")
        self.picker.setCalendarPopup(True)
        self.picker.setDisplayFormat("ddd, dd MMM yyyy")
        self.picker.setMinimumDate(QDate(1900, 1, 1))
        self.picker.setDate(self.picker.minimumDate())
        self.picker.setSpecialValueText("No deadline selected")
        self.picker.setToolTip("Choose an application deadline from the calendar")
        self.picker.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        calendar = self.picker.calendarWidget()
        calendar.setObjectName("deadlineCalendar")
        calendar.setGridVisible(False)
        calendar.setNavigationBarVisible(True)
        calendar.setVerticalHeaderFormat(QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader)
        calendar.setHorizontalHeaderFormat(QCalendarWidget.HorizontalHeaderFormat.ShortDayNames)
        calendar.setFirstDayOfWeek(Qt.DayOfWeek.Monday)
        calendar.setMinimumSize(330, 260)
        self.calendar_filter = DeadlineCalendarFilter(self.picker)
        calendar.installEventFilter(self.calendar_filter)
        self.picker.dateChanged.connect(self._date_changed)
        self.clear_button = QPushButton("Clear")
        self.clear_button.setObjectName("clearDeadlineButton")
        self.clear_button.setToolTip("Remove the deadline")
        self.clear_button.clicked.connect(self.clear)
        layout.addWidget(self.picker, 1)
        layout.addWidget(self.clear_button)

    def _date_changed(self, _date):
        self.picker.setProperty("unparsedText", "")

    def set_value(self, value):
        raw = text_value(value)
        parsed = parse_deadline(raw)
        minimum = self.picker.minimumDate()
        qdate = QDate(parsed.year, parsed.month, parsed.day) if parsed else QDate()
        self.picker.blockSignals(True)
        if qdate.isValid() and qdate > minimum:
            self.picker.setDate(qdate)
            self.picker.setProperty("unparsedText", "")
        else:
            self.picker.setDate(minimum)
            self.picker.setProperty("unparsedText", raw if raw else "")
        self.picker.blockSignals(False)

    def value(self) -> str:
        if self.picker.date() == self.picker.minimumDate():
            return self.picker.property("unparsedText") or ""
        return self.picker.date().toString("yyyy-MM-dd")

    def clear(self):
        self.picker.blockSignals(True)
        self.picker.setDate(self.picker.minimumDate())
        self.picker.setProperty("unparsedText", "")
        self.picker.blockSignals(False)


class RecordDialog(QDialog):
    def __init__(self, parent, record: dict | None = None):
        super().__init__(parent)
        self.setWindowTitle("Edit application" if record else "Add a program")
        self.setMinimumSize(760, 540)
        self.resize(840, 700)
        self.fields: dict[str, QWidget] = {}
        self.metadata = {key: (record or {}).get(key, "") for key in (*FLAGS, *PLANNER_FIELDS, BUDGET)}
        self.checklists = {key: (record or {}).get(key, "") for key in CHECKLISTS.values()}
        self.check_buttons = {}
        outer = QVBoxLayout(self)
        intro = QLabel("Keep university, admissions, funding, and research details together.")
        intro.setObjectName("dialogIntro")
        outer.addWidget(intro)
        tabs = QTabWidget()
        outer.addWidget(tabs, 1)
        for group, names in GROUPS.items():
            page = QWidget()
            form = QFormLayout(page)
            form.setContentsMargins(18, 18, 18, 18)
            form.setHorizontalSpacing(20)
            form.setVerticalSpacing(10)
            for name in names:
                if name in YES_NO or name in OPTIONS:
                    widget = ElegantComboBox()
                    widget.addItem("")
                    widget.addItems(["Yes", "No"] if name in YES_NO else OPTIONS[name])
                    widget.setEditable(False)
                elif name in TEXT_FIELDS:
                    widget = GrowingText(name)
                elif name == "Application Deadline":
                    widget = DeadlinePickerWidget()
                else:
                    widget = QLineEdit()
                widget.setObjectName("field")
                if name == "Application Deadline":
                    widget.setObjectName("deadlineField")
                self.fields[name] = widget
                if name in TEXT_FIELDS:
                    section = QVBoxLayout()
                    section.setSpacing(5)
                    tools = QHBoxLayout()
                    if name in CHECKLISTS:
                        self.check_buttons[name] = button("", lambda _, n=name: self.expand(n, True))
                        tools.addWidget(self.check_buttons[name])
                        self.update_check_button(name)
                    tools.addStretch()
                    expand = button(" Expand", lambda _, n=name: self.expand(n))
                    expand.setIcon(icon("expand"))
                    expand.setAccessibleName(f"Expand {name}")
                    tools.addWidget(expand)
                    section.addLayout(tools)
                    section.addWidget(widget)
                    form.addRow(name, section)
                else:
                    form.addRow(name, widget)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(page)
            tabs.addTab(scroll, group)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._validate_and_accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)
        for header, value in (record or {}).items():
            if header in self.fields:
                self._set_field(header, value)

    def update_check_button(self, name):
        try:
            items = checklist_items(self.checklists[CHECKLISTS[name]])
        except ValueError:
            self.check_buttons[name].setText("Check data")
            return
        self.check_buttons[name].setText("Checklist" + (f"  ·  {progress(items)}" if items else ""))

    def expand(self, name, show_checklist=False):
        field = self.fields[name]
        subtitle = "  ·  ".join(self.fields[key].text() for key in ("University", "Program Name")
                                if self.fields[key].text())
        try:
            dialog = ExpandedEditor(self, name, subtitle, field.toPlainText(), self.checklists.get(CHECKLISTS.get(name)))
        except ValueError:
            QMessageBox.warning(self, "Checklist unavailable", "Check the imported checklist data.")
            return
        if show_checklist:
            dialog.tabs.setCurrentIndex(1)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            if field.toPlainText() != dialog.text.toPlainText():
                field.selectAll()
                field.insertPlainText(dialog.text.toPlainText())
            if name in CHECKLISTS:
                self.checklists[CHECKLISTS[name]] = dialog.raw
                self.update_check_button(name)
        dialog.deleteLater()
        field.setFocus()

    def _set_field(self, name: str, value):
        widget = self.fields[name]
        value = text_value(value)
        if name == "Application Deadline":
            widget.set_value(value)
        elif isinstance(widget, QComboBox):
            if value and widget.findText(value) < 0:
                widget.addItem(value)
            widget.setCurrentText(value)
        elif isinstance(widget, QTextEdit):
            widget.setPlainText(value)
        else:
            widget.setText(value)

    def values(self) -> dict:
        result = {**self.metadata, **self.checklists}
        for header, widget in self.fields.items():
            if header == "Application Deadline":
                result[header] = widget.value()
            elif isinstance(widget, QComboBox):
                result[header] = widget.currentText().strip()
            elif isinstance(widget, QTextEdit):
                result[header] = widget.toPlainText().strip()
            else:
                result[header] = widget.text().strip()
        return result

    def _validate_and_accept(self):
        values = self.values()
        missing = [field for field in ("Country", "University", "Program Name") if not values[field]]
        if missing:
            QMessageBox.warning(self, "Required information", "Please fill in: " + ", ".join(missing))
            self.fields[missing[0]].setFocus()
            return
        try:
            validate_cells(values)
        except ValueError as exc:
            QMessageBox.warning(self, "Check the program details", str(exc))
            return
        self.accept()


class TrackerWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.preferences = QSettings(APP_NAME, "Workspace")
        self.store = UniversityStore()
        self.store.frequency = self.preferences.value("backupFrequency", BACKUP_OPTIONS[0])
        self.store.retention = self.preferences.value("backupCount", 10, type=int)
        self.columns = {}
        self.dark = False
        self.filtered: list[tuple[int, dict]] = []
        self.current_page = "Dashboard"
        self.events = []
        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(1100, 680)
        self.resize(1510, 960)
        self.scrolling = SmoothScrolling(self, self.preferences.value("smoothScrolling", True, type=bool))
        self.default_icon = default_icon()
        saved = self.preferences.value("customIcon")
        try:
            self._apply_icon(bytes(saved) if isinstance(saved, QByteArray) else None)
        except ValueError:
            self._apply_icon(None)
        self._build_shell()
        self._build_pages()
        self._install_shortcuts()
        self.apply_theme()
        QApplication.styleHints().colorSchemeChanged.connect(self.apply_theme)
        self.refresh_all()
        self.navigate("Dashboard")
        self.configure_reminders()
        self.statusBar().showMessage(f"Ready · database: {self.store.path}")

    def _build_shell(self):
        shell = QWidget()
        shell_layout = QHBoxLayout(shell)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        shell_layout.setSpacing(0)
        sidebar = self.sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(12, 16, 12, 12)
        side.setSpacing(2)
        brand_row = QHBoxLayout()
        self.brand = QLabel("UNI TRACKER")
        self.brand.setObjectName("brand")
        brand_row.addWidget(self.brand, 1)
        self.collapse = button("", self.toggle_sidebar, "sidebarToggle")
        self.collapse.setIcon(icon("sidebar", "#FFFFFF"))
        self.collapse.setIconSize(QSize(20, 20))
        brand_row.addWidget(self.collapse)
        side.addLayout(brand_row)
        self.tagline = QLabel("APPLICATION PLANNER")
        self.tagline.setObjectName("sideTagline")
        side.addWidget(self.tagline)
        side.addSpacing(6)
        self.nav_buttons = {}
        for name in ("Dashboard", "Insights", "Applications", "Board", "Calendar", "Deadlines",
                     "Eligibility", "Budget", "Compare", "Documents", "Data tools", "Recycle bin", "Settings"):
            if name == "Data tools":
                side.addSpacing(12)
            nav = button("", lambda _, page=name: self.navigate(page), "navButton")
            nav.setCheckable(True)
            nav.setIcon(icon(name, "#E1EDFF"))
            nav.setIconSize(QSize(20, 20))
            nav.setAccessibleName(name)
            nav.setToolTip(name)
            self.nav_buttons[name] = nav
            side.addWidget(nav)
        side.addStretch(1)
        self.sidebar_count = QLabel()
        self.sidebar_count.setObjectName("sidebarCount")
        side.addWidget(self.sidebar_count)
        self.sidebar_note = QLabel()
        self.update_sync_note()
        self.sidebar_note.setObjectName("sidebarFootnote")
        side.addWidget(self.sidebar_note)
        self.slide = QPropertyAnimation(sidebar, b"maximumWidth", self)
        self.slide.setDuration(160)
        self.slide.finished.connect(self.finish_sidebar)
        self.compact = self.preferences.value("compactSidebar", False, type=bool)
        self.finish_sidebar()
        shell_layout.addWidget(sidebar)
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(30, 23, 30, 14)
        content_layout.setSpacing(18)
        header = QHBoxLayout()
        title_col = QVBoxLayout()
        self.page_title = QLabel("Dashboard")
        self.page_title.setObjectName("pageTitle")
        self.page_subtitle = QLabel()
        self.page_subtitle.setObjectName("pageSubtitle")
        title_col.addWidget(self.page_title)
        title_col.addWidget(self.page_subtitle)
        header.addLayout(title_col)
        header.addStretch(1)
        search_action = button(" Search   Ctrl+K", self.quick_search, "secondaryButton")
        search_action.setIcon(icon("search"))
        header.addWidget(search_action)
        self.quick_add = QPushButton(" Add program")
        self.quick_add.setIcon(icon("plus", "#FFFFFF"))
        self.quick_add.setObjectName("primaryButton")
        self.quick_add.clicked.connect(self.add_record)
        header.addWidget(self.quick_add)
        content_layout.addLayout(header)
        self.stack = QStackedWidget()
        content_layout.addWidget(self.stack, 1)
        shell_layout.addWidget(content, 1)
        self.setCentralWidget(shell)

    def update_sync_note(self):
        connected = FolderSync(self.store, self.preferences).folder()
        self.sidebar_note.setText("Manual folder sync enabled" if connected else "Local storage · Sync off")

    def open_sync(self):
        dialog = SyncDialog(self)
        dialog.exec()
        dialog.deleteLater()

    def toggle_sidebar(self):
        self.compact = not self.compact
        self.preferences.setValue("compactSidebar", self.compact)
        self.slide.stop()
        self.slide.setStartValue(self.sidebar.width())
        self.sidebar.setMinimumWidth(76)
        self.sidebar_labels(True)
        self.slide.setEndValue(76 if self.compact else 230)
        self.slide.start()

    def sidebar_labels(self, compact):
        for widget in (self.brand, self.tagline, self.sidebar_count, self.sidebar_note):
            widget.setVisible(not compact)
        for name, nav in self.nav_buttons.items():
            nav.setText("" if compact else "   " + name)
            nav.setProperty("compact", compact)
            nav.style().unpolish(nav)
            nav.style().polish(nav)

    def finish_sidebar(self):
        self.sidebar.setFixedWidth(76 if self.compact else 230)
        self.sidebar_labels(self.compact)
        label = "Expand sidebar" if self.compact else "Collapse sidebar"
        self.collapse.setToolTip(label)
        self.collapse.setAccessibleName(label)

    def quick_search(self):
        dialog = QuickSearch(self, self.store.records, self.pages)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            if isinstance(dialog.choice, str):
                self.navigate(dialog.choice)
            else:
                index = dialog.choice
                reader = ProgramReader(self, self.store.records[index], GROUPS)
                if reader.exec() == QDialog.DialogCode.Accepted:
                    self._edit_index(index)
                reader.deleteLater()
        dialog.deleteLater()

    def toggle_flag(self, name):
        pairs = self._selected_pairs()
        if not pairs:
            return
        indexes = {i for i, _ in pairs}
        value = "" if all(r.get(name) == "Yes" for _, r in pairs) else "Yes"
        for _, record in pairs:
            record[name] = value
        if self._save_refresh(f"Updated {len(pairs)} program(s)"):
            selection = self.application_table.selectionModel()
            for row, (index, _) in enumerate(self.filtered):
                if index in indexes:
                    selection.select(self.application_table.model().index(row, 0),
                                     selection.SelectionFlag.Select | selection.SelectionFlag.Rows)

    def _build_bin(self, layout):
        self.bin_table = self._table(["UNIVERSITY", "PROGRAM", "COUNTRY", "DELETED"])
        self.bin_table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.columns[self.bin_table] = ColumnLayout(self.bin_table, self.preferences, "bin")
        self.bin_hint = plain_label("", "hint")
        layout.addWidget(self.bin_hint)
        layout.addWidget(self.bin_table, 1)
        actions = QHBoxLayout()
        self.recover_button = button(" Restore selected", self.restore_deleted, "primaryButton")
        self.recover_button.setIcon(icon("restore", "#FFFFFF"))
        self.purge_button = button("Delete permanently", self.purge_deleted, "dangerButton")
        self.bin_table.itemSelectionChanged.connect(self.bin_selection)
        actions.addWidget(self.recover_button)
        actions.addStretch()
        actions.addWidget(self.purge_button)
        layout.addLayout(actions)

    def refresh_bin(self):
        rows = [([r.get(key, "") for key in ("University", "Program Name", "Country", DELETED)], i)
                for i, r in reversed(list(enumerate(self.store.trash)))]
        self.bin_table.clearSelection()
        self._fill_table(self.bin_table, rows)
        self.bin_hint.setText(f"{len(rows)} deleted program(s) · Select rows to restore. Backups may contain earlier copies."
                              if rows else "Your recycle bin is empty. Deleted programs will appear here.")
        self.bin_selection()

    def bin_selection(self):
        indexes = {self.bin_table.item(i.row(), 0).data(Qt.ItemDataRole.UserRole)
                   for i in self.bin_table.selectionModel().selectedRows()}
        self.recover_button.setEnabled(bool(indexes))
        self.purge_button.setEnabled(bool(indexes))
        return indexes

    def restore_deleted(self):
        indexes = self.bin_selection()
        count = self.store.recover(indexes)
        if count and not self._save_refresh(f"Restored {count} program(s)"):
            return
        if count < len(indexes):
            QMessageBox.information(self, "Matching programs", "Some programs have the same university, "
                                    "program and country as an active record. They stayed in the recycle bin.")

    def purge_deleted(self):
        indexes = self.bin_selection()
        if not indexes:
            return
        if QMessageBox.question(self, "Permanently delete programs",
                                f"Remove {len(indexes)} program(s) permanently from this database?\n"
                                "You can no longer restore them from the recycle bin. Backups are unaffected.",
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            self.store.trash = [r for i, r in enumerate(self.store.trash) if i not in indexes]
            self._save_refresh("Removed selected programs from the recycle bin")

    def _apply_icon(self, custom):
        data = custom or self.default_icon
        artwork = window_icon(data)
        QApplication.instance().setWindowIcon(artwork)
        self.setWindowIcon(artwork)
        if hasattr(self, "tray"):
            self.tray.setIcon(artwork)
        if hasattr(self, "icon_preview"):
            self.icon_preview.setPixmap(artwork.pixmap(40))
        if getattr(sys, "frozen", False) and (app_root() / "installed-mode.txt").is_file():
            try:
                update_shortcut(data_root() / "Shortcut.ico", data)
            except OSError as exc:
                QMessageBox.warning(self, "Application icon",
                                    f"Windows could not update the shortcut icon.\n{exc}")

    def choose_icon(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose application icon", "", IMAGE_FILTER)
        if path:
            try:
                data = icon_bytes(Path(path))
                self._apply_icon(data)
            except (OSError, ValueError) as exc:
                QMessageBox.warning(self, "Application icon", str(exc))
                return
            self.preferences.setValue("customIcon", QByteArray(data))

    def reset_icon(self):
        self._apply_icon(None)
        self.preferences.remove("customIcon")

    def _toggle_scrolling(self, enabled):
        self.scrolling.set_enabled(enabled)
        self.preferences.setValue("smoothScrolling", enabled)

    def _build_settings(self, layout):
        def card(title, description):
            panel = QFrame()
            panel.setObjectName("panel")
            box = QVBoxLayout(panel)
            box.setContentsMargins(20, 16, 20, 16)
            box.addWidget(plain_label(title, "sectionTitle"))
            box.addWidget(plain_label(description, "hint"))
            layout.addWidget(panel)
            return box

        look = card("Appearance", "Choose a color theme or follow your Windows settings.")
        row = QHBoxLayout()
        self.theme_choice = self._combo(["Light", "Dark", "System"])
        self.theme_choice.setCurrentText(self.preferences.value("theme", "Light"))
        self.theme_choice.setAccessibleName("Color theme")
        self.theme_choice.currentTextChanged.connect(self.apply_theme)
        row.addWidget(self.theme_choice, 1)
        row.addWidget(button("Toggle sidebar", self.toggle_sidebar))
        row.addWidget(button("Reset table columns", self.reset_columns))
        look.addLayout(row)
        artwork = QHBoxLayout()
        self.icon_preview = QLabel()
        self.icon_preview.setFixedSize(40, 40)
        self.icon_preview.setPixmap(self.windowIcon().pixmap(40))
        artwork.addWidget(self.icon_preview)
        artwork.addWidget(plain_label("Application icon"))
        artwork.addWidget(button("Choose image…", self.choose_icon))
        artwork.addWidget(button("Use default", self.reset_icon))
        artwork.addStretch()
        self.smooth_scroll = QCheckBox("Smooth scrolling")
        self.smooth_scroll.setChecked(self.scrolling.enabled)
        self.smooth_scroll.toggled.connect(self._toggle_scrolling)
        artwork.addWidget(self.smooth_scroll)
        look.addLayout(artwork)

        reminders = card("Calendar and document reminders", "Get an alert when an open item enters its reminder window "
                         "and again on the due date. The app must be running.")
        self._build_reminders(reminders)

        protection = card("Automatic backups", "Keep a copy of the previous database, including all documents, before saving changes. "
                          "Daily backups capture the first change of each day. Older automatic copies rotate on the next backup.")
        policy = QHBoxLayout()
        self.frequency = self._combo(list(BACKUP_OPTIONS))
        self.frequency.setCurrentText(self.store.frequency)
        self.frequency.setAccessibleName("Backup frequency")
        self.retention = self._combo(["5", "10", "20", "50"])
        self.retention.setCurrentText(str(self.store.retention))
        self.retention.setAccessibleName("Automatic backups to keep")
        policy.addWidget(self.frequency, 1)
        policy.addWidget(QLabel("Copies to keep"))
        policy.addWidget(self.retention, 1)
        self.frequency.currentTextChanged.connect(self.backup_policy)
        self.retention.currentTextChanged.connect(self.backup_policy)
        protection.addLayout(policy)
        self.backup_picker = self._combo([])
        self.backup_picker.setAccessibleName("Select backup")
        self.restore_button = button("Restore backup", self.restore_backup)
        self.folder_button = button("Open backups", self.show_backups)
        recovery = QHBoxLayout()
        recovery.addWidget(self.backup_picker, 1)
        recovery.addWidget(self.restore_button)
        recovery.addWidget(self.folder_button)
        protection.addLayout(recovery)
        protection.addWidget(plain_label(str(self.store.backups), "hint"))
        protection.addWidget(button("Manage folder sync…", self.open_sync))
        workspace = card("Workspace", "Drag table headers to reorder them. Right-click a header to hide or show "
                         "columns. Press Ctrl+K to find any active program or open a page.")
        workspace.addWidget(plain_label(f"{APP_NAME}  ·  Version {APP_VERSION}", "detailSubtitle"))
        layout.addStretch()

    @staticmethod
    def new_date_picker():
        picker = PlannerDateEdit()
        picker.setObjectName("plannerDate")
        picker.setCalendarPopup(True)
        picker.setMinimumDate(QDate(1900, 1, 1))
        picker.setMaximumDate(QDate(9998, 12, 31))
        picker.calendarWidget().setObjectName("deadlineCalendar")
        picker.calendarWidget().setVerticalHeaderFormat(QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader)
        picker.calendarWidget().setMinimumSize(330, 260)
        return picker

    def _build_reminders(self, box):
        controls = QHBoxLayout()
        self.desktop_alerts = QCheckBox("Desktop notifications")
        self.desktop_alerts.setChecked(self.preferences.value("desktopAlerts", False, type=bool))
        self.lead_days = QSpinBox()
        self.lead_days.setRange(0, 365)
        self.lead_days.setKeyboardTracking(False)
        self.lead_days.setSuffix(" days before")
        self.lead_days.setSpecialValueText("On due date")
        self.lead_days.setValue(self.preferences.value("leadDays", 7, type=int))
        self.lead_days.setAccessibleName("Default reminder")
        controls.addWidget(self.desktop_alerts)
        controls.addStretch()
        controls.addWidget(QLabel("Default reminder"))
        controls.addWidget(self.lead_days)
        box.addLayout(controls)
        self.alert_hint = plain_label("", "hint")
        box.addWidget(self.alert_hint)
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        self.tray.setToolTip(APP_NAME)
        self.alert_documents = False
        self.tray.messageClicked.connect(self.open_reminder)
        self.tray.activated.connect(self.tray_activated)
        self.desktop_alerts.toggled.connect(self.configure_reminders)
        self.lead_days.valueChanged.connect(self.configure_reminders)
        self.current_day = date.today()
        self.reminder_timer = QTimer(self)
        self.reminder_timer.timeout.connect(self.check_reminders)
        self.reminder_timer.start(60000)

    def open_reminder(self):
        if self.alert_documents:
            self.showNormal()
            self.raise_()
            self.activateWindow()
            self.documents.open_program(None)
        else:
            self.show_agenda()

    def show_agenda(self):
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()
        self.navigate("Calendar")
        self.planner.view.setCurrentText("Agenda")
        self.planner.type_filter.setCurrentIndex(0)
        self.planner.include_done.setChecked(False)
        self.planner.refresh()

    def tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.show_agenda()

    def configure_reminders(self, *_):
        enabled = self.desktop_alerts.isChecked()
        self.preferences.setValue("desktopAlerts", enabled)
        self.preferences.setValue("leadDays", self.lead_days.value())
        supported = QSystemTrayIcon.isSystemTrayAvailable() and QSystemTrayIcon.supportsMessages()
        self.tray.setVisible(enabled and supported)
        if enabled and not supported:
            self.alert_hint.setText("Desktop alerts are unavailable here. Use the agenda or export a calendar.")
        else:
            self.alert_hint.setText("Document expiry uses the default lead time. Set custom event reminders in Calendar.")
        if enabled and supported:
            self.check_reminders()

    def check_reminders(self):
        today = date.today()
        if today != self.current_day:
            self.current_day = today
            self.documents.filter()
            if self.current_page == "Insights":
                self.insights.refresh()
            self.refresh_dashboard()
            self.refresh_deadlines()
            self.planner.refresh()
            self.refresh_applications()
        if not self.tray.isVisible():
            return
        previous = self.preferences.value("sentReminders", [], type=list)
        sent = {key for key in previous if isinstance(key, str) and key.count("|") == 3
                and key.split("|")[1] >= today.isoformat()}
        batch = reminder_batch(self.events, today, self.lead_days.value(), sent)
        documents = dict(expiry_reminders(self.documents.docs, today, self.lead_days.value(), sent))
        if batch or documents:
            self.alert_documents = bool(documents)
            lines = list(documents.values())
            lines.extend(f"{e.title} · {self.store.records[e.index]['University']} · {e.due:%d %b}"
                         for e in batch.values())
            if len(lines) > 3:
                lines = lines[:3] + [f"+ {len(lines)-3} more reminders"]
            self.tray.showMessage(APP_NAME, "\n".join(lines), QSystemTrayIcon.MessageIcon.Information, 10000)
            sent.update(batch)
            sent.update(documents)
        if batch or documents or len(sent) != len(previous):
            self.preferences.setValue("sentReminders", sorted(sent))

    def closeEvent(self, event):
        self.reminder_timer.stop()
        self.tray.hide()
        super().closeEvent(event)

    def show_backups(self):
        try:
            self.store.backups.mkdir(exist_ok=True)
            os.startfile(str(self.store.backups))
        except (AttributeError, OSError) as exc:
            QMessageBox.warning(self, "Cannot open folder", str(exc))

    def backup_policy(self):
        self.store.frequency = self.frequency.currentText()
        self.store.retention = int(self.retention.currentText())
        self.preferences.setValue("backupFrequency", self.store.frequency)
        self.preferences.setValue("backupCount", self.store.retention)

    def refresh_backups(self):
        self.backup_picker.clear()
        for path in self.store.snapshots():
            stamp = datetime.strptime(path.stem, "auto_%Y%m%d_%H%M%S_%f")
            self.backup_picker.addItem(stamp.strftime("%d %b %Y  ·  %H:%M:%S.%f")[:-3], str(path))
        available = bool(self.backup_picker.count())
        self.restore_button.setEnabled(available)
        self.backup_picker.setEnabled(available)
        if not available:
            self.backup_picker.addItem("No automatic backups yet")

    def restore_backup(self):
        path = self.backup_picker.currentData()
        if not path:
            return
        self.confirm_restore(Path(path))

    def choose_backup(self):
        path, _ = QFileDialog.getOpenFileName(self, "Restore backup", "", "Tracker backups (*.sqlite3)")
        if path:
            self.confirm_restore(Path(path))

    def confirm_restore(self, path):
        if QMessageBox.question(self, "Restore backup",
                                f"Replace all programs, deleted records and document versions with the backup in "
                                f"{path.name}?\nThe current database will be backed up first.",
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        try:
            self.store.restore(path)
        except Exception as exc:
            QMessageBox.critical(self, "Could not restore backup", str(exc))
            return
        self.refresh_all()
        self.statusBar().showMessage("Database restored", 6000)

    def reset_columns(self):
        for layout in self.columns.values():
            layout.reset()
        self.statusBar().showMessage("Default table columns restored", 4000)

    def apply_theme(self, *_):
        theme = self.theme_choice.currentText()
        self.preferences.setValue("theme", theme)
        self.dark = theme == "Dark" or (theme == "System" and
                                       QApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark)
        self.setProperty("dark", self.dark)
        self.setStyleSheet(STYLESHEET + WORKSPACE_STYLE + PLANNER_STYLE +
                           (DARK_STYLE + PLANNER_DARK if self.dark else ""))
        for combo in self.findChildren(ElegantComboBox):
            combo.set_popup_theme()
        palette = self.compare_list.palette()
        colors = ("#132338", "#1B314A", "#E3EDFF", "#315994", "#FFFFFF") if self.dark else (
            "#FFFFFF", "#F3F7FC", "#24425F", "#DCEBFF", "#123A63")
        for role, color in zip(("Base", "AlternateBase", "Text", "Highlight", "HighlightedText"), colors):
            palette.setColor(getattr(QPalette.ColorRole, role), QColor(color))
        self.compare_list.setPalette(palette)
        self._format_comparison_table()
        self._selection_changed()

    def _build_pages(self):
        self.pages = {}
        for name in self.nav_buttons:
            page = QWidget()
            layout = QVBoxLayout(page)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(16)
            self.stack.addWidget(page)
            self.pages[name] = page
        self._build_dashboard(self.pages["Dashboard"].layout())
        self.insights = Insights(self)
        self.pages["Insights"].layout().addWidget(self.insights)
        self._build_applications(self.pages["Applications"].layout())
        self._build_deadlines(self.pages["Deadlines"].layout())
        self._build_compare(self.pages["Compare"].layout())
        self.eligibility = Eligibility(self)
        self.pages["Eligibility"].layout().addWidget(self.eligibility)
        self.budgets = Budgets(self)
        self.pages["Budget"].layout().addWidget(self.budgets)
        self.documents = Documents(self, DeadlinePickerWidget)
        self.pages["Documents"].layout().addWidget(self.documents)
        tools = QScrollArea()
        tools.setWidgetResizable(True)
        content = QWidget()
        self._build_tools(QVBoxLayout(content))
        tools.setWidget(content)
        self.pages["Data tools"].layout().addWidget(tools)
        self._build_bin(self.pages["Recycle bin"].layout())
        self.planner = Planner(self)
        self.board = Board(self, STAGES)
        self.pages["Calendar"].layout().addWidget(self.planner)
        self.pages["Board"].layout().addWidget(self.board)
        settings = QScrollArea()
        settings.setWidgetResizable(True)
        content = QWidget()
        self._build_settings(QVBoxLayout(content))
        settings.setWidget(content)
        self.pages["Settings"].layout().addWidget(settings)

    def _build_dashboard(self, layout):
        cards = QGridLayout()
        cards.setSpacing(12)
        self.stat_values = {}
        for column, (key, label, color) in enumerate((
            ("total", "PROGRAMS TRACKED", "blue"), ("active", "IN PROGRESS", "purple"),
            ("accepted", "OFFERS RECEIVED", "green"), ("upcoming", "DUE IN 14 DAYS", "orange"),
        )):
            card = QFrame()
            card.setObjectName("statCard")
            box = QVBoxLayout(card)
            box.setContentsMargins(18, 12, 18, 12)
            small = QLabel(label)
            small.setObjectName("statLabel")
            value = QLabel("0")
            value.setObjectName(f"statValue_{color}")
            box.addWidget(small)
            box.addWidget(value)
            cards.addWidget(card, 0, column)
            self.stat_values[key] = value
        layout.addLayout(cards)
        row = QHBoxLayout()
        row.setSpacing(14)
        self.stage_chart = Distribution(ring=True)
        self.country_chart = Distribution()
        for title, subtitle, chart, field in (
            ("Application status", "Choose a stage to view programs", self.stage_chart, "Application Status"),
            ("Countries", "Choose a country to view programs", self.country_chart, "Country"),
        ):
            panel = QFrame()
            panel.setObjectName("panel")
            box = QVBoxLayout(panel)
            box.setContentsMargins(18, 14, 18, 12)
            box.addWidget(self._section_title(title, subtitle))
            box.addWidget(chart, 1)
            chart.chosen.connect(lambda value, key=field: self.open_breakdown(key, value))
            row.addWidget(panel, 1)
        layout.addLayout(row, 2)
        deadline_card = QFrame()
        deadline_card.setObjectName("panel")
        deadline_layout = QVBoxLayout(deadline_card)
        deadline_layout.setContentsMargins(20, 18, 20, 18)
        heading = QHBoxLayout()
        heading.addWidget(self._section_title("Deadline center", "Open items due within 60 days and overdue items"), 1)
        heading.addWidget(button("Next steps", self.show_next_steps))
        self.task_link = button("Tasks", self.show_tasks)
        heading.addWidget(self.task_link)
        heading.addWidget(button("Calendar", lambda: self.navigate("Calendar")))
        deadline_layout.addLayout(heading)
        self.dashboard_table = self._table(["DUE", "UNIVERSITY", "PROGRAM", "STATUS", "DAYS", "ITEM"])
        self.columns[self.dashboard_table] = ColumnLayout(self.dashboard_table, self.preferences, "dashboard13")
        self.dashboard_table.cellDoubleClicked.connect(self._open_table_record)
        deadline_layout.addWidget(self.dashboard_table, 1)
        layout.addWidget(deadline_card, 3)

    def _build_applications(self, layout):
        filters = QFrame()
        filters.setObjectName("panel")
        filter_layout = QGridLayout(filters)
        self.filter_grid = QGridLayout()
        self.filter_grid.setSpacing(8)
        filter_layout.addLayout(self.filter_grid, 1, 0, 1, 6)
        filter_layout.setContentsMargins(14, 12, 14, 12)
        filter_layout.setHorizontalSpacing(9)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search universities, programs, notes…")
        self.search.textChanged.connect(self._debounce_refresh)
        filter_layout.addWidget(self.search, 0, 0, 1, 2)
        filter_layout.setColumnStretch(0, 1)
        self.filter_status = self._combo(["All statuses"] + STAGES)
        self.filter_priority = self._combo(["All priorities"] + OPTIONS["Priority"])
        self.filter_country = self._combo(["All countries"])
        self.filter_degree = self._combo(["All degrees", *OPTIONS["Degree Level"]])
        self.filter_deadline = self._combo(["Any deadline", "Overdue", "Next 14 days", "Next 30 days", "Next 60 days", "No deadline"])
        self.sort_combo = self._combo(["Recent first", "A–Z", "Due first", "Priority first"])
        self.sort_combo.setAccessibleName("Sort programs")
        self.filter_widgets = (self.filter_status, self.filter_priority, self.filter_country,
                               self.filter_degree, self.filter_deadline, self.sort_combo)
        self.filter_frame = filters
        self.filter_count = 0
        self.fit_filters()
        filters.installEventFilter(self)
        for widget in self.filter_widgets:
            widget.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            widget.setMinimumWidth(100)
            widget.setToolTip(widget.currentText())
            widget.currentTextChanged.connect(widget.setToolTip)
            widget.currentTextChanged.connect(self._debounce_refresh)
        layout.addWidget(filters)
        self.favorite_filter = button(" Favorites", self.refresh_applications)
        self.favorite_filter.setCheckable(True)
        self.favorite_filter.setIcon(icon("star", "#E2A123", True))
        filter_layout.addWidget(self.favorite_filter, 0, 2)
        self.pin_filter = button(" Pinned", self.refresh_applications)
        self.pin_filter.setCheckable(True)
        self.pin_filter.setIcon(icon("pin"))
        filter_layout.addWidget(self.pin_filter, 0, 3)
        choose = button(" Columns", lambda: self.columns[self.application_table].menu(
            choose.mapToGlobal(choose.rect().bottomLeft())))
        choose.setIcon(icon("columns"))
        filter_layout.addWidget(choose, 0, 4)
        split = self.application_split = QSplitter(Qt.Orientation.Horizontal)
        split.setHandleWidth(14)
        split.setChildrenCollapsible(False)
        table_panel = QFrame()
        table_panel.setObjectName("panel")
        table_layout = QVBoxLayout(table_panel)
        table_layout.setContentsMargins(12, 12, 12, 12)
        self.application_table = self._table(["UNIVERSITY", "PROGRAM", "COUNTRY", "DEGREE", "STATUS", "PRIORITY", "DEADLINE"])
        self.columns[self.application_table] = ColumnLayout(self.application_table, self.preferences, "applications")
        self.application_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.application_table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.application_table.itemSelectionChanged.connect(self._selection_changed)
        self.application_table.cellDoubleClicked.connect(lambda *_: self.edit_record())
        self.application_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.application_table.customContextMenuRequested.connect(self._application_context_menu)
        table_layout.addWidget(self.application_table, 1)
        actions = QHBoxLayout()
        self.view_button = button("View details", self.view_details, "secondaryButton")
        self.view_button.setIcon(icon("eye"))
        actions.addWidget(self.view_button)
        self.flag_buttons = {}
        for name, symbol in zip(FLAGS, ("star", "pin")):
            control = button("", lambda _, flag=name: self.toggle_flag(flag))
            control.setIcon(icon(symbol))
            control.setIconSize(QSize(18, 18))
            self.flag_buttons[name] = control
            actions.addWidget(control)
        for label, callback, kind in (("Edit", self.edit_record, "secondaryButton"),
                                      ("Duplicate", self.duplicate_record, "secondaryButton"),
                                      ("Delete", self.delete_records, "dangerButton")):
            action = button(label, callback, kind)
            action.setIcon(icon({"Edit": "edit", "Duplicate": "copy", "Delete": "Recycle bin"}[label],
                                "#D45863" if label == "Delete" else "#548AD1"))
            actions.addWidget(action)
        actions.addStretch(1)
        table_layout.addLayout(actions)
        split.addWidget(table_panel)
        self.preview_toggle = button("Hide preview", self.toggle_preview)
        filter_layout.addWidget(self.preview_toggle, 0, 5)
        detail = self.preview = QFrame()
        detail.setObjectName("panel")
        detail.setMinimumWidth(245)
        detail_layout = QVBoxLayout(detail)
        detail_layout.setContentsMargins(20, 18, 20, 18)
        self.detail_title = plain_label("Nothing selected", "detailTitle")
        self.detail_subtitle = plain_label("Choose a row to preview its key information.", "detailSubtitle")
        self.detail_body = QTextBrowser()
        self.detail_body.setObjectName("detailBody")
        detail_layout.addWidget(self.detail_title)
        detail_layout.addWidget(self.detail_subtitle)
        detail_layout.addWidget(self.detail_body, 1)
        self.read_more = button("Read more", lambda: self.view_details(self.preview_field), "primaryButton")
        detail_layout.addWidget(self.read_more)
        open_link = QPushButton("Open university / portal")
        open_link.setIcon(icon("open"))
        open_link.setObjectName("secondaryButton")
        open_link.clicked.connect(self.open_website)
        detail_layout.addWidget(open_link)
        split.addWidget(detail)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 0)
        split.setSizes([1000, self.preferences.value("previewWidth", 320, type=int)])
        split.splitterMoved.connect(self.remember_preview)
        layout.addWidget(split, 1)
        if self.preferences.value("previewHidden", False, type=bool):
            self.toggle_preview()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize and watched is self.filter_frame:
            self.fit_filters()
        return super().eventFilter(watched, event)

    def fit_filters(self):
        columns = 6 if self.filter_frame.width() >= 1100 else 3
        if self.filter_count == columns:
            return
        self.filter_count = columns
        for index, widget in enumerate(self.filter_widgets):
            self.filter_grid.removeWidget(widget)
            self.filter_grid.setColumnStretch(index, int(index < columns))
            self.filter_grid.addWidget(widget, index // columns, index % columns)

    def remember_preview(self):
        if not self.preview.isHidden():
            self.preferences.setValue("previewWidth", self.application_split.sizes()[1])

    def toggle_preview(self):
        hide = not self.preview.isHidden()
        self.preview.setHidden(hide)
        self.preview_toggle.setText("Show preview" if hide else "Hide preview")
        self.preferences.setValue("previewHidden", hide)

    def view_details(self, focus_field=None):
        pairs = self._selected_pairs()
        if len(pairs) != 1:
            return
        index, record = pairs[0]
        dialog = ProgramReader(self, record, GROUPS, focus_field)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._edit_index(index)
        dialog.deleteLater()

    def _build_deadlines(self, layout):
        intro = QLabel("Open deadlines and dated tasks, sorted by date. Double-click an item to edit it.")
        intro.setObjectName("hint")
        layout.addWidget(intro)
        panel = QFrame()
        panel.setObjectName("panel")
        box = QVBoxLayout(panel)
        box.setContentsMargins(12, 12, 12, 12)
        self.deadline_table = self._table(["DUE DATE", "DAYS", "UNIVERSITY", "PROGRAM", "COUNTRY", "STATUS", "REMINDER", "ITEM"])
        self.columns[self.deadline_table] = ColumnLayout(self.deadline_table, self.preferences, "deadlines13")
        self.deadline_table.cellDoubleClicked.connect(self._open_table_record)
        box.addWidget(self.deadline_table)
        layout.addWidget(panel, 1)

    def _build_compare(self, layout):
        intro = QLabel("Select up to four programs. Choose two or more to rank them by your priorities.")
        intro.setObjectName("hint")
        layout.addWidget(intro)
        split = QHBoxLayout()
        left = QFrame()
        left.setObjectName("panel")
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(16, 16, 16, 16)
        left_layout.addWidget(self._section_title("Your shortlist", "Click a row to toggle selection"))
        self.compare_list = QListWidget()
        self.compare_list.setObjectName("compareList")
        self.compare_list.setAlternatingRowColors(True)
        self.compare_list.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        self.compare_list.setWordWrap(True)
        self.compare_list.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.compare_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.compare_list.itemSelectionChanged.connect(self._compare_selection_changed)
        left_layout.addWidget(self.compare_list, 1)
        self.compare_selection_hint = QLabel("0 of 4 selected")
        self.compare_selection_hint.setObjectName("hint")
        left_layout.addWidget(self.compare_selection_hint)
        self.weighted_button = button("Weighted comparison…", self.weighted_comparison, "primaryButton")
        self.weighted_button.setToolTip("Select two to four programs to rank them")
        self.weighted_button.setEnabled(False)
        left_layout.addWidget(self.weighted_button)
        left_layout.addWidget(button("Clear selection", self.compare_list.clearSelection))
        split.addWidget(left, 1)
        right = QFrame()
        right.setObjectName("panel")
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(16, 16, 16, 16)
        right_layout.addWidget(self._section_title("Side-by-side", "Net cost uses confirmed funding for the full program"))
        self.comparison_table = self._table(["DETAIL", "SELECT PROGRAMS"])
        self.comparison_table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.comparison_table.horizontalHeader().setMinimumHeight(62)
        self.comparison_table.setRowCount(len(COMPARE_FIELDS))
        for row, field in enumerate(COMPARE_FIELDS):
            self.comparison_table.setItem(row, 0, QTableWidgetItem(field))
        prompt = QTableWidgetItem("Choose programs from the shortlist.")
        prompt.setToolTip(prompt.text())
        self.comparison_table.setItem(0, 1, prompt)
        self._format_comparison_table()
        right_layout.addWidget(self.comparison_table, 1)
        split.addWidget(right, 2)
        layout.addLayout(split, 1)

    def _build_tools(self, layout):
        layout.addWidget(plain_label("Use a full backup to transfer programs and all attached files.", "hint"))
        grid = QGridLayout()
        grid.setSpacing(14)
        tools = [
            ("Folder sync", "Preview and transfer your library through a private shared folder.", "Sync library…", self.open_sync),
            ("Full backup", "Save programs, the recycle bin and all document versions.", "Create backup…", self.backup_database),
            ("Restore database", "Replace all data from a saved SQLite backup.", "Choose backup…", self.choose_backup),
            ("Import programs", "Merge active rows from a tracker workbook or CSV file.", "Import Excel or CSV…", self.import_csv),
            ("Export workbook", "All programs and recycle bin, without attached files.", "Export Excel…", self.export_excel),
            ("Export shortlist", "Save currently filtered applications without files.", "Export CSV…", self.export_csv),
            ("Open data folder", "Find the database and automatic backups.", "Open folder", self.open_data_folder),
            ("Reload database", "Read changes saved in another window.", "Reload data", self.reload_database),
        ]
        for index, (title, description, action, callback) in enumerate(tools):
            card = QFrame()
            card.setObjectName("toolCard")
            box = QVBoxLayout(card)
            box.setContentsMargins(20, 18, 20, 18)
            heading = QLabel(title)
            heading.setObjectName("toolTitle")
            desc = QLabel(description)
            desc.setWordWrap(True)
            desc.setObjectName("hint")
            button = QPushButton(action)
            button.setObjectName("secondaryButton")
            button.clicked.connect(callback)
            box.addWidget(heading)
            box.addWidget(desc, 1)
            box.addWidget(button)
            grid.addWidget(card, index // 2, index % 2)
        layout.addLayout(grid)
        layout.addStretch(1)
        location_note = plain_label(f"Database location\n{self.store.path}")
        location_note.setObjectName("pathNote")
        layout.addWidget(location_note)

    def _section_title(self, title: str, subtitle: str) -> QWidget:
        wrapper = QWidget()
        wrapper.setObjectName("sectionHeading")
        box = QVBoxLayout(wrapper)
        box.setContentsMargins(0, 0, 0, 8)
        box.setSpacing(3)
        label = QLabel(title)
        label.setObjectName("sectionTitle")
        note = QLabel(subtitle)
        note.setObjectName("hint")
        note.setWordWrap(True)
        box.addWidget(label)
        box.addWidget(note)
        return wrapper

    def _table(self, headers: list[str]) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.verticalHeader().setVisible(False)
        table.setAlternatingRowColors(True)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setShowGrid(False)
        table.setWordWrap(True)
        table.setTextElideMode(Qt.TextElideMode.ElideNone)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        header = table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setStretchLastSection(False)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setDefaultSectionSize(132)
        header.setMinimumSectionSize(76)
        header.setMaximumSectionSize(360)
        header.setResizeContentsPrecision(100)
        table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        return table

    def _combo(self, values: list[str]) -> QComboBox:
        widget = ElegantComboBox()
        widget.addItems(values)
        return widget

    def _install_shortcuts(self):
        for sequence, callback in (("Ctrl+T", self.show_tasks), ("Ctrl+K", self.quick_search), ("Ctrl+,", lambda: self.navigate("Settings")),
                                   ("Ctrl+N", self.add_record), ("Ctrl+E", self.export_csv),
                                   ("Ctrl+I", self.import_csv), ("Ctrl+D", self.duplicate_record),
                                   ("Delete", lambda: self.delete_records() if self.current_page == "Applications"
                                    and self.application_table.hasFocus() else None), ("Ctrl+F", lambda: (self.navigate("Applications"), self.search.setFocus()))):
            action = QAction(self)
            action.setShortcut(QKeySequence(sequence))
            action.triggered.connect(callback)
            self.addAction(action)

    def show_next_steps(self):
        self.navigate("Insights")
        self.insights.tabs.setCurrentIndex(3)

    def show_tasks(self):
        self.navigate("Calendar")
        self.planner.view.setCurrentText("Tasks")

    def navigate(self, page: str):
        self.current_page = page
        self.stack.setCurrentWidget(self.pages[page])
        self.page_title.setText(page)
        subtitles = {"Dashboard": "Your shortlist, progress and upcoming deadlines",
                     "Insights": "Explore outcomes, workload and personalized next steps",
                     "Applications": "Search, sort, and manage your program shortlist",
                     "Board": "Drag cards between stages to update application status",
                     "Calendar": "Plan tasks, applications and other important dates",
                     "Deadlines": "Stay ahead of important application dates",
                     "Compare": "Make informed choices side by side",
                     "Eligibility": "Check your profile against recorded admission requirements",
                     "Budget": "Compare costs and funding within each currency",
                     "Documents": "Keep versions, track expiry dates and reuse files across applications",
                     "Data tools": "Import, export and manage your local database",
                     "Recycle bin": "Restore deleted programs or remove them from this database",
                     "Settings": "Appearance, reminders, tables and automatic backups"}
        self.page_subtitle.setText(subtitles[page])
        for name, button in self.nav_buttons.items():
            button.setChecked(name == page)
        if page == "Applications":
            self.refresh_applications()
        elif page == "Insights":
            self.insights.refresh()
        elif page == "Compare":
            self.refresh_compare_choices()
        elif page == "Board":
            self.board.refresh()

    def open_breakdown(self, field, value):
        self.search.clear()
        for combo in (self.filter_status, self.filter_country, self.filter_degree,
                      self.filter_priority, self.filter_deadline):
            combo.setCurrentIndex(0)
        self.favorite_filter.setChecked(False)
        self.pin_filter.setChecked(False)
        combo = self.filter_country if field == "Country" else self.filter_status
        combo.setCurrentText(value or "Unspecified")
        if hasattr(self, "search_timer"):
            self.search_timer.stop()
        self.navigate("Applications")

    def _debounce_refresh(self):
        if not hasattr(self, "search_timer"):
            self.search_timer = QTimer(self)
            self.search_timer.setSingleShot(True)
            self.search_timer.timeout.connect(self.refresh_applications)
        self.search_timer.start(170)

    def _selected_pairs(self) -> list[tuple[int, dict]]:
        rows = sorted({item.row() for item in self.application_table.selectedItems()})
        result = []
        for row in rows:
            cell = self.application_table.item(row, 0)
            if cell:
                index = cell.data(Qt.ItemDataRole.UserRole)
                if isinstance(index, int) and 0 <= index < len(self.store.records):
                    result.append((index, self.store.records[index]))
        return result

    def _fill_table(self, table: QTableWidget, rows: list[tuple[list[str], int | None]]):
        table.setUpdatesEnabled(False)
        table.clearContents()
        table.setRowCount(len(rows))
        for row_index, (values, record_index) in enumerate(rows):
            for column in range(table.columnCount()):
                value = values[column] if column < len(values) else ""
                cell = QTableWidgetItem(value or "—")
                cell.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                cell.setToolTip(value or "—")
                if record_index is not None:
                    cell.setData(Qt.ItemDataRole.UserRole, record_index)
                if table is self.application_table and column in (0, 1):
                    flag = FLAGS[column]
                    if self.store.records[record_index].get(flag) == "Yes":
                        symbol, color = (("star", "#E2A123"), ("pin", "#478CF1"))[column]
                        cell.setIcon(icon(symbol, color, True))
                        cell.setToolTip(f"{flag} · {cell.text()}")
                table.setItem(row_index, column, cell)
        layout = self.columns.get(table)
        if layout is None or not layout.custom:
            if layout:
                layout.busy = True
            table.resizeColumnsToContents()
            if layout:
                layout.busy = False
        table.resizeRowsToContents()
        table.setUpdatesEnabled(True)

    def refresh_applications(self, *_):
        if not hasattr(self, "application_table"):
            return
        query = self.search.text().strip().casefold()
        today = date.today()
        selected_status = self.filter_status.currentText()
        selected_priority = self.filter_priority.currentText()
        selected_country = self.filter_country.currentText()
        selected_degree = self.filter_degree.currentText()
        deadline_mode = self.filter_deadline.currentText()
        results = []
        for index, record in enumerate(self.store.records):
            if query and query not in " ".join(text_value(record.get(header)) for header in HEADERS).casefold():
                continue
            if self.favorite_filter.isChecked() and record.get("Favorite") != "Yes":
                continue
            if self.pin_filter.isChecked() and record.get("Pinned") != "Yes":
                continue
            if self.filter_status.currentIndex() and (record.get("Application Status") or "Unspecified") != selected_status:
                continue
            if selected_priority != "All priorities" and record.get("Priority") != selected_priority:
                continue
            if self.filter_country.currentIndex() and (record.get("Country") or "Unspecified") != selected_country:
                continue
            if selected_degree != "All degrees" and record.get("Degree Level") != selected_degree:
                continue
            due = parse_deadline(record.get("Application Deadline"))
            status = record.get("Application Status", "")
            days = (due - today).days if due else None
            if deadline_mode == "No deadline" and due:
                continue
            if deadline_mode == "Overdue" and (days is None or days >= 0 or status in TERMINAL):
                continue
            if deadline_mode.startswith("Next "):
                limit = int(deadline_mode.split()[1])
                if days is None or not 0 <= days <= limit or status in TERMINAL:
                    continue
            results.append((index, record))
        sort_mode = self.sort_combo.currentText()
        if sort_mode == "A–Z":
            results.sort(key=lambda pair: (pair[1].get("University", "").casefold(), pair[1].get("Program Name", "").casefold()))
        elif sort_mode == "Due first":
            results.sort(key=lambda pair: parse_deadline(pair[1].get("Application Deadline")) or date.max)
        elif sort_mode == "Priority first":
            order = {"High": 0, "Medium": 1, "Low": 2, "Backup": 3}
            results.sort(key=lambda pair: (order.get(pair[1].get("Priority"), 4), pair[1].get("University", "").casefold()))
        else:
            results.sort(key=lambda pair: pair[1].get("Last Checked", ""), reverse=True)
        results.sort(key=lambda pair: pair[1].get("Pinned") != "Yes")
        self.filtered = results
        table_rows = []
        for index, record in results:
            table_rows.append(([record.get("University", ""), record.get("Program Name", ""), record.get("Country", ""),
                                record.get("Degree Level", ""), record.get("Application Status", "Not Started"),
                                record.get("Priority", ""), record.get("Application Deadline", "")], index))
        self._fill_table(self.application_table, table_rows)
        self._selection_changed()
        self.statusBar().showMessage(f"Showing {len(results)} of {len(self.store.records)} programs")

    def _refresh_country_choices(self):
        """Update country options after data changes, never while a filter popup is active."""
        for combo, field, label, default in (
                (self.filter_country, "Country", "All countries", []),
                (self.filter_status, "Application Status", "All statuses", STAGES)):
            choices = {r.get(field) or "Unspecified" for r in self.store.records}
            values = [label, *default, *sorted(choices.difference(default), key=str.casefold)]
            if [combo.itemText(i) for i in range(combo.count())] == values:
                continue
            current = combo.currentText()
            combo.blockSignals(True)
            combo.clear()
            combo.addItems(values)
            combo.setCurrentText(current if current in values else label)
            combo.blockSignals(False)
            combo.setToolTip(combo.currentText())

    def _selection_changed(self):
        pairs = self._selected_pairs()
        for flag, control in self.flag_buttons.items():
            active = bool(pairs) and all(r.get(flag) == "Yes" for _, r in pairs)
            label = ("Remove from favorites" if active else "Add to favorites") if flag == "Favorite" else (
                "Unpin" if active else "Pin to top")
            control.setToolTip(label)
            control.setAccessibleName(label)
            control.setEnabled(bool(pairs))
            control.setIcon(icon("star" if flag == "Favorite" else "pin",
                                 "#E2A123" if flag == "Favorite" else "#478CF1", active))
        self.view_button.setEnabled(len(pairs) == 1)
        self.read_more.setVisible(len(pairs) == 1)
        if len(pairs) != 1:
            self.detail_title.setText(f"{len(pairs)} programs selected" if pairs else "Nothing selected")
            self.detail_subtitle.setText("Select one row to preview its key information." if len(pairs) != 1 else "Bulk actions are available below the list.")
            self.detail_body.setText("")
            return
        record = pairs[0][1]
        self.detail_title.setText(record.get("University") or "University")
        self.detail_subtitle.setText(record.get("Program Name") or "Program")
        fields = ["Application Deadline", "Required Documents", "Bachelor's Prerequisites", "Notes",
                  "Country", "City", "Degree Level", "Application Status", "Priority",
                  "Minimum GPA", "IELTS Requirement", "Tuition Fee", "Scholarship Name", "Research Fit"]
        sections = []
        self.preview_field = None
        for name in fields:
            value = record.get(name, "")
            if len(value) > 160:
                value = value[:160].rstrip() + "…"
                self.preview_field = self.preview_field or name
            if name in CHECKLISTS:
                try:
                    items = checklist_items(record.get(CHECKLISTS[name]))
                    if items:
                        value = (progress(items) + "\n" + value).strip()
                        self.preview_field = self.preview_field or name
                except ValueError:
                    value = "Check imported checklist data\n" + value
            if value:
                sections.append(field_html(name, value, dark=self.dark))
        self.detail_body.setHtml("".join(sections))

    def refresh_dashboard(self):
        records = self.store.records
        today = date.today()
        self.stat_values["total"].setText(str(len(records)))
        self.stat_values["active"].setText(str(sum(1 for r in records if r.get("Application Status") in
                                                     ("Researching", "Preparing Documents", "Ready to Apply", "Interview", "Waitlisted"))))
        self.stat_values["accepted"].setText(str(sum(1 for r in records if r.get("Application Status") == "Accepted")))
        self.stat_values["upcoming"].setText(str(sum(1 for e in self.events if not e.done and e.due
                                                       and 0 <= (e.due - today).days <= 14)))
        count = sum(e.kind == "Task" and not e.done for e in self.events)
        self.task_link.setText(f"Open tasks  ·  {count}")
        self.stage_chart.populate([r.get("Application Status", "") for r in records])
        self.country_chart.populate([r.get("Country", "") for r in records])
        dashboard_rows = []
        dashboard_events = []
        for event in self.events:
            if event.done or not event.due:
                continue
            days = (event.due - today).days
            if days > 60 or len(dashboard_rows) >= 12:
                break
            record = records[event.index]
            dashboard_events.append(event)
            dashboard_rows.append(([event.due.strftime("%b %d, %Y"), record.get("University", ""),
                                    record.get("Program Name", ""), record.get("Application Status") or "Not Started",
                                    "Overdue" if days < 0 else f"{days}d", event.title], event.index))
        self._fill_table(self.dashboard_table, dashboard_rows)
        self.attach_events(self.dashboard_table, dashboard_events)
        self.sidebar_count.setText(f"{len(records)} PROGRAM{'S' if len(records) != 1 else ''} TRACKED")

    def refresh_deadlines(self):
        today = date.today()
        rows = []
        dated_events = []
        for event in self.events:
            if event.done or not event.due:
                continue
            record = self.store.records[event.index]
            days = (event.due - today).days
            dated_events.append(event)
            rows.append(([event.due.isoformat(), "Overdue" if days < 0 else f"{days} days",
                          record.get("University", ""), record.get("Program Name", ""), record.get("Country", ""),
                          record.get("Application Status") or "Not Started", event.notes, event.title], event.index))
        self._fill_table(self.deadline_table, rows)
        self.attach_events(self.deadline_table, dated_events)

    @staticmethod
    def attach_events(table, events):
        for row, event in enumerate(events):
            table.item(row, 0).setData(Qt.ItemDataRole.UserRole + 1, event)

    def refresh_compare_choices(self):
        selected = {item.data(Qt.ItemDataRole.UserRole) for item in self.compare_list.selectedItems()}
        self.compare_list.blockSignals(True)
        self.compare_list.clear()
        for record in self.store.records:
            label = f"{record.get('University', '')}  ·  {record.get('Program Name', '')} ({record.get('Country', '')})"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, record.uid)
            item.setToolTip(label)
            self.compare_list.addItem(item)
            item.setSelected(record.uid in selected)
        self.compare_list.blockSignals(False)
        self._compare_selection_changed()

    def _compare_selection_changed(self):
        count = len(self.compare_list.selectedItems())
        self.compare_selection_hint.setText(f"{count} of 4 selected" if count <= 4 else "Select at most four programs")
        self.weighted_button.setEnabled(2 <= count <= 4)
        if count <= 4:
            self.update_comparison()
        else:
            self.comparison_table.clearContents()
            self.comparison_table.setColumnCount(1)
            self.comparison_table.setHorizontalHeaderLabels(["Select up to four"])

    def comparison_records(self):
        selected = {item.data(Qt.ItemDataRole.UserRole) for item in self.compare_list.selectedItems()}
        return [record for record in self.store.records if record.uid in selected]

    def weighted_comparison(self):
        records = self.comparison_records()
        if 2 <= len(records) <= 4:
            dialog = WeightedComparison(self, records)
            dialog.exec()
            dialog.deleteLater()

    def update_comparison(self):
        selected = self.comparison_records()
        if len(selected) > 4:
            QMessageBox.information(self, "Choose up to four", "Deselect programs until four or fewer remain, then compare again.")
            return
        self.comparison_table.clearContents()
        self.comparison_table.setColumnCount(max(1, len(selected)) + 1)
        self.comparison_table.horizontalHeader().setMinimumHeight(62)
        if selected:
            labels = []
            for record in selected:
                university = record.get("University", "University").strip() or "University"
                program = record.get("Program Name", "Program").strip() or "Program"
                country = record.get("Country", "").strip()
                labels.append(f"{university}\n{program}" + (f"\n{country}" if country else ""))
            self.comparison_table.setHorizontalHeaderLabels(["DETAIL"] + labels)
        else:
            self.comparison_table.setHorizontalHeaderLabels(["DETAIL", "SELECT PROGRAMS"])
        self.comparison_table.setRowCount(len(COMPARE_FIELDS))
        profile = load_profile(self.preferences)
        details = [{**r, **budget_comparison(r), "Eligibility checks": verdict(checks(r, profile))}
                   for r in selected]
        for row, field in enumerate(COMPARE_FIELDS):
            self.comparison_table.setItem(row, 0, QTableWidgetItem(field))
            for col, record in enumerate(details, 1):
                value = record.get(field, "") or "—"
                cell = QTableWidgetItem(value)
                cell.setToolTip(value)
                self.comparison_table.setItem(row, col, cell)
        if not selected:
            prompt = QTableWidgetItem("Choose programs from the shortlist.")
            prompt.setToolTip(prompt.text())
            self.comparison_table.setItem(0, 1, prompt)
        for column in range(1, self.comparison_table.columnCount()):
            header_item = self.comparison_table.horizontalHeaderItem(column)
            if selected:
                record = selected[column - 1]
                header_item.setToolTip(" · ".join(filter(None, (
                    record.get("University", "").strip(), record.get("Program Name", "").strip(),
                    record.get("Country", "").strip(),
                ))))
        self._format_comparison_table()

    def _format_comparison_table(self):
        table = self.comparison_table
        table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        table.setAlternatingRowColors(False)
        for column in range(table.columnCount()):
            table.setColumnWidth(column, 175 if column == 0 else 230)
            header = table.horizontalHeaderItem(column)
            if header:
                alignment = Qt.AlignmentFlag.AlignLeft if column == 0 else Qt.AlignmentFlag.AlignHCenter
                header.setTextAlignment(alignment | Qt.AlignmentFlag.AlignVCenter)
        foreground = QColor("#E3EDFF" if self.dark else "#173F5F")
        for row in range(table.rowCount()):
            backgrounds = ("#132338", "#1B314A") if self.dark else ("#FFFFFF", "#EEF4FB")
            background = QColor(backgrounds[row % 2])
            for column in range(table.columnCount()):
                cell = table.item(row, column)
                if not cell:
                    continue
                cell.setForeground(foreground)
                cell.setBackground(background)
                alignment = Qt.AlignmentFlag.AlignLeft if column == 0 else Qt.AlignmentFlag.AlignHCenter
                cell.setTextAlignment(alignment | Qt.AlignmentFlag.AlignVCenter)
        table.resizeRowsToContents()

    def refresh_all(self):
        self.documents.refresh()
        self.budgets.refresh()
        self.eligibility.refresh()
        self.events, errors = schedule(self.store.records, parse_deadline, TERMINAL)
        self.planner.update_events(self.events, errors)
        if self.current_page == "Board":
            self.board.refresh()
        elif self.current_page == "Insights":
            self.insights.refresh()
        self.refresh_dashboard()
        self._refresh_country_choices()
        self.refresh_applications()
        self.refresh_deadlines()
        self.refresh_bin()
        self.refresh_backups()
        if hasattr(self, "compare_list"):
            self.refresh_compare_choices()

    def _open_table_record(self, row: int, _column: int):
        table = self.sender()
        cell = table.item(row, 0)
        if not cell:
            return
        index = cell.data(Qt.ItemDataRole.UserRole)
        if isinstance(index, int) and index < len(self.store.records):
            event = cell.data(Qt.ItemDataRole.UserRole + 1)
            if event.key:
                self.planner.open_editor(event)
            else:
                self._edit_index(index)

    def _application_context_menu(self, position):
        menu = QMenu(self)
        view_action = menu.addAction("View details")
        view_action.setEnabled(len(self._selected_pairs()) == 1)
        plan_action = menu.addAction("Add task or date")
        plan_action.setEnabled(len(self._selected_pairs()) == 1)
        budget_action = menu.addAction("Plan budget…")
        budget_action.setEnabled(len(self._selected_pairs()) == 1)
        docs_action = menu.addAction("Manage documents")
        docs_action.setEnabled(len(self._selected_pairs()) == 1)
        edit_action = menu.addAction("Edit selected")
        duplicate_action = menu.addAction("Duplicate selected")
        flag_actions = {menu.addAction(control.icon(), control.toolTip()): flag
                        for flag, control in self.flag_buttons.items()}
        menu.addSeparator()
        status_menu = menu.addMenu("Set application status")
        status_actions = {status_menu.addAction(stage): stage for stage in STAGES}
        menu.addSeparator()
        delete_action = menu.addAction("Delete selected")
        chosen = menu.exec(self.application_table.viewport().mapToGlobal(position))
        if chosen == view_action:
            self.view_details()
        elif chosen == plan_action:
            self.planner.open_editor(program_index=self._selected_pairs()[0][0])
        elif chosen == budget_action:
            self.budgets.edit_record(self._selected_pairs()[0][1])
        elif chosen == docs_action:
            self.documents.open_program(self._selected_pairs()[0][1].uid)
        elif chosen == edit_action:
            self.edit_record()
        elif chosen == duplicate_action:
            self.duplicate_record()
        elif chosen in flag_actions:
            self.toggle_flag(flag_actions[chosen])
        elif chosen == delete_action:
            self.delete_records()
        elif chosen in status_actions:
            self.set_selected_status(status_actions[chosen])

    def add_record(self):
        dialog = RecordDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            item = dialog.values()
            duplicate = self._find_duplicate(item)
            if duplicate is not None and QMessageBox.question(
                    self, "Possible duplicate", "This university and program already exist. Update that record?") == QMessageBox.StandardButton.Yes:
                self._replace_record(duplicate, item)
            elif duplicate is None:
                self._append_record(item)

    def _find_duplicate(self, candidate: dict, excluding: int | None = None) -> int | None:
        key = (candidate.get("University", "").strip().casefold(), candidate.get("Program Name", "").strip().casefold())
        return next((index for index, record in enumerate(self.store.records)
                     if index != excluding and (record.get("University", "").strip().casefold(),
                     record.get("Program Name", "").strip().casefold()) == key), None)

    def _append_record(self, item: dict):
        item["Last Checked"] = item.get("Last Checked") or date.today().isoformat()
        self.store.records.append(item)
        self._save_refresh(f"Added {item.get('University')} · {item.get('Program Name')}")

    def _replace_record(self, index: int, item: dict):
        item["Last Checked"] = item.get("Last Checked") or date.today().isoformat()
        for key in (*FLAGS, *PLANNER_FIELDS, BUDGET):
            item[key] = self.store.records[index].get(key, "")
        self.store.records[index] = Program(item, self.store.records[index].uid)
        self._save_refresh("Program updated")

    def _edit_index(self, index: int):
        if not 0 <= index < len(self.store.records):
            return
        dialog = RecordDialog(self, self.store.records[index])
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        item = dialog.values()
        duplicate = self._find_duplicate(item, excluding=index)
        if duplicate is not None:
            if QMessageBox.question(self, "Possible duplicate", "Another matching university/program exists. Update that record instead?") != QMessageBox.StandardButton.Yes:
                return
            index = duplicate
            for key in (*FLAGS, *PLANNER_FIELDS, BUDGET):
                item[key] = self.store.records[index].get(key, "")
        item["Last Checked"] = date.today().isoformat()
        self.store.records[index] = Program(item, self.store.records[index].uid)
        self._save_refresh("Program updated")

    def edit_record(self):
        selected = self._selected_pairs()
        if len(selected) != 1:
            QMessageBox.information(self, "Select one program", "Choose a single row to edit.")
            return
        self._edit_index(selected[0][0])

    def duplicate_record(self):
        selected = self._selected_pairs()
        if len(selected) != 1:
            QMessageBox.information(self, "Select one program", "Choose a single row to duplicate.")
            return
        copy = dict(selected[0][1])
        copy["Last Checked"] = ""
        copy.update(dict.fromkeys((*FLAGS, *PLANNER_FIELDS, BUDGET), ""))
        dialog = RecordDialog(self, copy)
        dialog.setWindowTitle("Duplicate program")
        if dialog.exec() == QDialog.DialogCode.Accepted:
            item = dialog.values()
            duplicate = self._find_duplicate(item)
            if duplicate is None:
                self._append_record(item)
            elif QMessageBox.question(self, "Possible duplicate", "This university and program already exist. Update that record?") == QMessageBox.StandardButton.Yes:
                self._replace_record(duplicate, item)

    def delete_records(self):
        selected = self._selected_pairs()
        if not selected:
            QMessageBox.information(self, "Select programs", "Select one or more applications to delete.")
            return
        count = len(selected)
        prompt = f"Move {count} selected program{'s' if count != 1 else ''} to the recycle bin?"
        if QMessageBox.question(self, "Delete applications", prompt) != QMessageBox.StandardButton.Yes:
            return
        indexes = {index for index, _ in selected}
        self.store.discard(indexes)
        self._save_refresh(f"Moved {count} program(s) to the recycle bin")

    def set_selected_status(self, status: str):
        selected = self._selected_pairs()
        if not selected:
            return
        for _index, record in selected:
            record["Application Status"] = status
            record["Last Checked"] = date.today().isoformat()
        self._save_refresh(f"Updated {len(selected)} program(s) to {status}")

    def _save_refresh(self, message: str):
        try:
            self.store.save()
        except Exception as exc:
            self.store.rollback()
            self.refresh_all()
            QMessageBox.critical(self, "Could not save", str(exc))
            return False
        self.refresh_all()
        self.check_reminders()
        self.statusBar().showMessage(f"{message} · saved", 6000)
        return True

    def open_website(self):
        selected = self._selected_pairs()
        if len(selected) != 1:
            QMessageBox.information(self, "Select one program", "Choose one application to open its website or portal.")
            return
        record = selected[0][1]
        url = record.get("University Website") or record.get("Application Portal")
        if not url:
            QMessageBox.information(self, "No website", "Add a university website or application portal to this record first.")
            return
        if not url.startswith(("https://", "http://")):
            url = "https://" + url
        webbrowser.open(url)

    def import_csv(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import programs", "", "Programs (*.xlsx *.csv);;Excel workbook (*.xlsx);;CSV files (*.csv)")
        if not path:
            return
        try:
            if Path(path).suffix.lower() == ".xlsx":
                rows, _ = self.store.read_excel(Path(path), partial=True)
            else:
                raw = Path(path).read_bytes()
                try:
                    content = raw.decode("utf-8-sig")
                except UnicodeDecodeError:
                    content = raw.decode("cp1252")
                reader = csv.DictReader(io.StringIO(content, newline=""))
                if not reader.fieldnames or not {"Country", "University", "Program Name"}.issubset(reader.fieldnames):
                    raise ValueError("CSV must contain Country, University, and Program Name columns.")
                rows = ({h: text_value(row[h]) for h in HEADERS if h in row} for row in reader)
            imported = []
            for item in rows:
                if all(record_key(item)):
                    validate_cells(item)
                    imported.append(item)
            if not imported:
                QMessageBox.information(self, "Nothing to import", "No complete program rows were found.")
                return
            update = QMessageBox.question(self, "Matching records", "Update existing records with the same university, program and country?\nChoose No to skip duplicates.") == QMessageBox.StandardButton.Yes
            by_key = {record_key(r): i for i, r in enumerate(self.store.records)}
            added = updated = skipped = 0
            for item in imported:
                key = record_key(item)
                if key in by_key:
                    if update:
                        self.store.records[by_key[key]].update(item)
                        updated += 1
                    else:
                        skipped += 1
                else:
                    by_key[key] = len(self.store.records)
                    self.store.records.append({header: item.get(header, "") for header in HEADERS})
                    added += 1
            if added or updated:
                if not self._save_refresh(f"Imported {added} new, updated {updated}, skipped {skipped}"):
                    return
            QMessageBox.information(self, "Import complete", f"Added: {added}\nUpdated: {updated}\nSkipped: {skipped}")
        except Exception as exc:
            QMessageBox.critical(self, "Import failed", str(exc))

    def export_csv(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export filtered programs", "university_tracker_export.csv", "CSV files (*.csv)")
        if not path:
            return
        try:
            self.store.check_destination(Path(path))
            with open(path, "w", newline="", encoding="utf-8-sig") as stream:
                writer = csv.DictWriter(stream, fieldnames=HEADERS, extrasaction="ignore")
                writer.writeheader()
                writer.writerows({header: item.get(header, "") for header in HEADERS} for _, item in self.filtered)
            self.statusBar().showMessage(f"Exported {len(self.filtered)} filtered programs", 6000)
        except Exception as exc:
            QMessageBox.critical(self, "Export failed", str(exc))

    def export_excel(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export programs", "tracker_export.xlsx", "Excel workbook (*.xlsx)")
        if path:
            try:
                self.store.export_excel(Path(path))
                self.statusBar().showMessage("Workbook exported", 5000)
            except Exception as exc:
                QMessageBox.critical(self, "Export failed", str(exc))

    def backup_database(self):
        if not self.store.path.exists():
            QMessageBox.information(self, "No data yet", "Save a program or document first.")
            return
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path, _ = QFileDialog.getSaveFileName(self, "Back up database", f"universities_backup_{stamp}.sqlite3",
                                              "Tracker backup (*.sqlite3)")
        if path:
            try:
                self.store.backup(Path(path))
                self.statusBar().showMessage("Full backup created", 6000)
            except Exception as exc:
                QMessageBox.critical(self, "Backup failed", str(exc))

    def open_data_folder(self):
        try:
            os.startfile(str(self.store.folder))
        except (AttributeError, OSError) as exc:
            QMessageBox.warning(self, "Could not open folder", str(exc))

    def reload_database(self):
        if QMessageBox.question(self, "Reload database", "Read the latest saved data from disk?") != QMessageBox.StandardButton.Yes:
            return
        try:
            self.store.load()
            self.refresh_all()
            self.statusBar().showMessage("Database reloaded", 5000)
        except Exception as exc:
            QMessageBox.critical(self, "Reload failed", str(exc))


STYLESHEET = """
QMainWindow, QWidget { background: #F3F7FC; color: #1E3550; font-family: 'Segoe UI'; font-size: 10pt; }
#sidebar { background: #102A43; color: #D7E7F7; }
#sidebar QLabel { color: #D1DEEA; background: transparent; font-size: 9pt; }
QLabel#brand { color: #FFFFFF; background: #1B4E82; border: 1px solid #2B659A; border-radius: 9px; font-size: 14pt; font-weight: 750; padding: 10px 9px; }
QLabel#sideTagline { color: #D4E3F1; background: transparent; font-size: 8pt; letter-spacing: 1px; padding: 5px 4px; }
QLabel#sidebarCount { color: #A8D7FF; background: #173F6B; border-radius: 7px; font-size: 8pt; font-weight: 700; padding: 10px; }
QLabel#sidebarFootnote { color: #BFD0E0; background: transparent; font-size: 8pt; padding: 4px 2px; }
QPushButton#navButton { text-align: left; color: #C4D5E5; background: transparent; border: 0; border-radius: 8px; padding: 12px 13px; font-size: 10pt; }
QPushButton#navButton:hover { background: #173F6B; color: white; }
QPushButton#navButton:checked { background: #2563EB; color: white; font-weight: 650; }
#pageTitle { color: #102A43; font-size: 21pt; font-weight: 700; }
#pageSubtitle, #hint { color: #71839A; font-size: 9pt; }
#panel, #statCard, #toolCard { background: white; border: 1px solid #E2EAF3; border-radius: 11px; }
#sectionTitle { color: #173F6B; font-size: 12pt; font-weight: 700; }
#statLabel { color: #71839A; font-size: 8pt; font-weight: 700; letter-spacing: .7px; }
QLabel[objectName^="statValue"] { font-size: 23pt; font-weight: 750; }
#statValue_blue { color: #2563EB; } #statValue_purple { color: #7256C4; }
#statValue_green { color: #16805D; } #statValue_orange { color: #C77B19; }
#primaryButton, #secondaryButton, #dangerButton, #stageButton { border-radius: 7px; padding: 9px 14px; font-weight: 600; }
#primaryButton { background: #2563EB; color: white; border: 1px solid #2563EB; }
#primaryButton:hover { background: #1D4ED8; }
#secondaryButton { color: #24547D; background: #F5F9FE; border: 1px solid #D6E3F1; }
#secondaryButton:hover { background: #EAF2FC; }
#dangerButton { color: #B43B49; background: #FFF7F7; border: 1px solid #F0D3D6; }
#dangerButton:hover { background: #FDECEE; }
#stageButton { text-align: left; color: #244A70; background: #F5F9FE; border: 1px solid #E2EAF3; padding: 8px 12px; }
#stageButton:hover { background: #EAF2FC; border-color: #B8D0EC; }
QLineEdit, QTextEdit { background: #FBFDFF; border: 1px solid #D8E3EF; border-radius: 7px; padding: 8px 10px; selection-background-color: #2563EB; }
QLineEdit:focus, QTextEdit:focus { border: 1px solid #4387ED; background: white; }
QDateEdit#deadlinePicker { color: #24425F; background: #FFFFFF; border: 1px solid #D3E1F0; border-radius: 8px; padding: 6px 32px 6px 11px; }
QDateEdit#deadlinePicker:hover { border-color: #AFC8E3; }
QDateEdit#deadlinePicker:focus { border: 1px solid #4387ED; }
QDateEdit::drop-down { subcontrol-origin: padding; subcontrol-position: top right; width: 29px; border-left: 1px solid #E5ECF4; border-top-right-radius: 7px; border-bottom-right-radius: 7px; }
QDateEdit::drop-down:hover { background: #F0F6FE; }
QDateEdit::down-arrow { width: 9px; height: 9px; }
QPushButton#clearDeadlineButton { color: #58718A; background: #F5F9FE; border: 1px solid #D6E3F1; border-radius: 7px; padding: 7px 10px; }
QPushButton#clearDeadlineButton:hover { color: #173F6B; background: #EAF2FC; }
QCalendarWidget#deadlineCalendar { color: #24425F; background: white; border: 1px solid #C9D9EA; border-radius: 10px; }
QCalendarWidget QWidget#qt_calendar_navigationbar { background: #EAF2FC; border-top-left-radius: 9px; border-top-right-radius: 9px; }
QCalendarWidget QToolButton { color: #173F6B; background: transparent; border: 0; border-radius: 5px; padding: 6px; font-weight: 650; }
QCalendarWidget QToolButton:hover { background: #DCEBFF; }
QCalendarWidget QSpinBox { color: #173F6B; background: white; border: 1px solid #D3E1F0; border-radius: 5px; padding: 3px 5px; }
QCalendarWidget QHeaderView::section { color: #71839A; background: #F7FAFE; border: 0; padding: 6px 2px; font-size: 8pt; font-weight: 700; }
QCalendarWidget QTableView { color: #334E68; background: white; alternate-background-color: #F8FAFD; selection-background-color: #2563EB; selection-color: white; border: 0; outline: 0; gridline-color: transparent; }
QCalendarWidget QTableView::item:hover { color: #173F6B; background: #EAF2FC; }
QCalendarWidget QTableView::item:selected { color: white; background: #2563EB; border-radius: 5px; }
QComboBox { color: #24425F; background: #FFFFFF; border: 1px solid #D3E1F0; border-radius: 8px; padding: 6px 32px 6px 11px; selection-background-color: #2563EB; }
QComboBox:hover { border-color: #AFC8E3; background: #FCFDFF; }
QComboBox:focus, QComboBox:on { border: 1px solid #4387ED; background: #FFFFFF; }
QComboBox::drop-down { subcontrol-origin: padding; subcontrol-position: top right; width: 31px; border: 0; }
QComboBox::down-arrow { image: none; width: 0; height: 0; }
QToolButton#comboArrow { color: #60778F; background: #F6F9FD; border: 0; border-left: 1px solid #E5ECF4; border-top-right-radius: 7px; border-bottom-right-radius: 7px; padding: 0; }
QToolButton#comboArrow:hover { background: #EAF2FC; }
QToolButton#comboArrow:pressed { background: #DCEBFF; }
QToolButton#comboArrow:disabled { background: #F7F9FC; }
QComboBox QAbstractItemView { color: #24425F; background: #FFFFFF; border: 1px solid #C9D9EA; border-radius: 11px; padding: 6px; outline: 0; selection-background-color: #DCEBFF; selection-color: #123A63; }
QComboBox QAbstractItemView::item { min-height: 30px; padding: 8px 12px; margin: 1px 2px; border-radius: 6px; }
QComboBox QAbstractItemView::item:hover { color: #173F6B; background: #F0F6FE; }
QComboBox QAbstractItemView::item:selected { color: #123A63; background: #DCEBFF; border-left: 3px solid #2563EB; }
QTableWidget { background: white; alternate-background-color: #F7FAFE; border: 0; border-radius: 6px; selection-background-color: #DCEBFF; selection-color: #123A63; }
QListWidget#compareList { color: #24425F; background: #FFFFFF; alternate-background-color: #F3F7FC; selection-background-color: #DCEBFF; selection-color: #123A63; border: 0; border-radius: 6px; outline: 0; }
QListWidget#compareList::item { padding: 10px 12px; border-bottom: 1px solid #EEF2F7; border-radius: 5px; }
QListWidget#compareList::item:hover { color: #173F5F; background: #F0F6FE; }
QListWidget#compareList::item:selected { color: #123A63; background: #DCEBFF; border-left: 3px solid #2563EB; }
QListWidget#compareList::item:selected:hover { color: #123A63; background: #E7F0FC; }
QHeaderView::section { background: #F1F6FC; color: #58718A; border: 0; border-bottom: 1px solid #DEE8F2; padding: 10px; font-size: 8pt; font-weight: 700; }
QTableWidget::item { padding: 7px; border-bottom: 1px solid #EEF2F7; }
QTabWidget::pane { border: 1px solid #E2EAF3; border-radius: 8px; background: white; }
QTabBar::tab { color: #59718A; background: #EEF4FB; border: 0; padding: 9px 15px; margin-right: 3px; }
QTabBar::tab:selected { color: white; background: #2563EB; border-radius: 5px; }
QLabel#dialogIntro { color: #71839A; padding: 4px; }
QLabel#detailTitle, QLabel#toolTitle { color: #173F6B; font-size: 13pt; font-weight: 700; }
QTextBrowser#detailBody { color: #344F69; padding: 0; border: none; background: white; }
QFrame#panel QLabel#detailTitle { background: transparent; }
QPushButton#secondaryButton:disabled { color: #647B94; background: #F1F5FA; }
QLabel#pathNote { color: #71839A; background: #EAF2FC; border-radius: 7px; padding: 12px; }
QStatusBar { background: #F3F7FC; color: #71839A; border-top: 1px solid #E2EAF3; }
QScrollArea { border: 0; }
QScrollBar:vertical { background: #F0F4F9; width: 11px; margin: 4px 3px 4px 3px; border-radius: 5px; }
QScrollBar::handle:vertical { background: #B9CBE0; min-height: 34px; border-radius: 4px; margin: 1px; }
QScrollBar::handle:vertical:hover { background: #82A8D3; }
QScrollBar::handle:vertical:pressed { background: #2563EB; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; border: 0; background: transparent; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: #F0F4F9; height: 11px; margin: 3px 4px 3px 4px; border-radius: 5px; }
QScrollBar::handle:horizontal { background: #B9CBE0; min-width: 34px; border-radius: 4px; margin: 1px; }
QScrollBar::handle:horizontal:hover { background: #82A8D3; }
QScrollBar::handle:horizontal:pressed { background: #2563EB; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; border: 0; background: transparent; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }
QMenu { color: #24425F; background: #FFFFFF; border: 1px solid #CAD9E9; border-radius: 10px; padding: 6px; }
QMenu::item { padding: 9px 28px 9px 12px; margin: 2px; border-radius: 6px; }
QMenu::item:selected { background: #EAF2FC; color: #173F6B; }
QMenu::separator { height: 1px; background: #E8EEF5; margin: 5px 8px; }
QMenu::item:disabled { color: #AAB7C5; }
""" + DETAIL_STYLE


def main():
    if sys.platform == "win32" and getattr(sys, "frozen", False):
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ThePral.UniversityTracker")
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setStyle("Fusion")
    try:
        window = TrackerWindow()
    except Exception as exc:
        QMessageBox.critical(None, f"{APP_NAME} could not start", str(exc))
        return 1
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
