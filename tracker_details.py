"""Long-form editing, checklists, and program reading views for University Tracker."""
from __future__ import annotations

from html import escape
import json
import re

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut, QTextBlockFormat, QTextCursor, QTextDocument
from PySide6.QtWidgets import (
    QApplication, QDialog, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QProgressBar, QPushButton,
    QSplitter, QTabWidget, QTextBrowser, QTextEdit, QVBoxLayout, QWidget,
)


CHECKLISTS = {
    "Required Documents": "Document Checklist",
    "Bachelor's Prerequisites": "Prerequisite Checklist",
}
CELL_LIMIT = 32767


def checklist_items(raw):
    if not raw:
        return []
    items = json.loads(raw)
    if not isinstance(items, list) or not all(
        isinstance(item, dict) and item.keys() - {"token"} == {"title", "notes", "ready"}
        and ("token" not in item or isinstance(item["token"], str) and re.fullmatch("[0-9a-f]{32}", item["token"]))
        and isinstance(item.get("title"), str)
        and isinstance(item.get("notes"), str) and isinstance(item.get("ready"), bool)
        for item in items
    ):
        raise ValueError("Unrecognized checklist format")
    return items


def progress(items):
    return f"{sum(item['ready'] for item in items)} of {len(items)} ready"


def button(label, callback, name="detailTool"):
    control = QPushButton(label)
    control.setObjectName(name)
    control.setAutoDefault(False)
    control.setCursor(Qt.CursorShape.PointingHandCursor)
    control.clicked.connect(callback)
    return control


def is_dark(widget):
    while widget is not None:
        if widget.property("dark") is not None:
            return bool(widget.property("dark"))
        widget = widget.parentWidget()
    return False


def plain_label(text, name=""):
    label = QLabel()
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setObjectName(name)
    label.setText(text)
    label.setWordWrap(True)
    return label


class GrowingText(QTextEdit):
    """Fit wrapped text, reserving four lines and scrolling after twelve."""

    def __init__(self, name):
        super().__init__()
        self.setAccessibleName(name)
        self.setAcceptRichText(False)
        self.setPlaceholderText("Add details…")
        self.setTabChangesFocus(True)
        self.document().documentLayout().documentSizeChanged.connect(self.fit_text)
        self.fit_text()

    def fit_text(self, *_):
        line = self.fontMetrics().lineSpacing()
        margin = 2 * self.document().documentMargin()
        content = self.document().size().height() - margin
        height = round(max(4 * line, min(12 * line, content)) + margin + 2 * self.frameWidth())
        if self.height() != height:
            self.setFixedHeight(height)

    def showEvent(self, event):
        super().showEvent(event)
        self.fit_text()


