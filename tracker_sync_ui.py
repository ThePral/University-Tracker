"""Preview and confirm a manual library transfer."""
from PySide6.QtWidgets import QDialog, QFileDialog, QFrame, QHBoxLayout, QMessageBox, QTextEdit, QVBoxLayout

from tracker_details import button, plain_label
from tracker_sync import FolderSync


class SyncDialog(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.service = FolderSync(owner.store, owner.preferences)
        self.folder = self.service.folder()
        self.preview = None
        self.setWindowTitle("Folder sync")
        self.resize(710, 590)
        box = QVBoxLayout(self)
        box.setContentsMargins(22, 20, 22, 20)
        box.setSpacing(12)
        box.addWidget(plain_label("Sync your library", "sectionTitle"))
        box.addWidget(plain_label(
            "Choose a private folder shared between your devices. Wait for your folder provider to finish "
            "syncing before switching devices. Transfers run only when you confirm them.", "hint"))
        self.path = plain_label("", "detailSubtitle")
        box.addWidget(self.path)
        tools = QHBoxLayout()
        tools.addWidget(button("Choose folder…", self.choose, "secondaryButton"))
        self.check = button("Check for changes", self.inspect)
        tools.addWidget(self.check)
        tools.addStretch()
        self.forget = button("Disconnect", self.disconnect)
        tools.addWidget(self.forget)
        box.addLayout(tools)
        card = QFrame()
        card.setObjectName("panel")
        preview = QVBoxLayout(card)
        preview.setContentsMargins(16, 14, 16, 14)
        self.status = plain_label("", "toolTitle")
        self.local = plain_label("", "detailSubtitle")
        self.shared = plain_label("", "detailSubtitle")
        self.last = plain_label("", "hint")
        for label in (self.status, self.local, self.shared, self.last):
            preview.addWidget(label)
        box.addWidget(card)
        self.changes = QTextEdit()
        self.changes.setReadOnly(True)
        self.changes.setAccessibleName("Differences between libraries")
        self.changes.setMinimumHeight(78)
        self.changes.setVisible(False)
        box.addWidget(self.changes, 1)
        box.addWidget(plain_label(
            "A transfer replaces one whole library, including deleted programs and every document version. "
            "The folder and its previous copies are unencrypted. Profile, weights and settings stay on this device.",
            "hint"))
        actions = QHBoxLayout()
        actions.addWidget(button("Close", self.reject))
        actions.addStretch()
        self.buttons = {}
        for action, label in (("Publish", "Publish local copy"), ("Receive", "Receive shared copy")):
            control = button(label, lambda _, a=action: self.transfer(a), "primaryButton")
            actions.addWidget(control)
            self.buttons[action] = control
        box.addLayout(actions)
        self.reset()

    def reset(self):
        self.preview = None
        self.path.setText(self.folder or "No folder connected")
        self.check.setEnabled(bool(self.folder))
        self.forget.setEnabled(bool(self.service.folder()))
        self.changes.setVisible(False)
        self.changes.clear()
        self.local.clear()
        self.shared.clear()
        last = self.service.settings.value(self.service.key + "time")
        self.last.setText(f"Last transfer on this device · {last}" if last and
                          self.folder == self.service.folder() else "")
        self.status.setText("Check for changes before syncing" if self.folder else "Sync is off")
        for control in self.buttons.values():
            control.setEnabled(False)

    def choose(self):
        path = QFileDialog.getExistingDirectory(self, "Choose a private sync folder", self.folder)
        if path:
            self.folder = path
            self.inspect()

    def disconnect(self):
        self.service.disconnect()
        self.folder = ""
        self.reset()
        self.owner.update_sync_note()

    def inspect(self):
        self.reset()
        try:
            result = self.preview = self.service.preview(self.folder)
        except Exception as exc:
            self.status.setText(f"Cannot sync · {exc}")
            return
        self.local.setText("This device    " + result.local.describe())
        self.shared.setText("Shared folder    " + result.shared.describe())
        self.status.setText(result.status)
        if result.local.revision and result.shared.revision and result.actions:
            changes = [f"{kind}   ·   {name}" for kind, name in result.differences()]
            self.changes.setPlainText("\n".join(changes) or
                                      "Different revisions. Program fields and document metadata match. "
                                      "File contents have not been compared.")
            self.changes.setVisible(True)
        for action in result.actions:
            self.buttons[action].setEnabled(True)

    def transfer(self, action):
        if not self.preview or action not in self.preview.actions:
            return
        message = ("Publish the entire local library? The shared copy will be replaced. "
                   "An existing shared database will be saved in Previous copies."
                   if action == "Publish" else
                   "Replace the entire local library with the shared copy? The current database will be backed up first.")
        if len(self.preview.actions) > 1:
            message = "These copies differ. Changes will not be merged.\n\n" + message
        if QMessageBox.question(self, "Confirm transfer", message,
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        try:
            self.service.sync(self.preview, action)
        except Exception as exc:
            self.reset()
            self.status.setText(f"Transfer failed · {exc}")
            self.owner.refresh_backups()
            return
        self.owner.update_sync_note()
        if action == "Receive":
            self.owner.refresh_all()
            self.owner.check_reminders()
        self.inspect()
        self.owner.statusBar().showMessage("Library transfer complete", 6000)
