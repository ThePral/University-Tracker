"""Conservative checks against saved requirements and transparent shortlist scoring."""
from dataclasses import dataclass
from decimal import Decimal
import re

from tracker_budget import project, read_budget
from tracker_details import checklist_items

MET = "Meets"
GAP = "Below"
REVIEW = "Review"
SKIP = "N/A"
TESTS = ("IELTS", "TOEFL", "GRE")
PROFILE = ("GPA", "GPA scale", *TESTS)
DEFAULT_WEIGHTS = {"Research fit": 30, "Net cost": 25, "Funding coverage": 20,
                   "Priority": 15, "Document readiness": 10}
NO_REQUIREMENT = {"not required", "waived", "none", "n/a", "optional"}


def number(value):
    if re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,4})?", value.strip()):
        return Decimal(value.strip())
    return None


def validate_profile(profile):
    for key in PROFILE:
        text = profile.get(key, "")
        if text and number(text) is None:
            raise ValueError(f"Enter a plain number for {key} or leave it blank.")
    gpa, scale = number(profile.get("GPA", "")), number(profile.get("GPA scale", ""))
    if gpa is not None or scale is not None:
        if gpa is None or scale is None or scale <= 0 or gpa > scale:
            raise ValueError("Enter both GPA and scale. GPA cannot exceed the scale.")
    if profile.get("IELTS") and number(profile["IELTS"]) > 9:
        raise ValueError("Enter IELTS on a scale of 0 to 9.")


@dataclass(frozen=True)
class Check:
    name: str
    state: str
    reason: str


def threshold(label, raw, score):
    """Only compare plain minimum scores. Preserve any qualifiers for manual review."""
    if raw.strip().casefold() in NO_REQUIREMENT:
        return Check(label, SKIP, raw)
    minimum = number(raw)
    if minimum is None or (label == "IELTS" and minimum > 9):
        return Check(label, REVIEW, raw or "No requirement recorded")
    if number(score) is None:
        return Check(label, REVIEW, f"Minimum {raw} · add your score")
    if label == "TOEFL" and (minimum <= 6) != (number(score) <= 6):
        return Check(label, REVIEW, f"Verify score scales · {score} vs {raw}")
    state = MET if number(score) >= minimum else GAP
    return Check(label, state, f"Your score {score} · minimum {raw}")


def checks(record, profile):
    gpa = record.get("Minimum GPA", "")
    scale = record.get("GPA Scale", "")
    result = threshold("GPA", gpa, profile.get("GPA", ""))
    if number(gpa) is not None:
        maximum = number(scale)
        if not maximum or number(gpa) > maximum or maximum != number(profile.get("GPA scale", "")):
            result = Check("GPA", REVIEW, f"Minimum {gpa} · check scale ({scale or 'missing'}) against your profile")
        else:
            result = Check("GPA", result.state, f"{result.reason} · scale {scale}")
    rows = [result]
    english = [name for name in ("IELTS", "TOEFL") if record.get(name + " Requirement", "").strip()]
    if not english:
        rows.append(Check("English", REVIEW, "No IELTS or TOEFL requirements recorded"))
    for name in [*english, "GRE"]:
        raw = record.get(name + " Requirement", "")
        rows.append(threshold(name, raw, profile.get(name, "")))
    if len(english) == 2:
        indices = [i for i, row in enumerate(rows) if row.name in english and row.state != SKIP]
        if len(indices) == 2:
            states = {rows[i].state for i in indices}
            for i in indices:
                row = rows[i]
                if profile.get("either") and MET in states:
                    if row.state != MET and number(record[row.name + " Requirement"]) is not None:
                        rows[i] = Check(row.name, SKIP, "Alternative score met")
                elif row.state == GAP and REVIEW in states:
                    rows[i] = Check(row.name, REVIEW, row.reason + " · verify the other option")
                elif row.state == GAP and MET in states:
                    rows[i] = Check(row.name, REVIEW, row.reason + " · verify accepted alternatives")
    if profile.get("international"):
        accepted = record.get("International Students Accepted?", "").strip().casefold()
        state = {"yes": MET, "no": GAP}.get(accepted, REVIEW)
        rows.append(Check("International applicants", state,
                          record.get("International Students Accepted?") or "Acceptance unknown"))
        if record.get("International Student Notes"):
            rows.append(Check("International notes", REVIEW, record["International Student Notes"]))
    for field in ("Other English Requirements", "Other Standardized Tests", "Bachelor's Prerequisites"):
        text = record.get(field, "").strip()
        if text and text.casefold() not in NO_REQUIREMENT:
            rows.append(Check(field, REVIEW, text))
    items = checklist_items(record.get("Prerequisite Checklist"))
    if items:
        incomplete = [item["title"] for item in items if not item["ready"]]
        rows.append(Check("Prerequisites", REVIEW if incomplete else MET,
                          ", ".join(incomplete) or "All prerequisite items checked"))
    return rows


def verdict(rows):
    if any(row.state == GAP for row in rows):
        return "Gap found"
    if any(row.state == REVIEW for row in rows) or not any(row.state == MET for row in rows):
        return "Needs review"
    return "Checks passed"


def ratings(record):
    plan = read_budget(record)
    estimate = project(plan) if plan else None
    tasks = checklist_items(record.get("Document Checklist"))
    return {
        "Research fit": {"Excellent": 100, "Very Good": 75, "Good": 50,
                         "Moderate": 25, "Poor": 0}.get(record.get("Research Fit")),
        "Net cost": estimate.required() if estimate else None,
        "Funding coverage": (min(100, float(estimate.confirmed * 100 / estimate.expenses))
                             if estimate and estimate.expenses else None),
        "Priority": {"High": 100, "Medium": 65, "Low": 30, "Backup": 0}.get(record.get("Priority")),
        "Document readiness": sum(t["ready"] for t in tasks) * 100 / len(tasks) if tasks else None,
    }


def rank(records, weights):
    """Share the same denominator across programs. Never assign zero to missing data."""
    scores = [ratings(record) for record in records]
    skipped = {}
    for key in DEFAULT_WEIGHTS:
        if not weights[key]:
            skipped[key] = "Off"
        elif any(row[key] is None for row in scores):
            skipped[key] = "Missing data"
    if "Net cost" not in skipped and scores:
        if len({read_budget(r)["currency"] for r in records}) != 1:
            skipped["Net cost"] = "Mixed currencies"
        else:
            costs = [row["Net cost"] for row in scores]
            low, high = min(costs), max(costs)
            for row in scores:
                row["Net cost"] = 100 if high == low else float(100 * (high - row["Net cost"]) / (high - low))
    total = sum(weights[key] for key in DEFAULT_WEIGHTS if key not in skipped)
    ranking = []
    for record, row in zip(records, scores):
        points = {key: row[key] * weights[key] / total for key in DEFAULT_WEIGHTS if key not in skipped}
        ranking.append((record, round(sum(points.values()), 2) if total else None, points))
    ranking.sort(key=lambda entry: -(entry[1] or 0))
    return ranking, skipped