class Checklist(QWidget):
    """Optional tasks kept independently of the source text."""

    def __init__(self, editor, items):
        super().__init__()
        self.editor = editor
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)
        status = QHBoxLayout()
        self.count = QLabel()
        self.count.setObjectName("sectionTitle")
        status.addWidget(self.count)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        status.addWidget(self.bar, 1)
        status.addWidget(button("Add from text", self.import_lines))
        layout.addLayout(status)
        layout.addWidget(plain_label("Add one item per line from the Text tab, or enter an item below. "
                                     "Tick an item when it’s ready."))
        add_row = QHBoxLayout()
        self.new_item = QLineEdit()
        self.new_item.setPlaceholderText("New checklist item")
        self.new_item.returnPressed.connect(self.add_item)
        add_row.addWidget(self.new_item, 1)
        add_row.addWidget(button("+ Add item", self.add_item, "primaryButton"))
        layout.addLayout(add_row)
        columns = QSplitter(Qt.Orientation.Horizontal)
        columns.setChildrenCollapsible(False)
        self.tasks = QListWidget()
        self.tasks.setWordWrap(True)
        self.tasks.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.tasks.setObjectName("tasks")
        columns.addWidget(self.tasks)
        self.details = QWidget()
        form = QVBoxLayout(self.details)
        form.setContentsMargins(12, 0, 0, 0)
        form.addWidget(QLabel("Item name"))
        self.title = QLineEdit()
        form.addWidget(self.title)
        form.addWidget(QLabel("Requirements and notes"))
        self.notes = QTextEdit()
        self.notes.setAcceptRichText(False)
        self.notes.setPlaceholderText("Copies, translations, deadlines…")
        form.addWidget(self.notes)
        form.addWidget(button("Remove item", self.remove_item, "dangerButton"))
        columns.addWidget(self.details)
        columns.setSizes([420, 330])
        layout.addWidget(columns, 1)
        self.tasks.currentItemChanged.connect(self.show_item)
        self.title.textEdited.connect(self.rename_item)
        self.notes.textChanged.connect(self.update_notes)
        for item in items:
            self.append(**item)
        self.tasks.model().dataChanged.connect(self.task_changed)
        self.update_progress()
        self.details.setEnabled(False)
        if items:
            self.tasks.setCurrentRow(0)

    def append(self, title, notes="", ready=False, token=None):
        task = QListWidgetItem(title)
        task.setData(Qt.ItemDataRole.UserRole + 1, token)
        task.setData(Qt.ItemDataRole.UserRole, notes)
        task.setCheckState(Qt.CheckState.Checked if ready else Qt.CheckState.Unchecked)
        self.tasks.addItem(task)

    def add_item(self):
        title = self.new_item.text().strip()
        if title:
            self.append(title)
            self.new_item.clear()
            self.tasks.setCurrentRow(self.tasks.count() - 1)
            self.update_progress()
        self.new_item.setFocus()

    def import_lines(self):
        seen = {item["title"].casefold() for item in self.items()}
        start = self.tasks.count()
        for line in self.editor.toPlainText().splitlines():
            title = re.sub(r"^(?:[-*•]|\d+[.)])\s+", "", line.strip())
            if title and title.casefold() not in seen:
                self.append(title)
                seen.add(title.casefold())
        if self.tasks.count() > start:
            self.tasks.setCurrentRow(start)
            self.update_progress()
        else:
            QMessageBox.information(self, "Add from text", "No new lines found in the Text tab.")

    def show_item(self, item):
        self.details.setEnabled(item is not None)
        self.title.setText(item.text() if item else "")
        self.notes.blockSignals(True)
        self.notes.setPlainText(item.data(Qt.ItemDataRole.UserRole) if item else "")
        self.notes.blockSignals(False)

    def rename_item(self, text):
        self.tasks.currentItem().setText(text)

    def update_notes(self):
        self.tasks.currentItem().setData(Qt.ItemDataRole.UserRole, self.notes.toPlainText())

    def remove_item(self):
        self.tasks.takeItem(self.tasks.currentRow())
        self.update_progress()

    def task_changed(self, first, last, roles):
        if not roles or Qt.ItemDataRole.CheckStateRole in roles:
            self.update_progress()

    def update_progress(self):
        items = self.items()
        self.count.setText(progress(items))
        self.bar.setRange(0, max(1, len(items)))
        self.bar.setValue(sum(item["ready"] for item in items))

    def items(self):
        return [
            {"title": task.text().strip(), "notes": task.data(Qt.ItemDataRole.UserRole),
             "ready": task.checkState() == Qt.CheckState.Checked,
             **({"token": token} if (token := task.data(Qt.ItemDataRole.UserRole + 1)) else {})}
            for task in (self.tasks.item(i) for i in range(self.tasks.count()))
        ]


