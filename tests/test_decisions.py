"""Decision tools, v1.4 upgrade compatibility, and isolated Qt workflows."""
import csv
from decimal import Decimal
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEvent, QSettings, QTimer
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

import university_tracker_qt as tracker
from tracker_budget import BUDGET, draft, project, read_budget, serialize
from tracker_budget_ui import BudgetEditor
from tracker_decision import DEFAULT_WEIGHTS, checks, rank, validate_profile, verdict
from tracker_decision_ui import ProfileEditor, WeightedComparison, load_profile


def program(name="Padua"):
    record = dict.fromkeys(tracker.HEADERS, "")
    record.update({"University": name, "Program Name": "Physics", "Country": "Italy",
                   "Minimum GPA": "3.25", "GPA Scale": "4", "IELTS Requirement": "6.5",
                   "GRE Requirement": "Optional", "Research Fit": "Excellent", "Priority": "High",
                   "Document Checklist": '[{"title":"CV","ready":true,"notes":""}]',
                   "Tuition Fee": "12000", "Tuition Currency": "EUR",
                   "Estimated Living Cost": "800", "Living Cost Currency": "EUR"})
    return record


def plan():
    result = draft(program())
    result["months"] = 18
    result["grant"]["amount"] = "3000"
    result["stipend"].update(amount="500", state="Confirmed")
    result["other"]["amount"] = "600"
    result["fee"]["amount"] = "50.25"
    return result


class Decisions(unittest.TestCase):
    def test_monthly_annual_once_and_scenarios(self):
        p = plan()
        full, year = project(p), project(p, True)
        self.assertEqual(full.expenses, Decimal("33050.25"))
        self.assertEqual(year.expenses, Decimal("22250.25"))
        self.assertEqual(full.confirmed, 9000)
        self.assertEqual(year.confirmed, 6000)
        self.assertEqual(full.required(), Decimal("24050.25"))
        self.assertEqual(full.required(True), Decimal("21050.25"))
        self.assertEqual(year.pending, 3000)
        p["months"] = 6
        self.assertEqual(project(p, True), project(p))
        p["tuition"]["amount"] = "20.01"
        self.assertEqual(project(p).totals["tuition"], Decimal("10.01"))

    def test_fee_states_and_surplus(self):
        p = plan()
        self.assertEqual(project(p).unpaid_fee, Decimal("50.25"))
        p["fee_state"] = "Paid"
        self.assertEqual(project(p).unpaid_fee, 0)
        self.assertEqual(project(p).expenses, Decimal("33050.25"))
        p["fee_state"] = "Waived"
        self.assertEqual(project(p).expenses, 33000)
        p["grant"].update(amount="50000", state="Confirmed")
        self.assertLess(project(p).balance(), 0)
        self.assertEqual(project(p).required(), 0)

    def test_draft_rejects_ambiguous_and_mixed_amounts(self):
        r = program()
        r["Tuition Fee"] = "1,500 to 3,000"
        self.assertEqual(draft(r)["tuition"]["amount"], "")
        r["Tuition Currency"] = "USD"
        self.assertEqual(draft(r)["currency"], "")
        self.assertEqual(draft(r)["living"]["amount"], "")
        for invalid in ("1,000", "1.999", "-1", "NaN", "Infinity", "1e3", "", None):
            p = plan()
            p["fee"]["amount"] = invalid
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                serialize(p)
        for key, value in (("currency", "€"), ("months", True), ("months", 0), ("fee_state", "due")):
            with self.assertRaises(ValueError):
                read_budget({BUDGET: json.dumps({**plan(), key: value})})

    def test_threshold_and_scale_ambiguity(self):
        profile = {"GPA": "3.25", "GPA scale": "4.0", "IELTS": "6.5"}
        self.assertEqual(verdict(checks(program(), profile)), "Checks passed")
        self.assertEqual(verdict(checks(program(), {})), "Needs review")
        self.assertEqual(verdict(checks(program(), dict(profile, GPA="3.24"))), "Gap found")
        for key, value in (("GPA Scale", "20"), ("Minimum GPA", "3.1/4"),
                           ("IELTS Requirement", "6.5 with 6 in writing"), ("GRE Requirement", "")):
            r = program()
            r[key] = value
            self.assertEqual(verdict(checks(r, profile)), "Needs review")
        for invalid in ({"GPA": "5", "GPA scale": "4"}, {"IELTS": "12"}, {"TOEFL": "-1"}):
            with self.assertRaises(ValueError):
                validate_profile(invalid)

    def test_english_alternatives_and_international_applicants(self):
        profile = {"GPA": "3.7", "GPA scale": "4", "TOEFL": "105"}
        r = program()
        r["TOEFL Requirement"] = "100"
        self.assertEqual(verdict(checks(r, profile)), "Needs review")
        profile["either"] = True
        self.assertEqual(verdict(checks(r, profile)), "Checks passed")
        profile["international"] = True
        r["International Students Accepted?"] = "No"
        self.assertEqual(verdict(checks(r, profile)), "Gap found")
        r["International Students Accepted?"] = "Yes"
        r["Bachelor's Prerequisites"] = "Two years of lab work"
        self.assertEqual(verdict(checks(r, profile)), "Needs review")

    def test_cost_rank_normalization_ties_and_missing_data(self):
        a, b = program(), program("Bonn")
        a[BUDGET] = b[BUDGET] = serialize(plan())
        tied, skipped = rank([a, b], DEFAULT_WEIGHTS)
        self.assertEqual(skipped, {})
        self.assertEqual(tied[0][1], tied[1][1])
        p = plan()
        p["tuition"]["amount"] = "0"
        b[BUDGET] = serialize(p)
        weights = dict.fromkeys(DEFAULT_WEIGHTS, 0)
        weights["Net cost"] = 40
        scores, _ = rank([a, b], weights)
        self.assertIs(scores[0][0], b)
        self.assertEqual([row[1] for row in scores], [100, 0])
        p["currency"] = "USD"
        b[BUDGET] = serialize(p)
        scores, skipped = rank([a, b], weights)
        self.assertEqual(skipped["Net cost"], "Mixed currencies")
        self.assertIsNone(scores[0][1])
        b["Research Fit"] = "Unknown"
        b["Priority"] = "Backup"
        weights.update({"Priority": 10, "Research fit": 40})
        scores, skipped = rank([a, b], weights)
        self.assertEqual(skipped["Research fit"], "Missing data")
        self.assertEqual(scores[0][2], {"Priority": 100})

    def test_no_budget_and_no_checklist_never_count_as_zero(self):
        a, b = program(), program("Bonn")
        b["Document Checklist"] = ""
        scores, skipped = rank([a, b], DEFAULT_WEIGHTS)
        self.assertEqual(set(skipped), {"Funding coverage", "Document readiness", "Net cost"})
        self.assertEqual([row[1] for row in scores], [100, 100])


class Workflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.object(tracker, "data_root", return_value=self.root))
        self.settings = QSettings(str(self.root / "user.ini"), QSettings.Format.IniFormat)
        self.enterContext(patch.object(tracker, "QSettings", return_value=self.settings))
        self.store = tracker.UniversityStore()
        legacy = program()
        legacy.pop(BUDGET)
        self.store.records = [legacy, program("Bonn")]
        self.store.save()

    def window(self):
        w = tracker.TrackerWindow()
        w.resize(1100, 680)
        w.show()
        self.app.processEvents()

        def cleanup():
            w.close()
            w.deleteLater()
            self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)

        self.addCleanup(cleanup)
        return w

    def test_existing_document_links_survive_upgrade_backup_and_bin(self):
        s = self.store
        f = self.root / "file.txt"
        f.write_text("attachment")
        doc = s.attach([f], s.records[0].uid)[0]
        s.load()
        self.assertIsNone(read_budget(s.records[0]))
        s.records[0][BUDGET] = serialize(plan())
        s.save()
        workbook = self.root / "export.xlsx"
        s.export_excel(workbook)
        rows, _ = s.read_excel(workbook)
        self.assertEqual(read_budget(rows[0]), plan())
        s.discard({0})
        s.save()
        backup = self.root / "backup.sqlite3"
        s.backup(backup)
        s.delete_document(doc)
        s.restore(backup)
        s.recover({0})
        s.save()
        self.assertEqual(s.documents()[0]["links"], [(s.records[-1].uid, "")])
        self.assertEqual(read_budget(s.records[-1]), plan())

    def test_edit_cancel_failed_save_and_clear(self):
        w = self.window()
        w.navigate("Budget")
        view = w.budgets
        view.search.setText("Padua")
        dialog = BudgetEditor(w, view.current()[0])
        dialog.months.setText("0")
        self.assertFalse(dialog.save_button.isEnabled())
        dialog.reject()
        self.assertIsNone(read_budget(w.store.records[0]))

        def edit():
            editor = self.app.activeModalWidget()
            editor.months.setText("18")
            editor.amounts["fee"].setText("50.25")
            editor.accept()

        QTimer.singleShot(10, edit)
        view.edit()
        self.assertEqual(view.current()[2].expenses, Decimal("32450.25"))
        self.assertIn("EUR 50.25", view.totals.text())
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            with patch.object(w.store, "snapshot", side_effect=PermissionError), \
                    patch.object(QMessageBox, "critical") as error:
                view.clear()
                error.assert_called_once()
            self.assertEqual(view.current()[2].months, 18)
            view.clear()
        self.assertIsNone(read_budget(tracker.UniversityStore().records[0]))
        self.assertEqual(w.store.records[0]["Tuition Fee"], "12000")

    def test_filters_and_report_follow_selected_scenario(self):
        self.store.records[0][BUDGET] = serialize(plan())
        self.store.records[1][BUDGET] = serialize(dict(plan(), currency="CAD"))
        self.store.save()
        w = self.window()
        w.navigate("Budget")
        view = w.budgets
        self.assertIn("CAD 50.25", view.totals.text())
        self.assertIn("EUR 50.25", view.totals.text())
        view.currency.setCurrentText("EUR")
        view.period.setCurrentIndex(1)
        view.pending.click()
        self.assertEqual(view.table.rowCount(), 1)
        self.assertEqual(view.table.item(0, 4).text(), "EUR 13,250.25")
        target = self.root / "report.csv"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(target), "")):
            view.export()
        with target.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["Net cost"], "13250.25")
        self.assertEqual(rows[0]["Months"], "12")
        self.assertEqual(rows[0]["Include pending"], "Yes")

    def test_profile_comparison_weights_and_program_rename(self):
        w = self.window()
        w.navigate("Eligibility")
        dialog = ProfileEditor(w)
        for key, value in (("GPA", "3.6"), ("GPA scale", "4"), ("IELTS", "7.5")):
            dialog.fields[key].setText(value)
        dialog.accept()
        w.eligibility.refresh()
        self.assertEqual(load_profile(self.settings)["GPA"], "3.6")
        self.assertEqual(w.eligibility.result.text(), "Checks passed")
        w.eligibility.filter.setCurrentText("Gap found")
        self.assertEqual(w.eligibility.programs.count(), 0)
        w.navigate("Compare")
        for index in range(2):
            w.compare_list.item(index).setSelected(True)
        self.assertTrue(w.weighted_button.isEnabled())
        scores = WeightedComparison(w, w.comparison_records())
        for field in scores.weights.values():
            field.setText("0")
        self.assertFalse(scores.save_button.isEnabled())
        scores.weights["Priority"].setText("25")
        self.assertEqual(scores.table.item(0, 1).text(), "100.00")
        scores.accept()
        self.assertEqual(self.settings.value("weights/Priority"), 25)
        first = dict(w.store.records[0], University="Renamed")
        w._replace_record(0, first)
        self.assertEqual(len(w.comparison_records()), 2)
        self.assertIn("Renamed", w.comparison_table.horizontalHeaderItem(1).text())
        self.assertEqual(w.comparison_table.item(tracker.COMPARE_FIELDS.index("Eligibility checks"), 1).text(),
                         "Checks passed")
        w.compare_list.clearSelection()
        self.assertIsNone(w.comparison_table.item(tracker.COMPARE_FIELDS.index("Eligibility checks"), 1))
        self.assertFalse(w.weighted_button.isEnabled())

    def test_program_csv_round_trip_and_invalid_import(self):
        w = self.window()
        w.store.records[0][BUDGET] = serialize(plan())
        w._save_refresh("Test")
        target = self.root / "programs.csv"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(target), "")):
            w.export_csv()
        w.store.records[0][BUDGET] = ""
        w._save_refresh("Clear")
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(target), "")), \
                patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes), \
                patch.object(QMessageBox, "information"):
            w.import_csv()
            self.assertEqual(read_budget(w.store.records[0]), plan())
            target.write_text("University,Program Name,Country,Budget Plan\nPadua,Physics,Italy,broken\n")
            with patch.object(QMessageBox, "critical") as error:
                w.import_csv()
                error.assert_called_once()
            self.assertEqual(read_budget(tracker.UniversityStore().records[0]), plan())
