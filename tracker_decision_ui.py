"""Eligibility and weighted shortlist views."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QDialog, QDialogButtonBox, QFrame, QGridLayout,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QScrollArea, QVBoxLayout, QWidget,
)

from tracker_decision import DEFAULT_WEIGHTS, PROFILE, checks, rank, validate_profile, verdict
from tracker_details import button, plain_label


def title(record):
    return "  ·  ".join(record.get(k, "") for k in ("University", "Program Name", "Country"))


def load_profile(settings):
    profile = {key: settings.value(f"eligibility/{key}", "", type=str) for key in PROFILE}
    profile["international"] = settings.value("eligibility/international", False, type=bool)
    profile["either"] = settings.value("eligibility/either", False, type=bool)
    return profile


class ProfileEditor(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.setWindowTitle("Applicant profile")
        self.resize(520, 440)
        self.settings = owner.preferences
        profile = load_profile(self.settings)
        outer = QVBoxLayout(self)
        outer.setSpacing(12)
        outer.addWidget(plain_label("Enter your scores on the same scales as your programs. "
                                    "Leave unavailable scores blank. These settings stay on this device.", "hint"))
        form = QGridLayout()
        self.fields = {}
        for i, key in enumerate(PROFILE):
            field = self.fields[key] = QLineEdit(profile[key])
            field.setAccessibleName(key)
            field.setClearButtonEnabled(True)
            form.addWidget(QLabel(key), i, 0)
            form.addWidget(field, i, 1)
        outer.addLayout(form)
        self.international = QCheckBox("Check international student acceptance")
        self.international.setChecked(profile["international"])
        outer.addWidget(self.international)
        self.either = QCheckBox("Treat IELTS and TOEFL as alternatives across all programs")
        self.either.setChecked(profile["either"])
        outer.addWidget(self.either)
        self.hint = plain_label("Verify which tests and score scales each university accepts.", "hint")
        outer.addWidget(self.hint)
        actions = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        actions.accepted.connect(self.accept)
        actions.rejected.connect(self.reject)
        actions.addButton("Clear fields", QDialogButtonBox.ButtonRole.ResetRole).clicked.connect(self.clear)
        outer.addWidget(actions)

    def clear(self):
        for field in self.fields.values():
            field.clear()
        self.international.setChecked(False)
        self.either.setChecked(False)

    def accept(self):
        profile = {key: field.text().strip() for key, field in self.fields.items()}
        try:
            validate_profile(profile)
        except ValueError as exc:
            self.hint.setText(str(exc))
            return
        profile.update(international=self.international.isChecked(), either=self.either.isChecked())
        for key, value in profile.items():
            self.settings.setValue(f"eligibility/{key}", value)
        super().accept()


class Eligibility(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(12)
        tools = QHBoxLayout()
        self.profile_label = plain_label("", "detailSubtitle")
        tools.addWidget(self.profile_label, 1)
        tools.addWidget(button("Edit profile", self.edit_profile, "primaryButton"))
        outer.addLayout(tools)
        body = QHBoxLayout()
        body.setSpacing(14)
        left = QVBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Find a program…")
        self.search.setClearButtonEnabled(True)
        left.addWidget(self.search)
        self.filter = owner._combo(["All results", "Checks passed", "Needs review", "Gap found"])
        self.filter.setAccessibleName("Eligibility result")
        left.addWidget(self.filter)
        self.programs = QListWidget()
        self.programs.setObjectName("tasks")
        self.programs.setWordWrap(True)
        self.programs.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        left.addWidget(self.programs, 1)
        body.addLayout(left, 2)
        right = QFrame()
        right.setObjectName("panel")
        details = QVBoxLayout(right)
        details.setContentsMargins(14, 14, 14, 14)
        self.name = plain_label("", "sectionTitle")
        self.name.setMaximumHeight(60)
        details.addWidget(self.name)
        self.result = plain_label("", "detailSubtitle")
        details.addWidget(self.result)
        self.table = owner._table(["CHECK", "RESULT", "DETAILS"])
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.reflow = QTimer(self)
        self.reflow.setSingleShot(True)
        self.reflow.timeout.connect(self.table.resizeRowsToContents)
        self.table.horizontalHeader().sectionResized.connect(lambda *_: self.reflow.start(0))
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        details.addWidget(self.table, 1)
        self.edit_button = button("Edit program requirements", self.edit_record)
        details.addWidget(self.edit_button)
        body.addWidget(right, 4)
        outer.addLayout(body, 1)
        outer.addWidget(plain_label("Use these checks as a starting point. Verify test versions, exemptions, "
                                    "deadlines and remaining requirements with the university.", "hint"))
        self.programs.currentItemChanged.connect(self.details)
        self.search.textChanged.connect(self.refresh)
        self.filter.currentIndexChanged.connect(self.refresh)

    def edit_profile(self):
        dialog = ProfileEditor(self.owner)
        if dialog.exec():
            self.refresh()
            self.owner._compare_selection_changed()
        dialog.deleteLater()

    def current_id(self):
        item = self.programs.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def refresh(self, *_):
        selected = self.current_id()
        profile = load_profile(self.owner.preferences)
        summary = [f"{key} {profile[key]}" for key in PROFILE if profile[key]]
        if profile["international"]:
            summary.append("International")
        if profile["either"]:
            summary.append("Either English test")
        self.profile_label.setText("   ·   ".join(summary) or "Add your GPA and test scores to check requirements.")
        self.rows = {}
        self.programs.blockSignals(True)
        self.programs.clear()
        row = 0
        for i, record in enumerate(self.owner.store.records):
            label = title(record)
            if not all(word in label.casefold() for word in self.search.text().casefold().split()):
                continue
            results = checks(record, profile)
            status = verdict(results)
            if self.filter.currentIndex() and self.filter.currentText() != status:
                continue
            self.rows[record.uid] = (i, results)
            item = QListWidgetItem(f"{label}\n{status}")
            item.setToolTip(label)
            item.setData(Qt.ItemDataRole.UserRole, record.uid)
            if selected == record.uid:
                row = self.programs.count()
            self.programs.addItem(item)
        self.programs.setCurrentRow(row)
        self.programs.blockSignals(False)
        self.details()

    def details(self, *_):
        current = self.rows.get(self.current_id())
        self.edit_button.setEnabled(bool(current))
        if not current:
            self.name.setText("No matching programs" if self.owner.store.records else "Add your first program")
            self.result.clear()
            self.table.setRowCount(0)
            return
        index, results = current
        name = title(self.owner.store.records[index])
        self.name.setText(name)
        self.name.setToolTip(name)
        self.result.setText(verdict(results))
        self.owner._fill_table(self.table, [([row.name, row.state, row.reason], None) for row in results])
        self.table.setColumnWidth(0, 128)
        self.table.setColumnWidth(1, 96)
        self.table.horizontalHeader().setMaximumSectionSize(10000)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.resizeRowsToContents()

    def showEvent(self, event):
        super().showEvent(event)
        self.reflow.start(0)

    def edit_record(self):
        if self.current_id() in self.rows:
            self.owner._edit_index(self.rows[self.current_id()][0])


class WeightedComparison(QDialog):
    def __init__(self, owner, records):
        super().__init__(owner)
        self.owner = owner
        self.records = records
        self.setWindowTitle("Weighted comparison")
        self.resize(970, 690)
        self.setMinimumSize(720, 500)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 18)
        outer.setSpacing(10)
        outer.addWidget(plain_label("What matters most to you?", "sectionTitle"))
        outer.addWidget(plain_label("Enter weights from 0 to 100. Set a weight to 0 to ignore it. "
                                    "The remaining criteria share 100 points in proportion to their weights.", "hint"))
        grid = QGridLayout()
        self.weights = {}
        for col, (key, default) in enumerate(DEFAULT_WEIGHTS.items()):
            try:
                value = int(owner.preferences.value("weights/" + key, default))
            except (ValueError, TypeError):
                value = default
            self.weights[key] = field = QLineEdit(str(value))
            field.setAccessibleName(key + " weight")
            grid.addWidget(plain_label(key, "detailSubtitle"), 0, col)
            grid.addWidget(field, 1, col)
            field.textChanged.connect(self.refresh)
        outer.addLayout(grid)
        self.hint = plain_label("", "hint")
        outer.addWidget(self.hint)
        self.table = owner._table(["PROGRAM", "SCORE", *[k.upper() for k in DEFAULT_WEIGHTS]])
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        outer.addWidget(self.table, 1)
        info = QScrollArea()
        info.setWidgetResizable(True)
        info.setMaximumHeight(125)
        info.setWidget(plain_label(
            "Each column shows points added to the score. Net cost uses confirmed funding over the full program. "
            "The least expensive option gets full cost points and the most expensive gets zero, with a linear "
            "scale between them. Equal costs get full points. Coverage is confirmed funding divided by expenses, "
            "capped at 100%. Readiness is the share of checked documents.\n"
            "Research fit scores 100, 75, 50, 25 or 0 from Excellent to Poor. "
            "Priority scores 100, 65, 30 or 0 from High to Backup. "
            "Check eligibility separately before making a decision.", "hint"))
        outer.addWidget(info)
        actions = QHBoxLayout()
        actions.addWidget(button("Reset weights", self.reset))
        actions.addStretch()
        actions.addWidget(button("Close", self.reject))
        self.save_button = button("Save weights", self.accept, "primaryButton")
        actions.addWidget(self.save_button)
        outer.addLayout(actions)
        self.refresh()

    def reset(self):
        for key, value in DEFAULT_WEIGHTS.items():
            self.weights[key].setText(str(value))

    def values(self):
        values = {}
        for key, field in self.weights.items():
            value = field.text().strip()
            if len(value) > 3 or not value.isdecimal() or int(value) > 100:
                raise ValueError(f"Enter a whole number from 0 to 100 for {key}.")
            values[key] = int(value)
        if not any(values.values()):
            raise ValueError("Give at least one criterion a positive weight.")
        return values

    def refresh(self, *_):
        try:
            weights = self.values()
        except ValueError as exc:
            self.hint.setText(str(exc))
            self.table.setRowCount(0)
            self.save_button.setEnabled(False)
            return
        results, skipped = rank(self.records, weights)
        self.save_button.setEnabled(True)
        messages = [f"{key} ({reason.lower()})" for key, reason in skipped.items() if reason != "Off"]
        summary = "Excluded for everyone — " + ", ".join(messages) if messages else "All active criteria are comparable."
        if not results or results[0][1] is None:
            summary = "No shared criteria to score. " + summary
        self.hint.setText(summary)
        rows = []
        profile = load_profile(self.owner.preferences)
        for record, score, points in results:
            label = title(record) + "\n" + verdict(checks(record, profile))
            values = [label, f"{score:.2f}" if score is not None else "—"]
            values.extend(f"{points[k]:.2f}" if k in points else "—" for k in DEFAULT_WEIGHTS)
            rows.append((values, None))
        self.owner._fill_table(self.table, rows)
        self.table.setColumnWidth(0, 240)
        self.table.resizeRowsToContents()

    def accept(self):
        if self.save_button.isEnabled():
            for key, value in self.values().items():
                self.owner.preferences.setValue("weights/" + key, value)
            super().accept()