class TextWindow(QDialog):
    """Shared find, zoom and full-screen controls for reading and editing."""

    def __init__(self, parent, title, subtitle, text):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self.resize(900, 680)
        self.text = text
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(22, 18, 22, 18)
        self.outer.setSpacing(12)
        header = QHBoxLayout()
        heading = QVBoxLayout()
        heading.addWidget(plain_label(title, "detailTitle"))
        if subtitle:
            heading.addWidget(plain_label(subtitle, "detailSubtitle"))
        header.addLayout(heading, 1)
        self.toolbar = QHBoxLayout()
        header.addLayout(self.toolbar)
        self.outer.addLayout(header)
        self.font_size = 12
        self.zoom(0)
        for label, change, description in (("A−", -1, "Decrease text size"), ("A+", 1, "Increase text size")):
            control = button(label, lambda _, delta=change: self.zoom(delta))
            control.setAccessibleName(description)
            control.setToolTip(description)
            self.toolbar.addWidget(control)
        self.toolbar.addWidget(button("Find", self.start_find))
        self.full_screen = button("Full screen", self.toggle_screen)
        self.toolbar.addWidget(self.full_screen)
        self.search = QWidget()
        search_layout = QHBoxLayout(self.search)
        search_layout.setContentsMargins(0, 0, 0, 0)
        self.query = QLineEdit()
        self.query.setPlaceholderText("Find in text…")
        self.query.returnPressed.connect(self.find)
        self.feedback = QLabel()
        search_layout.addWidget(self.query, 1)
        search_layout.addWidget(self.feedback)
        search_layout.addWidget(button("Previous", lambda: self.find(True)))
        search_layout.addWidget(button("Next", lambda: self.find()))
        search_layout.addWidget(button("Close", self.close_find))
        self.outer.addWidget(self.search)
        self.search.hide()
        for key, callback in (("Ctrl+F", self.start_find), ("F11", self.toggle_screen),
                              ("F3", self.find), ("Shift+F3", lambda: self.find(True))):
            QShortcut(QKeySequence(key), self, activated=callback)

    def zoom(self, delta):
        self.font_size = min(24, max(9, self.font_size + delta))
        if getattr(self, "checklist", None):
            self.checklist.setStyleSheet(f"QListWidget, QTextEdit, QLineEdit {{ font-size: {self.font_size}pt; }}")
        background, ink, border = ("#132338", "#E3EDFF", "#405A78") if is_dark(self) else (
            "#FFFFFF", "#173F5F", "#D6E3F1")
        self.text.setStyleSheet(f"QTextEdit {{ font-size: {self.font_size}pt; background: {background};"
                                f" color: {ink}; padding: 12px; border: 1px solid {border}; border-radius: 9px; }}")

    def toggle_screen(self):
        if self.isFullScreen():
            self.showMaximized() if self.was_maximized else self.showNormal()
            self.full_screen.setText("Full screen")
        else:
            self.was_maximized = self.isMaximized()
            self.showFullScreen()
            self.full_screen.setText("Exit full screen")

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            if self.search.isVisible():
                self.close_find()
                return
            if self.isFullScreen():
                self.toggle_screen()
                return
        super().keyPressEvent(event)

    def start_find(self):
        self.search.show()
        self.query.setFocus()
        self.query.selectAll()

    def close_find(self):
        self.search.hide()
        self.text.setFocus()

    def find(self, backwards=False):
        term = self.query.text()
        if not term:
            self.start_find()
            return
        flags = QTextDocument.FindFlag.FindBackward if backwards else QTextDocument.FindFlag(0)
        if not self.text.find(term, flags):
            cursor = self.text.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.End if backwards else QTextCursor.MoveOperation.Start)
            match = self.text.document().find(term, cursor, flags)
            if match.isNull():
                self.feedback.setText("No matches")
                return
            self.text.setTextCursor(match)
        self.feedback.clear()
        self.text.ensureCursorVisible()


