"""Reusable workspace controls for University Tracker."""
import math
from collections import Counter
from functools import lru_cache

from PySide6.QtCore import Qt, QRectF, Signal, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMenu, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

# All paths share a 24-unit view box. Rasterize at multiple scales for Qt's high-DPI icons.
PATHS = {
    "Insights": "M3 3v18h18 M7 16v-4 M12 16V8 M17 16V4",
    "Eligibility": "M4 4h16v16H4z M8 12l3 3 6-7",
    "Budget": "M4 6l13-3v3 M3 6h18v14H3z M21 11h-7v5h7 M17 13.5h1",
    "Documents": "M3 6h7l2 3h9v11H3z M7 13h10 M7 16h6",
    "Board": "M3 4h5v15H3z M10 4h5v10h-5z M17 4h5v13h-5z",
    "Calendar": "M3 5h18v16H3z M7 3v4 M17 3v4 M3 10h18 M8 15l3 3 5-5",
    "pending": "M3 4h18v16H3z",
    "task": "M3 4h18v16H3z M7 12l3 3 7-7",
    "cap": "M2 9l10-5 10 5-10 5z M6 11v6q6 5 12 0v-6 M22 9v7",
    "Dashboard": "M3 3h7v10H3z M14 3h7v6h-7z M3 17h7v4H3z M14 13h7v8h-7z",
    "Applications": "M6 3h10l4 4v14H6z M15 3v5h5 M10 12h6 M10 16h6",
    "Deadlines": "M3 6h18v15H3z M7 3v5 M17 3v5 M3 11h18 M8 15h2 M14 15h2",
    "Compare": "M3 5h7v14H3z M14 5h7v14h-7z M3 10h7 M14 10h7",
    "Data tools": "M3 6a9 3 0 1 0 18 0a9 3 0 1 0-18 0 M3 6v12a9 3 0 0 0 18 0V6 M3 12a9 3 0 0 0 18 0",
    "Recycle bin": "M3 6h18 M5 6l1 15h12l1-15 M9 6V3h6v3 M10 10v7 M14 10v7",
    "Settings": "M3 6h4m4 0h10 M3 12h10m4 0h4 M3 18h4m4 0h10 M7 6a2 2 0 1 0 4 0a2 2 0 1 0-4 0 M13 12a2 2 0 1 0 4 0a2 2 0 1 0-4 0 M7 18a2 2 0 1 0 4 0a2 2 0 1 0-4 0",
    "search": "M17 10a7 7 0 1 1-14 0a7 7 0 1 1 14 0 M15 15l6 6",
    "columns": "M3 4h18v16H3z M9 4v16 M15 4v16",
    "plus": "M12 5v14 M5 12h14",
    "pin": "M14 3l7 7-3 1-4 4v4l-9-9h4l4-4z M10 14l-7 7",
    "star": "M12 2l3 6.5 7 1-5 5 1 7-6-3.5-6 3.5 1-7-5-5 7-1z",
    "sidebar": "M3 4h18v16H3z M9 4v16 M13 9l3 3-3 3",
    "edit": "M4 16L17 3l4 4L8 20l-5 1z M14 6l4 4",
    "copy": "M8 8h12v13H8z M4 16V3h12",
    "restore": "M3 5v6h6 M3 11a9 9 0 1 1 3 8 M12 7v5l3 2",
    "open": "M14 3h7v7 M21 3L10 14 M10 5H4v15h15v-6",
    "expand": "M14 4h6v6 M20 4l-6 6 M10 20H4v-6 M4 20l6-6",
    "eye": "M2 12Q12-3 22 12Q12 27 2 12z M15 12a3 3 0 1 0-6 0a3 3 0 1 0 6 0",
}


@lru_cache(maxsize=128)
def icon(name, color="#548AD1", solid=False):
    fill = color if solid else "none"
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
           f'<path d="{PATHS[name]}" fill="{fill}" stroke="{color}" stroke-width="1.8" '
           'stroke-linecap="round" stroke-linejoin="round"/></svg>')
    renderer = QSvgRenderer(svg.encode())
    result = QIcon()
    for size in (16, 20, 24, 32, 40, 48, 64):
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        result.addPixmap(pixmap)
    return result


