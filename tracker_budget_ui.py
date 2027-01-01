"""Budget editor and comparison page for University Tracker."""
from __future__ import annotations

import csv
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFrame, QGridLayout,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QProgressBar, QScrollArea,
    QVBoxLayout, QWidget,
)

from tracker_budget import (
    AWARDS, AWARD_STATES, BUDGET, FEE_STATES, LINES, PERIODS, ZERO,
    draft, project, read_budget, serialize,
)
from tracker_details import button, plain_label


def money(value):
    return f"{value:,.2f}"


class BudgetEditor(QDialog):
    def __init__(self, owner, record):
        super().__init__(owner)
        self.setWindowTitle("Program budget")
        self.resize(820, 680)
        self.setMinimumSize(680, 480)
        plan = read_budget(record) or draft(record)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 16)
        outer.setSpacing(12)
        outer.addWidget(plain_label(f"{record['University']}  ·  {record['Program Name']}", "sectionTitle"))
        outer.addWidget(plain_label(
            "Check the amounts and periods against your application. Use one currency throughout. "
            "Annual amounts are prorated by month. Changes here leave your original entries intact.", "hint"))
        top = QHBoxLayout()
        self.currency = QLineEdit(plan["currency"])
        self.currency.setAccessibleName("Budget currency")
        self.currency.setPlaceholderText("e.g. EUR")
        self.currency.setMaximumWidth(100)
        self.months = QLineEdit(str(plan["months"]))
        self.months.setAccessibleName("Program length in months")
        self.months.setPlaceholderText("1–120")
        self.months.setMaximumWidth(88)
        self.months.setToolTip("Enter the full program length in months, from 1 to 120")
        top.addWidget(QLabel("Currency"))
        top.addWidget(self.currency)
        top.addSpacing(20)
        top.addWidget(QLabel("Duration in months"))
        top.addWidget(self.months)
        if record.get("Program Duration"):
            duration = plain_label("Program form · " + record["Program Duration"], "hint")
            duration.setToolTip(record["Program Duration"])
            duration.setMaximumHeight(48)
            top.addSpacing(14)
            top.addWidget(duration, 1)
        else:
            top.addStretch()
        outer.addLayout(top)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        grid = QGridLayout(body)
        grid.setContentsMargins(0, 4, 10, 4)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)
        self.amounts, self.periods, self.states = {}, {}, {}
        for col, title in enumerate(("ITEM", "AMOUNT", "PERIOD", "STATUS", "PROGRAM FORM")):
            grid.addWidget(plain_label(title, "statLabel"), 0, col)
        for row, (key, (label, _, source, currency)) in enumerate(LINES.items(), 1):
            line = plan[key]
            grid.addWidget(plain_label(label), row, 0)
            entry = self.amounts[key] = QLineEdit(line["amount"])
            entry.setAccessibleName(label)
            entry.setMinimumWidth(104)
            entry.setPlaceholderText("Required" if key in ("tuition", "living") else "0.00")
            entry.textChanged.connect(self.preview)
            grid.addWidget(entry, row, 1)
            if key == "fee":
                grid.addWidget(QLabel("Once"), row, 2)
            else:
                period = self.periods[key] = owner._combo(list(PERIODS))
                period.setAccessibleName(label + " period")
                period.setCurrentText(line["period"])
                period.currentIndexChanged.connect(self.preview)
                grid.addWidget(period, row, 2)
            if key == "fee" or key in AWARDS:
                status = self.states[key] = owner._combo(list(FEE_STATES if key == "fee" else AWARD_STATES))
                status.setAccessibleName(label + " status")
                status.setCurrentText(plan["fee_state"] if key == "fee" else line["state"])
                status.currentIndexChanged.connect(self.preview)
                grid.addWidget(status, row, 3)
            reference = " ".join(filter(None, (record.get(source), record.get(currency))))
            ref = plain_label(reference or "—", "hint")
            ref.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            ref.setToolTip(reference)
            grid.addWidget(ref, row, 4)
        grid.setColumnStretch(1, 2)
        grid.setColumnStretch(4, 3)
        grid.addWidget(plain_label(
            "Enter 0 for free tuition or housing. Other blank amounts count as zero. "
            "Enter each award once to avoid double counting.", "hint"), 7, 0, 1, 5)
        self.notes = QLineEdit(plan["notes"])
        self.notes.setPlaceholderText("Assumptions, exchange rate or funding conditions")
        self.notes.setAccessibleName("Budget notes")
        grid.addWidget(QLabel("Notes"), 8, 0)
        grid.addWidget(self.notes, 8, 1, 1, 4)
        grid.setRowStretch(9, 1)
        self.summary = plain_label("", "detailSubtitle")
        outer.addWidget(self.summary)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.save_button = buttons.addButton("Save budget", QDialogButtonBox.ButtonRole.AcceptRole)
        self.save_button.setObjectName("primaryButton")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)
        self.currency.textChanged.connect(self.preview)
        self.months.textChanged.connect(self.preview)
        self.preview()

    def values(self):
        duration = self.months.text().strip()
        months = int(duration) if duration.isdecimal() and len(duration) <= 3 else 0
        plan = {"currency": self.currency.text().strip().upper(), "months": months,
                "notes": self.notes.text().strip(), "fee_state": self.states["fee"].currentText()}
        for key, field in self.amounts.items():
            value = field.text().strip()
            if not value and key not in ("tuition", "living"):
                value = "0"
            plan[key] = {"amount": value, "period": self.periods[key].currentText() if key != "fee" else "Once"}
            if key in AWARDS:
                plan[key]["state"] = self.states[key].currentText()
        return plan

    def preview(self, *_):
        try:
            estimate = project(self.values())
        except ValueError as exc:
            self.summary.setText(str(exc))
            self.save_button.setEnabled(False)
            return
        self.save_button.setEnabled(True)
        self.summary.setText(
            f"Full program in {estimate.currency}    ·    Expenses {money(estimate.expenses)}    ·    "
            f"Confirmed {money(estimate.confirmed)}    ·    Net cost {money(estimate.required())}\n"
            f"Net cost if pending awards come through    {money(estimate.required(True))}.")

    def accept(self):
        if self.save_button.isEnabled():
            super().accept()


