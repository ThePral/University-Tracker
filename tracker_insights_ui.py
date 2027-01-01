"""Filterable analysis and next actions for the current shortlist."""
import csv
from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QMessageBox,
    QSizePolicy, QTabWidget, QVBoxLayout, QWidget,
)

from tracker_decision import DEFAULT_WEIGHTS
from tracker_decision_ui import load_profile
from tracker_details import button, plain_label
from tracker_insights import BUCKETS, analyze, breakdown, finances, fraction, overview
from tracker_workspace import Bar


def program_label(record):
    return record.get("University", "") + "\n" + " · ".join(
        record.get(k, "") for k in ("Program Name", "Country"))


class Insights(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        filters = QHBoxLayout()
        self.filters = {}
        for key in ("Country", "Degree Level", "Intake"):
            combo = owner._combo([])
            combo.setAccessibleName(key)
            combo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            combo.currentIndexChanged.connect(self.calculate)
            self.filters[key] = combo
            filters.addWidget(combo, 1)
        filters.addWidget(button("Reset", self.reset))
        self.export_button = button("Export CSV…", self.export, "secondaryButton")
        filters.addWidget(self.export_button)
        layout.addLayout(filters)
        stats = QHBoxLayout()
        self.values = []
        for name, color in (("PROGRAMS", "blue"), ("SUBMITTED", "purple"),
                            ("OFFER RATE", "green"), ("DOCS READY", "orange")):
            frame = QFrame()
            frame.setObjectName("statCard")
            box = QVBoxLayout(frame)
            box.setContentsMargins(14, 8, 14, 8)
            box.setSpacing(1)
            box.addWidget(plain_label(name, "statLabel"))
            label = plain_label("—", "statValue_" + color)
            box.addWidget(label)
            stats.addWidget(frame, 1)
            self.values.append(label)
        layout.addLayout(stats)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        self.tables = []
        self.notes = []
        self.reflow = QTimer(self)
        self.reflow.setSingleShot(True)
        self.reflow.timeout.connect(self.resize_table)
        pages = [
            ("Outcomes", ["GROUP", "TOTAL", "SENT", "DECIDED", "OFFERS", "OFFER RATE", "DOCS READY"]),
            ("Workload", ["DUE", "OPEN ITEMS"]),
            ("Costs", ["CURRENCY", "BUDGETS", "MEDIAN NET COST", "COVERED", "UNPAID FEES"]),
            ("Recommendations", ["PRIORITY", "PROGRAM", "NEXT STEP", "WHY"]),
            ("Best matches", ["PROGRAM", "SCORE", "POINTS BY CRITERION"]),
        ]
        for index, (title, headers) in enumerate(pages):
            page = QWidget()
            self.tabs.addTab(page, title)
            box = QVBoxLayout(page)
            box.setContentsMargins(12, 12, 12, 12)
            heading = QHBoxLayout()
            note = plain_label("", "hint")
            self.notes.append(note)
            heading.addWidget(note, 1)
            if index == 0:
                self.group = owner._combo(["Country", "Degree Level", "Intake", "Application Status", "Priority"])
                self.group.setAccessibleName("Group outcomes by")
                self.group.currentIndexChanged.connect(self.group_rows)
                heading.addWidget(self.group)
            elif index == 1:
                heading.addWidget(button("Open calendar", owner.show_agenda))
            elif index == 2:
                heading.addWidget(button("Plan costs", lambda: owner.navigate("Budget")))
            elif index == 3:
                self.open_step = button("Open selected", self.act, "primaryButton")
                heading.addWidget(self.open_step)
            elif index == 4:
                self.compare = button("Compare top four", self.compare_matches, "primaryButton")
                heading.addWidget(self.compare)
            box.addLayout(heading)
            table = owner._table(headers)
            table.horizontalHeader().setMaximumSectionSize(10000)
            table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
            table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
            table.horizontalHeader().sectionResized.connect(self.schedule_resize)
            self.tables.append(table)
            box.addWidget(table, 1)
        self.tables[3].cellDoubleClicked.connect(self.act)
        self.tables[4].cellDoubleClicked.connect(self.open_match)
        self.tabs.currentChanged.connect(self.schedule_resize)
        self.footer = plain_label("", "hint")
        layout.addWidget(self.footer)

    def schedule_resize(self, *_):
        self.reflow.start(0)

    def resize_table(self):
        table = self.tables[self.tabs.currentIndex()]
        table.resizeRowsToContents()

    def showEvent(self, event):
        super().showEvent(event)
        self.schedule_resize()

    def reset(self):
        for combo in self.filters.values():
            combo.blockSignals(True)
            combo.setCurrentIndex(0)
            combo.blockSignals(False)
        self.calculate()

    def refresh(self):
        records = self.owner.store.records
        for (key, combo), label in zip(self.filters.items(), ("All countries", "All degrees", "All intakes")):
            previous = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            combo.addItem(label)
            for value in sorted({r.get(key, "") for r in records}, key=str.casefold):
                combo.addItem(value or "Unspecified", value)
            combo.setCurrentIndex(max(0, combo.findData(previous)))
            combo.blockSignals(False)
        self.calculate()

    def fill(self, page, rows, stretch, widths):
        table = self.tables[page]
        if page == 1:
            table.setRowCount(0)
        self.owner._fill_table(table, [(row, None) for row in rows])
        header = table.horizontalHeader()
        for i, width in enumerate(widths):
            if i != stretch:
                table.setColumnWidth(i, width)
        header.setSectionResizeMode(stretch, QHeaderView.ResizeMode.Stretch)
        table.resizeRowsToContents()
        if rows:
            table.selectRow(0)

    def group_rows(self, *_):
        self.groups = breakdown(self.selected, self.group.currentText())
        self.tables[0].horizontalHeaderItem(0).setText(self.group.currentText().upper())
        self.fill(0, self.groups, 0, [0, 76, 76, 90, 84, 110, 114])

    def calculate(self, *_):
        records = self.owner.store.records
        indices = {i for i, r in enumerate(records)
                   if all(not combo.currentIndex() or r.get(field, "") == combo.currentData()
                          for field, combo in self.filters.items())}
        self.selected = [records[i] for i in sorted(indices)]
        total, submitted, accepted, decided, ready, docs = overview(self.selected)
        for widget, value in zip(self.values, (str(total), str(submitted), fraction(accepted, decided),
                                               fraction(ready, docs))):
            widget.setText(value)
        self.notes[0].setText("Offer rate divides offers by all accepted and rejected decisions. "
                              "Select a grouping to explore the results." if total else
                              "No programs in this view. Reset the filters or add a program.")
        self.group_rows()
        settings = self.owner.preferences
        weights = {}
        for key, default in DEFAULT_WEIGHTS.items():
            try:
                weights[key] = max(0, min(100, int(settings.value("weights/" + key, default))))
            except (ValueError, TypeError):
                weights[key] = default
        workload, checks, self.advice, self.matches, skipped = analyze(
            records, indices, self.owner.events, self.owner.documents.docs, load_profile(settings), weights, date.today())
        self.workload = [[name, str(workload[name])] for name in BUCKETS]
        self.fill(1, self.workload, 1, [152, 0])
        total_open = sum(workload.values())
        peak = max(1, max(workload.values(), default=0))
        for i, name in enumerate(BUCKETS):
            self.tables[1].item(i, 1).setText("")
            label = f"{fraction(workload[name], total_open)} of open items" if total_open else ""
            bar = Bar(label, workload[name], workload[name] / peak,
                      "#D65D64" if i == 0 else "#377BE2", False)
            bar.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            bar.setCursor(Qt.CursorShape.ArrowCursor)
            bar.setAccessibleName(f"{name} · {workload[name]}")
            self.tables[1].setCellWidget(i, 1, bar)
        self.notes[1].setText(f"Open deadlines and tasks · {total_open} · "
                              "completed items, rejected and withdrawn programs excluded.")
        self.costs = finances(self.selected)
        self.fill(2, self.costs, 2, [112, 100, 0, 110, 154])
        self.notes[2].setText("Full program estimates by currency. Coverage uses confirmed awards capped at each "
                              "program’s expenses." if self.costs else "Save a budget to compare costs by currency.")
        self.actions = [[("Urgent", "Soon", "Plan", "Review")[a.urgency], program_label(records[a.index]),
                         a.action, a.reason] for a in self.advice]
        self.fill(3, self.actions, 3, [92, 206, 164, 0])
        self.notes[3].setText(f"Suggested actions · {len(self.actions)} ordered by urgency, date and priority."
                              if self.actions else "No suggested actions for this selection.")
        self.open_step.setEnabled(bool(self.actions))
        self.ranking = [[program_label(r), f"{score:.2f}" if score is not None else "—",
                         "   ·   ".join(f"{k} {v:.2f}" for k, v in points.items()) or "No shared criteria"]
                        for r, score, points in self.matches]
        self.fill(4, self.ranking, 2, [246, 92, 0])
        self.compare.setEnabled(len(self.matches) >= 2 and self.matches[0][1] is not None)
        self.compare.setText(f"Compare top {min(4, len(self.matches))}" if len(self.matches) >= 2 else "Compare matches")
        omitted = [f"{k} ({v.lower()})" for k, v in skipped.items() if v != "Off"]
        info = ("Open programs passing recorded checks, ranked using saved weights. "
                "Scores reflect your priorities." if self.matches else
                "No matches yet. Check your profile, admission requirements and deadlines in Eligibility.")
        self.notes[4].setText(info + (" Excluded — " + ", ".join(omitted) if omitted else ""))
        self.footer.setText(f"Offers  {accepted} / {decided} decided    ·    Documents ready  {ready} / {docs}"
                            f"    ·    {sum(s == 'Checks passed' for s in checks.values())} passing recorded checks")
        self.export_button.setEnabled(bool(total))

    def act(self, *_):
        row = self.tables[3].currentRow()
        if not 0 <= row < len(self.advice):
            return
        step = self.advice[row]
        record = self.owner.store.records[step.index]
        if step.destination == "Budget":
            self.owner.budgets.edit_record(record)
        elif step.destination == "Documents":
            self.owner.documents.open_program(record.uid)
        elif step.destination == "Eligibility":
            panel = self.owner.eligibility
            panel.search.clear()
            panel.filter.setCurrentIndex(0)
            for i in range(panel.programs.count()):
                if panel.programs.item(i).data(Qt.ItemDataRole.UserRole) == record.uid:
                    panel.programs.setCurrentRow(i)
                    break
            self.owner.navigate("Eligibility")
        elif step.event and step.event.key:
            self.owner.planner.open_editor(step.event)
        else:
            self.owner._edit_index(step.index)

    def open_match(self, row, _column):
        if row < len(self.matches):
            uid = self.matches[row][0].uid
            index = next(i for i, r in enumerate(self.owner.store.records) if r.uid == uid)
            self.owner._edit_index(index)

    def compare_matches(self):
        ids = {r.uid for r, _, _ in self.matches[:4]}
        self.owner.navigate("Compare")
        choices = self.owner.compare_list
        choices.blockSignals(True)
        for i in range(choices.count()):
            item = choices.item(i)
            item.setSelected(item.data(Qt.ItemDataRole.UserRole) in ids)
        choices.blockSignals(False)
        self.owner._compare_selection_changed()

    def export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export insights", "tracker_insights.csv", "CSV files (*.csv)")
        if not path:
            return
        try:
            self.owner.store.check_destination(Path(path))
            with open(path, "w", newline="", encoding="utf-8-sig") as stream:
                writer = csv.writer(stream)

                def write(row):
                    writer.writerow(["'" + v if v.lstrip().startswith(("=", "+", "-", "@")) else v for v in row])

                write(["University Tracker", date.today().isoformat(), *(c.currentText() for c in self.filters.values())])
                write([self.footer.text()])
                for i, rows in enumerate((self.groups, self.workload, self.costs, self.actions, self.ranking)):
                    table = self.tables[i]
                    write([])
                    write([self.tabs.tabText(i), self.notes[i].text()])
                    write([table.horizontalHeaderItem(j).text() for j in range(table.columnCount())])
                    for row in rows:
                        write(row)
            self.owner.statusBar().showMessage("Insights exported", 5000)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Export failed", str(exc))