class ExpandedEditor(TextWindow):
    def __init__(self, parent, name, subtitle, value, checklist=""):
        super().__init__(parent, name, subtitle, QTextEdit())
        self.text.setAcceptRichText(False)
        self.text.setPlaceholderText("Write or paste your text here…")
        self.text.setPlainText(value)
        cursor = self.text.textCursor()
        cursor.select(QTextCursor.SelectionType.Document)
        fmt = QTextBlockFormat()
        fmt.setLineHeight(135, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
        cursor.mergeBlockFormat(fmt)
        self.text.document().clearUndoRedoStacks()
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 8, 0, 0)
        tools = QHBoxLayout()
        for label, action in (("Undo", self.text.undo), ("Redo", self.text.redo),
                              ("•  Bullets", lambda: self.format_list(False)),
                              ("1.  Number", lambda: self.format_list(True)),
                              ("Copy all", lambda: QApplication.clipboard().setText(self.text.toPlainText()))):
            tools.addWidget(button(label, action))
        tools.addStretch()
        self.stats = QLabel()
        self.stats.setObjectName("detailSubtitle")
        tools.addWidget(self.stats)
        layout.addLayout(tools)
        layout.addWidget(self.text, 1)
        self.text.textChanged.connect(self.update_stats)
        self.update_stats()
        self.checklist = None
        self.raw = checklist or ""
        if name in CHECKLISTS:
            self.tabs = QTabWidget()
            self.tabs.addTab(page, "Text")
            self.checklist = Checklist(self.text, checklist_items(checklist))
            self.zoom(0)
            self.tabs.addTab(self.checklist, "Checklist")
            self.tabs.currentChanged.connect(self.tab_changed)
            self.outer.addWidget(self.tabs, 1)
        else:
            self.outer.addWidget(page, 1)
        footer = QHBoxLayout()
        footer.addWidget(plain_label("Apply returns to the form. Save the program to keep your changes.", "detailSubtitle"), 1)
        footer.addWidget(button("Cancel", self.reject, "secondaryButton"))
        footer.addWidget(button("Apply", self.accept, "primaryButton"))
        self.outer.addLayout(footer)
        self.text.setFocus()

    def tab_changed(self, index):
        if index:
            self.search.hide()
            self.checklist.new_item.setFocus()
        else:
            self.text.setFocus()

    def find(self, backwards=False):
        if self.checklist:
            self.tabs.setCurrentIndex(0)
        super().find(backwards)

    def start_find(self):
        if self.checklist:
            self.tabs.setCurrentIndex(0)
        super().start_find()

    def update_stats(self):
        value = self.text.toPlainText()
        self.stats.setText(f"{len(value.split()):,} words  ·  {len(value):,} characters")

    def format_list(self, numbered):
        cursor = self.text.textCursor()
        start, end = cursor.selectionStart(), cursor.selectionEnd()
        cursor.setPosition(start)
        cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
        start = cursor.position()
        if end > start and self.text.document().findBlock(end).position() == end:
            end -= 1
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
        lines = cursor.selectedText().split("\u2029")
        prefixes = [f"{i}. " if numbered else "• " for i in range(1, len(lines) + 1)]
        remove = all(line.startswith(prefix) for line, prefix in zip(lines, prefixes))
        cursor.insertText("\n".join(
            ("" if remove else prefix) + re.sub(r"^(?:•|\d+\.)\s+", "", line)
            for line, prefix in zip(lines, prefixes)
        ))
        if len(lines) > 1:
            cursor.setPosition(start, QTextCursor.MoveMode.KeepAnchor)
        self.text.setTextCursor(cursor)
        self.text.setFocus()

    def accept(self):
        if self.checklist:
            if self.checklist.new_item.text().strip():
                self.checklist.add_item()
            items = self.checklist.items()
            for index, item in enumerate(items):
                if not item["title"]:
                    self.tabs.setCurrentIndex(1)
                    self.checklist.tasks.setCurrentRow(index)
                    self.checklist.title.setFocus()
                    QMessageBox.warning(self, "Missing item name", "Enter an item name or remove the item.")
                    return
            self.raw = json.dumps(items, ensure_ascii=False, separators=(",", ":")) if items else ""
        if max(len(self.raw), len(self.text.toPlainText())) > CELL_LIMIT:
            QMessageBox.warning(self, "Too much text", "The text and checklist must each fit in "
                                "one Excel cell (32,767 characters). Shorten the entry before applying.")
            return
        super().accept()


def html_text(value):
    return escape(value).replace("\n", "<br>")