class Budgets(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.store = owner.store
        self.rows = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        tools = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search programs…")
        self.search.setClearButtonEnabled(True)
        self.currency = owner._combo([])
        self.currency.setAccessibleName("Currency filter")
        self.period = owner._combo(["Full program", "First year"])
        self.period.setAccessibleName("Budget period")
        self.pending = QCheckBox("Include pending")
        self.pending.setToolTip("Show a scenario where every pending award is granted")
        tools.addWidget(self.search, 2)
        tools.addWidget(self.currency)
        tools.addWidget(self.period)
        tools.addWidget(self.pending)
        self.export_button = button("Export CSV…", self.export, "secondaryButton")
        tools.addWidget(self.export_button)
        layout.addLayout(tools)

        self.table = owner._table(["PROGRAM", "MONTHS", "EXPENSES", "FUNDING", "NET COST", "FEE"])
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.horizontalHeader().setMinimumSectionSize(96)
        self.table.horizontalHeader().setMaximumSectionSize(10000)
        self.table.horizontalHeader().sectionResized.connect(self.resize_programs)
        self.table.itemSelectionChanged.connect(self.details)
        self.table.cellDoubleClicked.connect(self.edit)
        self.empty = plain_label("", "detailSubtitle")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.empty, 1)
        self.totals = plain_label("", "hint")
        layout.addWidget(self.totals)

        self.card = QFrame()
        self.card.setObjectName("panel")
        box = QVBoxLayout(self.card)
        box.setContentsMargins(16, 12, 16, 12)
        box.setSpacing(8)
        actions = QHBoxLayout()
        self.title = plain_label("", "sectionTitle")
        self.title.setMaximumHeight(50)
        actions.addWidget(self.title, 1)
        self.clear_button = button("Clear budget", self.clear)
        self.edit_button = button("Plan budget", self.edit, "primaryButton")
        actions.addWidget(self.clear_button)
        actions.addWidget(self.edit_button)
        box.addLayout(actions)
        self.breakdown = plain_label("", "detailSubtitle")
        box.addWidget(self.breakdown)
        self.coverage = QProgressBar()
        self.coverage.setAccessibleName("Funding coverage")
        self.coverage.setTextVisible(False)
        self.coverage.setFixedHeight(8)
        box.addWidget(self.coverage)
        self.insight = plain_label("", "hint")
        box.addWidget(self.insight)
        layout.addWidget(self.card)
        self.search.textChanged.connect(self.populate)
        self.period.currentIndexChanged.connect(self.populate)
        self.pending.toggled.connect(self.populate)
        self.currency.currentIndexChanged.connect(self.populate)

    def resize_programs(self, section, *_):
        if section == 0 and self.isVisible() and not self.table.signalsBlocked():
            self.table.resizeRowsToContents()

    def showEvent(self, event):
        super().showEvent(event)
        self.table.resizeRowsToContents()

    def refresh(self):
        current = self.currency.currentText()
        codes = sorted({plan["currency"] for r in self.store.records if (plan := read_budget(r))})
        self.currency.blockSignals(True)
        self.currency.clear()
        self.currency.addItems(["All currencies", *codes])
        self.currency.setCurrentText(current)
        self.currency.blockSignals(False)
        self.populate()

    def current(self):
        row = self.table.currentRow()
        if 0 <= row < len(self.rows):
            return self.rows[row]
        return None

    def populate(self, *_):
        selected = self.current()
        uid = selected[0].uid if selected else None
        terms = self.search.text().casefold().split()
        pending = self.pending.isChecked()
        items = []
        for record in self.store.records:
            title = "\n".join([record.get("University", ""), record.get("Program Name", "")])
            text = (title + " " + record.get("Country", "")).casefold()
            if not all(term in text for term in terms):
                continue
            plan = read_budget(record)
            if self.currency.currentIndex() > 0 and (not plan or plan["currency"] != self.currency.currentText()):
                continue
            estimate = project(plan, self.period.currentIndex() == 1) if plan else None
            items.append((record, plan, estimate))
        self.rows = sorted(items, key=lambda row: (
            row[2] is None, row[2].currency if row[2] else "", row[2].required(pending) if row[2] else ZERO,
            row[0]["University"].casefold()))
        display, fees = [], {}
        selected_row = 0
        for i, (record, plan, result) in enumerate(self.rows):
            if uid == record.uid:
                selected_row = i
            title = record["University"] + "\n" + record["Program Name"]
            values = [title, "", "", "", "Unplanned", ""]
            if result:
                code = result.currency
                funding = result.confirmed + (result.pending if pending else ZERO)
                values = [title, str(result.months), f"{code} {money(result.expenses)}",
                          f"{code} {money(funding)}", f"{code} {money(result.required(pending))}", plan["fee_state"]]
                if result.unpaid_fee:
                    fees[code] = fees.get(code, ZERO) + result.unpaid_fee
            display.append((values, None))
        self.table.blockSignals(True)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self.table.setCurrentCell(-1, -1)
        self.owner._fill_table(self.table, display)
        self.table.horizontalHeaderItem(3).setToolTip("Confirmed and pending awards" if pending else "Confirmed awards only")
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.resizeRowsToContents()
        if self.rows:
            self.table.setCurrentCell(selected_row, 0)
        self.table.blockSignals(False)
        self.table.setVisible(bool(self.rows))
        self.empty.setVisible(not self.rows)
        self.empty.setText("No matching programs. Clear the filters to see all budgets." if self.store.records
                           else "Add a program to start planning costs and funding.")
        planned = sum(bool(plan) for _, plan, _ in self.rows)
        self.export_button.setEnabled(bool(planned))
        summary = f"{planned} of {len(self.rows)} planned"
        if fees:
            summary += "    ·    Unpaid application fees    " + "   /   ".join(
                f"{code} {money(total)}" for code, total in fees.items())
        elif planned:
            summary += "    ·    No unpaid fees in these budgets"
        self.totals.setText(summary)
        self.details()

    def details(self):
        current = self.current()
        self.card.setVisible(bool(current))
        if not current:
            return
        record, plan, result = current
        title = "  ·  ".join(record[k] for k in ("University", "Program Name", "Country"))
        self.title.setText(title)
        self.title.setToolTip(title)
        self.clear_button.setVisible(bool(plan))
        self.edit_button.setText("Edit budget" if plan else "Plan budget")
        self.coverage.setVisible(bool(result and result.expenses))
        if not plan:
            self.breakdown.setText("Plan tuition, living costs, application fees and funding for this program.")
            self.insight.setText("Double-click a row to start. Only saved budgets count toward unpaid fees.")
            return
        totals = result.totals
        self.breakdown.setText(f"{result.currency}    ·    Tuition {money(totals['tuition'])}    ·    "
                               f"Living {money(totals['living'])}    ·    Fee {money(totals['fee'])}    ·    "
                               f"Other {money(totals['other'])}")
        pending = self.pending.isChecked()
        balance = result.balance(pending)
        parts = [f"Confirmed {money(result.confirmed)}", f"Pending {money(result.pending)}"]
        if result.expenses:
            ratio = min(100, int((result.expenses - balance) * 100 / result.expenses))
            self.coverage.setValue(ratio)
            parts.insert(0, f"{ratio}% covered")
        if balance < 0:
            parts.append(f"Surplus {money(-balance)}")
        else:
            parts.append(f"Net cost {money(balance)}")
        self.insight.setText("    ·    ".join(parts))

    def edit(self, *_):
        if self.current():
            self.edit_record(self.current()[0])

    def edit_record(self, record):
        dialog = BudgetEditor(self.owner, record)
        if dialog.exec():
            record[BUDGET] = serialize(dialog.values())
            self.owner._save_refresh("Budget updated")
        dialog.deleteLater()

    def clear(self):
        if not self.current():
            return
        record = self.current()[0]
        if QMessageBox.question(self, "Clear budget", "Remove this estimate? Your program details stay intact.",
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            record[BUDGET] = ""
            self.owner._save_refresh("Budget cleared")

    def export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export visible budgets", "university_budgets.csv",
                                              "CSV files (*.csv)")
        if not path:
            return
        pending = self.pending.isChecked()
        try:
            self.store.check_destination(Path(path))
            with open(path, "w", newline="", encoding="utf-8-sig") as stream:
                writer = csv.writer(stream)
                writer.writerow(["University", "Program Name", "Country", "View", "Months", "Currency",
                                 "Tuition", "Living costs", "Application fee", "Fee status", "Other expenses",
                                 "Expenses", "Confirmed", "Pending", "Include pending", "Net cost", "Surplus"])
                for record, plan, result in self.rows:
                    if not result:
                        continue
                    labels = [record[key] for key in ("University", "Program Name", "Country")]
                    labels = ["'" + x if x.lstrip().startswith(("=", "+", "-", "@")) else x for x in labels]
                    amounts = result.totals
                    writer.writerow([*labels, self.period.currentText(), result.months, result.currency,
                                     amounts["tuition"], amounts["living"], amounts["fee"], plan["fee_state"],
                                     amounts["other"], result.expenses, result.confirmed, result.pending,
                                     "Yes" if pending else "No", result.required(pending),
                                     max(ZERO, -result.balance(pending))])
            self.owner.statusBar().showMessage("Budget report exported", 5000)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Could not export budgets", str(exc))
