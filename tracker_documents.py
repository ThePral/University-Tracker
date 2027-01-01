"""Shared local document library and in-memory previews."""
from datetime import date
import os
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImageReader, QPixmap
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPdfWidgets import QPdfView
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QScrollArea,
    QSizePolicy, QSplitter, QTextEdit, QVBoxLayout, QWidget,
)

from tracker_details import button, checklist_items, plain_label
from tracker_storage import temporary_path

CATEGORIES = ["Other", "CV", "Transcript", "Certificate", "Motivation letter", "Recommendation",
              "Proposal", "Admission letter", "Scholarship", "Identification", "Test score"]


def program_name(record):
    return " · ".join(record.get(k, "") for k in ("University", "Program Name", "Country"))


def expiry_label(doc):
    if not doc["expires"]:
        return ""
    days = (date.fromisoformat(doc["expires"]) - date.today()).days
    if days < 0:
        return "Expired " + doc["expires"]
    if not days:
        return "Expires today"
    return f"Expires in {days}d" if days <= 30 else "Expires " + doc["expires"]


def expiry_reminders(docs, today, lead, sent):
    for doc in docs:
        if doc["expires"]:
            left = (date.fromisoformat(doc["expires"]) - today).days
            key = f"doc|{doc['expires']}|{doc['id']}|{'today' if not left else 'soon'}"
            if 0 <= left <= lead and key not in sent:
                yield key, f"{doc['name']} · expires {doc['expires']}"


class Preview(QDialog):
    """Keep the buffer alive for deferred page rendering. Never launch an attachment."""
    def __init__(self, parent, name, data):
        super().__init__(parent)
        self.setWindowTitle(name)
        self.resize(850, 760)
        layout = QVBoxLayout(self)
        self.buffer = QBuffer(self)
        self.buffer.setData(data)
        self.buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        suffix = Path(name).suffix.lower()
        if suffix == ".pdf":
            self.pdf = QPdfDocument(self)
            self.pdf.load(self.buffer)
            if self.pdf.status() == QPdfDocument.Status.Ready:
                self.view = QPdfView(self)
                self.view.setDocument(self.pdf)
                self.view.setPageMode(QPdfView.PageMode.MultiPage)
                self.view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
                layout.addWidget(self.view)
                return
        elif suffix in (".jpg", ".jpeg", ".png", ".bmp", ".webp"):
            image = QImageReader(self.buffer).read()
            if not image.isNull():
                label = QLabel()
                label.setPixmap(QPixmap.fromImage(image))
                scroll = QScrollArea()
                scroll.setWidget(label)
                scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
                layout.addWidget(scroll)
                return
        elif suffix in (".txt", ".md", ".csv") and len(data) <= 2_000_000:
            text = QTextEdit()
            text.setReadOnly(True)
            text.setPlainText(data.decode("utf-8-sig", errors="replace"))
            layout.addWidget(text)
            return
        self.resize(460, 150)
        layout.addWidget(plain_label("Preview unavailable. Use Save copy to view this file in another app."))


def form(parent, title, fields):
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    dialog.setMinimumWidth(570)
    layout = QFormLayout(dialog)
    layout.setSpacing(14)
    for label, field in fields:
        layout.addRow(label, field)
    actions = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    actions.accepted.connect(dialog.accept)
    actions.rejected.connect(dialog.reject)
    layout.addRow(actions)
    return dialog