def field_html(name, value, items=(), dark=False):
    accent, success, muted = ("#96C2FF", "#73E0B9", "#B3C9E3") if dark else (
        "#235A97", "#14634F", "#476582")
    body = html_text(value)
    if items:
        body += f"<p style='color:{success}'><b>{progress(items)}</b></p>"
        for item in items:
            mark = "☑" if item["ready"] else "☐"
            body += f"<p>{mark} &nbsp;{html_text(item['title'])}"
            if item["notes"]:
                body += f"<br><span style='color:{muted}'>{html_text(item['notes'])}</span>"
            body += "</p>"
    return (f"<p style='margin-top:18px; margin-bottom:4px; color:{accent}'>"
            f"<a name='{escape(name)}'></a><b>{escape(name)}</b></p>"
            f"<p style='margin-top:0; line-height:135%'>{body}</p>")


class ProgramReader(TextWindow):
    def __init__(self, parent, record, groups, focus_field=None):
        super().__init__(parent, record["University"], record["Program Name"], QTextBrowser())
        self.record = record
        self.groups = groups
        self.collapsed = set()
        self.text.setOpenLinks(False)
        self.text.anchorClicked.connect(lambda url: self.toggle_group(int(url.fragment())))
        self.outer.addWidget(self.text, 1)
        footer = QHBoxLayout()
        footer.addWidget(button("Expand all", self.expand_all))
        footer.addWidget(button("Collapse all", self.collapse_all))
        footer.addStretch()
        footer.addWidget(button("Close", self.close, "secondaryButton"))
        footer.addWidget(button("Edit program", self.accept, "primaryButton"))
        self.outer.addLayout(footer)
        self.render()
        if focus_field:
            self.text.scrollToAnchor(focus_field)

    def toggle_group(self, index):
        self.collapsed.symmetric_difference_update({index})
        self.render()

    def expand_all(self):
        if self.collapsed:
            self.collapsed.clear()
            self.render()

    def collapse_all(self):
        self.collapsed = set(range(len(self.groups)))
        self.render()

    def find(self, backwards=False):
        self.expand_all()
        super().find(backwards)

    def render(self):
        scroll = self.text.verticalScrollBar()
        offset = scroll.value()
        parts = []
        dark = is_dark(self)
        bg, fg = ("#223B58", "#D8E9FF") if dark else ("#EBF3FF", "#173F6B")
        for i, (group, fields) in enumerate(self.groups.items()):
            rows = []
            for name in fields:
                try:
                    items = checklist_items(self.record.get(CHECKLISTS.get(name)))
                except ValueError:
                    items = []
                    rows.append(field_html(CHECKLISTS[name], "Check the imported checklist data."))
                if self.record.get(name) or items:
                    rows.append(field_html(name, self.record.get(name, ""), items, dark))
            if not rows:
                continue
            arrow = "▸" if i in self.collapsed else "▾"
            parts.append(f"<h3 style='background:{bg}'><a href='#{i}' style='color:{fg};"
                         f"text-decoration:none'>&nbsp;{arrow} &nbsp;{escape(group)}&nbsp;</a></h3>")
            if i not in self.collapsed:
                parts.extend(rows)
        self.text.setHtml("".join(parts))
        scroll.setValue(offset)


DETAIL_STYLE = """
QPushButton#detailTool {
    background: #E9F2FF; color: #174E91; border: 1px solid #D1E2FA;
    border-radius: 6px; padding: 6px 10px; font-weight: 600;
}
QPushButton#detailTool:hover, QPushButton#detailTool:focus { background: #D8E9FF; border-color: #6799E8; }
QLabel#detailSubtitle { color: #49637E; background: transparent; }
QSplitter::handle:horizontal { background: #CBDDEF; margin: 12px 4px; border-radius: 2px; }
QSplitter::handle:horizontal:hover { background: #5288DC; }
QProgressBar { background: #DCE7F6; border: 0; border-radius: 4px; }
QProgressBar::chunk { background: #16805D; border-radius: 4px; }
QListWidget#tasks { background: white; color: #173F5F; border: 1px solid #D6E3F1; border-radius: 8px; }
QListWidget#tasks::item { padding: 9px; border-bottom: 1px solid #E7EEF8; }
QListWidget#tasks::item:hover { background: #F0F6FF; color: #173F5F; }
QListWidget#tasks::item:selected { background: #DCEBFF; color: #123A63; }
"""