class Distribution(QWidget):
    """Selectable chart with a keyboard-accessible legend and matching segment highlights."""
    chosen = Signal(str)

    def __init__(self, ring=False):
        super().__init__()
        self.ring = ring
        self.colors = ("#3678ED", "#15A490", "#9162E4", "#E69536", "#DA638C",
                       "#2688B8", "#608698", "#7DAD4A", "#CB7147", "#6066CC")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.canvas = Donut(self) if ring else None
        if ring:
            layout.addWidget(self.canvas)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        layout.addWidget(self.scroll, 1)
        self.setMinimumHeight(154)
        self.setMaximumHeight(208)

    def populate(self, values):
        counts = Counter(values)
        total = sum(counts.values())
        if self.canvas:
            self.canvas.set_counts(counts, total)
        rows = QWidget()
        layout = QVBoxLayout(rows)
        layout.setSpacing(3)
        layout.setContentsMargins(0, 0, 6, 0)
        if not total:
            label = QLabel("Add a program to see your breakdown.")
            label.setWordWrap(True)
            label.setObjectName("hint")
            layout.addWidget(label)
        for i, (value, count) in enumerate(counts.most_common()):
            color = self.colors[i % len(self.colors)]
            name = value or "Unspecified"
            row = Bar(name, count, count / total, color, self.ring)
            row.setToolTip(f"{name} · {count} of {total} ({count/total:.0%})")
            row.setAccessibleName(row.toolTip())
            row.clicked.connect(lambda _, key=value: self.chosen.emit(key))
            layout.addWidget(row)
        layout.addStretch()
        self.scroll.setWidget(rows)


class Bar(QPushButton):
    def __init__(self, name, count, fraction, color, ring):
        super().__init__()
        self.name, self.count = name, str(count)
        self.fraction, self.color, self.ring = fraction, QColor(color), ring
        self.setObjectName("chartBar")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(31 if ring else 36)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        y = 0 if self.ring else -4
        left = 24 if self.ring else 6
        rect = self.rect().adjusted(left, y, -8, y)
        align = Qt.AlignmentFlag.AlignVCenter
        label = self.fontMetrics().elidedText(self.name, Qt.TextElideMode.ElideRight, rect.width() - 40)
        painter.setPen(self.palette().buttonText().color())
        painter.drawText(rect, align | Qt.AlignmentFlag.AlignLeft, label)
        painter.drawText(rect, align | Qt.AlignmentFlag.AlignRight, self.count)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self.color)
        if self.ring:
            painter.drawEllipse(6, 11, 9, 9)
        else:
            painter.drawRoundedRect(QRectF(6, 28, max(5, rect.width()*self.fraction) if self.fraction else 0, 5), 2, 2)
        painter.end()