class Documents(QWidget):
    def __init__(self, owner, date_picker):
        super().__init__()
        self.owner, self.store, self.date_picker = owner, owner.store, date_picker
        self.docs = []
        self.setAcceptDrops(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        filters = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search documents and filenames")
        self.program = self.combo("Filter by program")
        self.category = self.combo("Filter by category")
        self.category.addItems(["All categories", *CATEGORIES])
        filters.addWidget(self.search, 3)
        filters.addWidget(self.program, 3)
        filters.addWidget(self.category, 2)
        filters.addWidget(button("Add files…", self.choose, "primaryButton"))
        layout.addLayout(filters)
        self.info = plain_label("", "hint")
        layout.addWidget(self.info)
        split = QSplitter()
        split.setChildrenCollapsible(False)
        layout.addWidget(split, 1)
        self.files = QListWidget()
        self.files.setObjectName("tasks")
        self.files.setMinimumWidth(220)
        self.files.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.files.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        split.addWidget(self.files)
        self.panel = QFrame()
        self.panel.setObjectName("panel")
        split.addWidget(self.panel)
        split.setSizes([350, 480])
        box = QVBoxLayout(self.panel)
        box.setContentsMargins(18, 16, 18, 16)
        box.setSpacing(10)
        self.name = plain_label("", "sectionTitle")
        self.name.setMaximumHeight(58)
        self.meta = plain_label("", "hint")
        box.addWidget(self.name)
        box.addWidget(self.meta)
        actions = QHBoxLayout()
        actions.addWidget(button("Edit details", self.edit))
        actions.addWidget(button("New version…", self.add_version))
        actions.addStretch()
        actions.addWidget(button("Delete", self.delete, "dangerButton"))
        box.addLayout(actions)
        box.addWidget(plain_label("Version history", "toolTitle"))
        self.history = self.combo("Version history")
        box.addWidget(self.history)
        self.filename = plain_label("", "hint")
        self.filename.setMaximumHeight(36)
        box.addWidget(self.filename)
        self.history.currentIndexChanged.connect(self.show_filename)
        versions = QHBoxLayout()
        versions.addWidget(button("Preview", self.preview, "secondaryButton"))
        versions.addWidget(button("Save copy…", self.export))
        box.addLayout(versions)
        box.addSpacing(6)
        links = QHBoxLayout()
        links.addWidget(plain_label("Linked programs", "toolTitle"), 1)
        links.addWidget(button("Link…", self.link))
        self.remove_link = button("Unlink", self.unlink)
        links.addWidget(self.remove_link)
        box.addLayout(links)
        self.links = QListWidget()
        self.links.setObjectName("tasks")
        self.links.setWordWrap(True)
        self.links.setMinimumHeight(70)
        box.addWidget(self.links, 1)
        self.empty = plain_label("Drop files here or choose Add files to start your library.", "detailSubtitle")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.empty, 1)
        self.split = split
        self.files.currentItemChanged.connect(self.details)
        self.files.itemDoubleClicked.connect(self.preview)
        self.search.textChanged.connect(self.filter)
        self.program.currentIndexChanged.connect(self.filter)
        self.category.currentIndexChanged.connect(self.filter)

    def combo(self, label):
        combo = self.owner._combo([])
        combo.setAccessibleName(label)
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        combo.setMinimumWidth(115)
        return combo

    def current(self):
        item = self.files.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def refresh(self, select=None):
        self.docs = self.store.documents()
        self.records = {r.uid: r for r in self.store.records + self.store.trash}
        last = self.program.currentData()
        self.program.blockSignals(True)
        self.program.clear()
        self.program.addItem("All programs")
        for r in self.store.records:
            self.program.addItem(program_name(r), r.uid)
        self.program.setCurrentIndex(max(0, self.program.findData(last)))
        self.program.blockSignals(False)
        self.filter(select=select)

    def open_program(self, uid):
        self.search.clear()
        self.category.setCurrentIndex(0)
        self.program.setCurrentIndex(max(0, self.program.findData(uid)))
        self.owner.navigate("Documents")

    def filter(self, *_, select=None):
        uid = self.program.currentData()
        query = self.search.text().strip().casefold()
        selected = select or (self.current() or {}).get("id")
        self.files.blockSignals(True)
        self.files.clear()
        row = 0
        for doc in self.docs:
            if uid and not any(program == uid for program, _ in doc["links"]):
                continue
            if self.category.currentIndex() and self.category.currentText() != doc["category"]:
                continue
            if query and query not in " ".join([doc["name"], *(v["filename"] for v in doc["versions"])]).casefold():
                continue
            summary = " · ".join(filter(None, [doc["category"], f"v{len(doc['versions'])}", expiry_label(doc)]))
            item = QListWidgetItem(doc["name"] + "\n" + summary)
            item.setData(Qt.ItemDataRole.UserRole, doc)
            item.setToolTip(item.text())
            if doc["id"] == selected:
                row = self.files.count()
            self.files.addItem(item)
        self.files.blockSignals(False)
        self.files.setCurrentRow(row)
        count = self.files.count()
        self.split.setVisible(bool(count))
        self.empty.setVisible(not count)
        self.empty.setText("No matches. Clear the filters or add files." if self.docs else
                           "Drop files here or choose Add files to start your library.")
        target = "link to the selected program" if uid else "add to the shared library"
        self.info.setText(f"{count} of {len(self.docs)} documents   ·   Drop files here to {target}   ·   50 MB per file")

    def show_filename(self):
        name = (self.history.currentData() or {}).get("filename", "")
        self.filename.setText(name)
        self.filename.setToolTip(name)

    def details(self, *_):
        doc = self.current()
        self.history.clear()
        self.links.clear()
        if not doc:
            return
        self.name.setText(doc["name"])
        self.name.setToolTip(doc["name"])
        self.meta.setText(doc["category"] + "   ·   " + (expiry_label(doc) or "No expiry date"))
        for version in doc["versions"]:
            label = (f"v{version['version']}   ·   {version['added'][:16]}   ·   "
                     f"{version['size'] / 1024:,.1f} KB")
            self.history.addItem(label, version)
            self.history.setItemData(self.history.count()-1, version["filename"], Qt.ItemDataRole.ToolTipRole)
        for uid, token in doc["links"]:
            record = self.records.get(uid)
            if record is None:
                continue
            title = program_name(record)
            if "Deleted at" in record:
                title += " (recycle bin)"
            if token:
                checklist = checklist_items(record.get("Document Checklist"))
                title += "\n" + next((t["title"] for t in checklist if t.get("token") == token), "Required Documents")
            item = QListWidgetItem(title)
            item.setData(Qt.ItemDataRole.UserRole, [uid, token])
            self.links.addItem(item)
        self.links.setCurrentRow(0)
        self.remove_link.setEnabled(bool(self.links.count()))

    def change(self, action, adding=False):
        try:
            added = action()
        except Exception as exc:
            QMessageBox.critical(self, "Could not save documents", str(exc))
            self.owner.refresh_backups()
            return False
        selected = added[0] if added else (self.current() or {}).get("id")
        if adding:
            self.search.clear()
            self.category.setCurrentIndex(0)
        self.refresh(selected)
        self.owner.refresh_backups()
        self.owner.check_reminders()
        self.owner.statusBar().showMessage("Document library saved", 4000)
        return True

    def choose(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Add to document library")
        if paths:
            self.add_files([Path(p) for p in paths])

    def dragEnterEvent(self, event):
        urls = event.mimeData().urls()
        if urls and all(url.isLocalFile() for url in urls):
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()

    def dropEvent(self, event):
        paths = [Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile()]
        if paths and self.add_files(paths):
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()

    def add_files(self, paths):
        return self.change(lambda: self.store.attach(paths, self.program.currentData()), adding=True)

    def add_version(self):
        uid = self.current()["id"]
        path, _ = QFileDialog.getOpenFileName(self, "Add a new version")
        if path:
            self.change(lambda: self.store.add_version(uid, Path(path)))

    def edit(self):
        doc = self.current()
        name = QLineEdit(doc["name"])
        kind = self.owner._combo(CATEGORIES)
        kind.setCurrentText(doc["category"])
        expiry = self.date_picker()
        expiry.picker.setSpecialValueText("No expiry date")
        expiry.picker.setToolTip("Choose an expiry date")
        expiry.clear_button.setToolTip("Clear the expiry date")
        expiry.set_value(doc["expires"])
        dialog = form(self, "Document details", [("Name", name), ("Category", kind), ("Expires", expiry)])
        if dialog.exec():
            self.change(lambda: self.store.update_document(doc["id"], name.text(), kind.currentText(),
                                                           expiry.value()), adding=True)

    def link(self):
        if not self.store.records:
            QMessageBox.information(self, "No programs", "Add an application before linking a file.")
            return
        doc = self.current()
        programs = self.combo("Program")
        for record in self.store.records:
            programs.addItem(program_name(record), record.uid)
        programs.setCurrentIndex(max(0, programs.findData(self.program.currentData())))
        task = self.combo("Required Documents item")

        def choices():
            task.clear()
            task.addItem("Whole program")
            record = self.records[programs.currentData()]
            for i, item in enumerate(checklist_items(record.get("Document Checklist"))):
                task.addItem(f"{i+1}. {item['title']}", i)

        programs.currentIndexChanged.connect(choices)
        choices()
        dialog = form(self, "Link document", [("Program", programs), ("Required Documents", task)])
        if dialog.exec():
            self.change(lambda: self.store.link(doc["id"], programs.currentData(), task.currentData()))

    def unlink(self):
        uid = self.current()["id"]
        item = self.links.currentItem()
        if item:
            self.change(lambda: self.store.unlink(uid, *item.data(Qt.ItemDataRole.UserRole)))

    def delete(self):
        doc = self.current()
        if QMessageBox.question(self, "Delete document",
                                f"Delete all {len(doc['versions'])} version(s) and {len(doc['links'])} link(s)? "
                                "This bypasses the recycle bin. The original files stay on disk.",
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            self.change(lambda: self.store.delete_document(doc["id"]))

    def preview(self, *_):
        version = self.history.currentData()
        try:
            data = self.store.contents(self.current()["id"], version["version"])
            dialog = Preview(self, version["filename"], data)
            dialog.exec()
            dialog.deleteLater()
        except Exception as exc:
            QMessageBox.warning(self, "Preview unavailable", str(exc))

    def export(self):
        version = self.history.currentData()
        path, _ = QFileDialog.getSaveFileName(self, "Save a copy", Path(version["filename"]).name)
        if path:
            try:
                target = Path(path)
                self.store.check_destination(target)
                data = self.store.contents(self.current()["id"], version["version"])
                with temporary_path(target.parent) as pending:
                    pending.write_bytes(data)
                    os.replace(pending, target)
                self.owner.statusBar().showMessage("Document copy saved", 4000)
            except Exception as exc:
                QMessageBox.warning(self, "Could not save copy", str(exc))