class Donut(QWidget):
    def __init__(self, chart):
        super().__init__(chart)
        self.chart = chart
        self.setFixedSize(150, 150)
        self.setMouseTracking(True)
        self.set_counts(Counter(), 0)

    def set_counts(self, counts, total):
        self.total = total
        self.slices = []
        start = 0
        for i, (key, n) in enumerate(counts.most_common()):
            end = start + 360*n/total
            self.slices.append((start, end, key, n, self.chart.colors[i % len(self.chart.colors)]))
            start = end
        self.hover = None
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.total:
            painter.setPen(QPen(QColor("#A1B5CC"), 14))
            painter.drawEllipse(15, 15, 120, 120)
        for start, end, key, _, color in self.slices:
            gap = min(2, (end-start)/5) if len(self.slices) > 1 else 0
            painter.setPen(QPen(QColor(color), 22 if key == self.hover else 16,
                                Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            painter.drawArc(15, 15, 120, 120, round((90-start)*16), -round((end-start-gap)*16))
        painter.setPen(self.palette().windowText().color())
        font = self.font()
        font.setPointSize(21)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(0, 44, 150, 40, Qt.AlignmentFlag.AlignCenter, str(self.total))
        painter.setFont(self.font())
        painter.drawText(0, 82, 150, 20, Qt.AlignmentFlag.AlignCenter, "programs")
        painter.end()

    def hit(self, event):
        x, y = event.position().x()-75, event.position().y()-75
        if 48 <= math.hypot(x, y) <= 72:
            angle = math.degrees(math.atan2(x, -y)) % 360
            for start, end, key, count, _ in self.slices:
                if start <= angle < end:
                    return key, count
        return None, 0

    def mouseMoveEvent(self, event):
        self.hover, count = self.hit(event)
        self.setCursor(Qt.CursorShape.PointingHandCursor if count else Qt.CursorShape.ArrowCursor)
        self.setToolTip(f"{self.hover or 'Unspecified'} · {count}" if count else "")
        self.update()

    def leaveEvent(self, event):
        self.hover = None
        self.update()

    def mouseReleaseEvent(self, event):
        key, count = self.hit(event)
        if count and event.button() == Qt.MouseButton.LeftButton:
            self.chart.chosen.emit(key)


class ColumnLayout:
    """Keep the user's column order, widths and visibility through refreshes."""
    def __init__(self, table, preferences, name):
        self.table, self.settings = table, preferences
        self.key = f"columns/{name}"
        self.header = table.horizontalHeader()
        self.header.setSectionsMovable(True)
        self.header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.header.customContextMenuRequested.connect(
            lambda pos: self.menu(self.header.viewport().mapToGlobal(pos)))
        self.busy = False
        state = preferences.value(self.key)
        self.custom = bool(state and self.header.restoreState(state))
        self.header.sectionMoved.connect(self.changed)
        self.header.sectionResized.connect(self.changed)
        self.timer = QTimer(table)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(table.resizeRowsToContents)

    def changed(self, *_):
        if not self.busy:
            self.custom = True
            self.settings.setValue(self.key, self.header.saveState())
            self.timer.start(100)

    def menu(self, position):
        menu = QMenu(self.table)
        for index in range(self.table.columnCount()):
            action = menu.addAction(self.table.horizontalHeaderItem(index).text().title())
            action.setCheckable(True)
            visible = not self.table.isColumnHidden(index)
            action.setChecked(visible)
            action.setEnabled(not visible or self.header.count()-self.header.hiddenSectionCount() > 1)
            action.triggered.connect(lambda shown, i=index: self.show_column(i, shown))
        menu.addSeparator()
        menu.addAction("Reset columns", self.reset)
        menu.exec(position)
        menu.deleteLater()

    def show_column(self, index, shown):
        self.table.setColumnHidden(index, not shown)
        self.changed()

    def reset(self):
        self.busy = True
        for i in range(self.header.count()):
            self.table.showColumn(i)
            self.header.moveSection(self.header.visualIndex(i), i)
        self.table.resizeColumnsToContents()
        self.table.resizeRowsToContents()
        self.custom = self.busy = False
        self.settings.remove(self.key)


class QuickSearch(QDialog):
    """Search active records independently of the table's current filters."""
    def __init__(self, parent, records, pages):
        super().__init__(parent)
        self.setWindowTitle("Search University Tracker")
        self.resize(650, 470)
        self.pages = pages
        self.records = records
        self.choice = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        self.query = QLineEdit()
        self.query.setPlaceholderText("Search programs, countries, notes or pages…")
        self.query.addAction(icon("search"), QLineEdit.ActionPosition.LeadingPosition)
        self.results = QListWidget()
        self.results.setObjectName("compareList")
        self.results.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        layout.addWidget(self.query)
        layout.addWidget(self.results)
        layout.addWidget(QLabel("↑ ↓  Select     Enter  Open     Esc  Close"))
        self.query.textChanged.connect(self.populate)
        self.query.returnPressed.connect(self.open_current)
        self.results.itemClicked.connect(self.open_current)
        self.results.itemActivated.connect(self.open_current)
        self.populate()
        self.query.setFocus()

    def populate(self):
        self.results.clear()
        terms = self.query.text().casefold().split()
        for page in self.pages:
            if all(t in page.casefold() for t in terms):
                self.add(page, page, page)
        for index, r in enumerate(self.records):
            content = " ".join(r.values()).casefold()
            if all(t in content for t in terms):
                title = "  ·  ".join(r.get(k, "") for k in ("University", "Program Name", "Country"))
                self.add(title, index, "Applications")
        if self.results.count():
            self.results.setCurrentRow(0)
        else:
            self.results.addItem("No matching programs or pages")
            self.results.item(0).setFlags(Qt.ItemFlag.NoItemFlags)

    def add(self, title, value, symbol):
        item = QListWidgetItem(icon(symbol), title)
        item.setData(Qt.ItemDataRole.UserRole, value)
        item.setToolTip(title)
        self.results.addItem(item)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up) and self.query.hasFocus():
            offset = 1 if event.key() == Qt.Key.Key_Down else -1
            self.results.setCurrentRow((self.results.currentRow()+offset) % self.results.count())
            return
        super().keyPressEvent(event)

    def open_current(self):
        item = self.results.currentItem()
        if item and item.data(Qt.ItemDataRole.UserRole) is not None:
            self.choice = item.data(Qt.ItemDataRole.UserRole)
            self.accept()


WORKSPACE_STYLE = """
QFrame#panel QLabel, QFrame#statCard QLabel, QFrame#toolCard QLabel,
QFrame#panel QWidget#sectionHeading, QFrame#panel QScrollArea,
QFrame#panel QScrollArea QWidget {background: transparent;}
QFrame#panel QScrollArea QScrollBar::handle:vertical {background:#94A9C5;}
QPushButton#chartBar {text-align:left; border:none; border-radius:6px; background:transparent; color:#24425F;}
QPushButton#chartBar:hover, QPushButton#chartBar:focus {background:#E9F2FF;}
#sidebar QPushButton#navButton {padding:6px 11px; text-align:left;}
#sidebar QPushButton#navButton:checked {background:#2465D8; color:white;}
#sidebar QPushButton#navButton[compact="true"] {padding:6px 0; text-align:center;}
#sidebar QLabel#brand {color:white; font-size:14pt; font-weight:700; letter-spacing:1px;}
#sidebar QPushButton#sidebarToggle {border:0; background:#193F64; border-radius:7px; padding:8px;}
#sidebar QPushButton#sidebarToggle:hover {background:#275589;}
QPushButton#detailTool:checked, QPushButton#detailTool:checked:focus {background:#2563EB; color:white; border-color:#2563EB;}
QPushButton#detailTool:disabled, QPushButton#primaryButton:disabled, QPushButton#dangerButton:disabled {
    background:#EFF3F8; color:#657A91; border:1px solid #D0DFEE;}
QLabel#hint, QLabel#pageSubtitle, QLabel#statLabel {color:#54708D;}
QToolTip {background:#183758; color:white; border:1px solid #456588; padding:5px;}
"""

DARK_STYLE = """
QWidget, QMainWindow, QDialog, QStatusBar, QScrollArea {background:#101C2D; color:#E3EDFF;}
QFrame#panel, QFrame#statCard, QFrame#toolCard, QTabWidget::pane {background:#192B40; border-color:#2E4561;}
QLabel#pageTitle, QLabel#sectionTitle, QLabel#toolTitle, QLabel#detailTitle, QLabel#detailSubtitle,
QLabel#hint, QLabel#pageSubtitle, QLabel#statLabel, QLabel#dialogIntro, QLabel#pathNote {color:#B3C9E3; background:transparent;}
QLabel#pageTitle, QLabel#detailTitle, QLabel#sectionTitle, QLabel#toolTitle {color:#F2F7FF;}
QLabel#statValue_blue {color:#88B9FF;} QLabel#statValue_purple {color:#C1AAFF;}
QLabel#statValue_green {color:#55D9B1;} QLabel#statValue_orange {color:#FFC87B;}
QLineEdit, QTextEdit, QDateEdit#deadlinePicker, QComboBox, QComboBox:hover, QComboBox:on,
QComboBox:focus, QLineEdit:focus, QTextEdit:focus, QCalendarWidget#deadlineCalendar,
QCalendarWidget QSpinBox, QMenu, QComboBox QAbstractItemView, QCalendarWidget QTableView,
QListWidget#tasks, QListWidget#compareList, QTableWidget, QTabBar::tab {
    background:#132338; color:#E3EDFF; border-color:#405A78; alternate-background-color:#1B314A;
    selection-background-color:#315994; selection-color:#FFFFFF;}
QLineEdit:focus, QTextEdit:focus, QComboBox:focus {border-color:#76B1FF;}
QTextBrowser#detailBody {background:#192B40; color:#E3EDFF;}
QPushButton#secondaryButton, QPushButton#stageButton, QPushButton#detailTool, QPushButton#clearDeadlineButton,
QPushButton#chartBar, QCalendarWidget QToolButton, QToolButton#comboArrow, QHeaderView::section,
QCalendarWidget QHeaderView::section, QCalendarWidget QWidget#qt_calendar_navigationbar {
    background:#223B58; border-color:#365272; color:#D8E9FF;}
QPushButton#chartBar {background:transparent;}
QPushButton#secondaryButton:hover, QPushButton#detailTool:hover, QPushButton#detailTool:focus,
QPushButton#stageButton:hover,
QPushButton#chartBar:hover, QPushButton#chartBar:focus, QPushButton#clearDeadlineButton:hover,
QToolButton#comboArrow:hover, QCalendarWidget QToolButton:hover, QCalendarWidget QTableView::item:hover,
QListWidget#tasks::item:hover, QListWidget#compareList::item:hover, QMenu::item:selected {
    background:#2B4768; color:#FFFFFF;}
QPushButton#detailTool:checked, QPushButton#detailTool:checked:focus, QTabBar::tab:selected, QCalendarWidget QTableView::item:selected {
    background:#2465D8; color:white;}
QTableWidget::item, QListWidget#compareList::item, QListWidget#tasks::item {border-color:#263D59;}
QListWidget#compareList::item:selected, QListWidget#compareList::item:selected:hover, QListWidget#tasks::item:selected,
QTableWidget::item:selected, QComboBox QAbstractItemView::item:selected {background:#315994; color:white;}
QPushButton#dangerButton {color:#FFB8BB; background:#472739; border-color:#824456;}
QPushButton#dangerButton:hover {background:#63364A;}
QPushButton#secondaryButton:disabled, QPushButton#primaryButton:disabled, QPushButton#dangerButton:disabled,
QPushButton#detailTool:disabled {color:#94AAC3; background:#263B53; border-color:#354760;}
QScrollBar:vertical, QScrollBar:horizontal, QProgressBar {background:#172A41;}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal, QSplitter::handle:horizontal {background:#516F92; border-color:#516F92;}
QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {background:#79A5DF;}
"""
