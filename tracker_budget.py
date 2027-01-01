"""Offline projections in a single user-selected currency per program."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
import json
import re

BUDGET = "Budget Plan"
PERIODS = ("Once", "Monthly", "Annual")
FEE_STATES = ("Unpaid", "Paid", "Waived")
AWARD_STATES = ("Confirmed", "Pending")
# Display label, default period, source field and currency field in the program form.
LINES = {
    "tuition": ("Tuition", "Annual", "Tuition Fee", "Tuition Currency"),
    "living": ("Living costs", "Monthly", "Estimated Living Cost", "Living Cost Currency"),
    "fee": ("Application fee", "Once", "Application Fee", "Application Fee Currency"),
    "other": ("Other expenses", "Once", "", ""),
    "grant": ("Scholarship", "Once", "Funding Amount", "Funding Currency"),
    "stipend": ("Stipend", "Monthly", "Monthly / Annual Stipend", "Stipend Currency"),
}
AWARDS = ("grant", "stipend")
CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def amount(text):
    """Require explicit decimal amounts. Reject ranges and ambiguous grouping."""
    if not isinstance(text, str) or not re.fullmatch(r"[0-9]{1,15}(?:\.[0-9]{1,2})?", text):
        raise ValueError("Enter up to 15 digits and two decimal places, for example 1250.50.")
    return Decimal(text).quantize(CENT)


def draft(record):
    """Only suggest plain amounts with a matching, explicit currency. Never auto-save them."""
    codes = {record.get(currency, "").strip().upper() for _, _, field, currency in LINES.values()
             if field and record.get(field) and record.get(currency)}
    code = next(iter(codes)) if len(codes) == 1 else ""
    if not re.fullmatch("[A-Z]{3}", code):
        code = ""
    plan = {"currency": code, "months": 12, "notes": "", "fee_state": FEE_STATES[0]}
    for key, (_, period, field, currency) in LINES.items():
        value = ""
        if code and field and record.get(currency, "").strip().upper() == code:
            raw = record.get(field, "").strip()
            try:
                amount(raw)
                value = raw
            except ValueError:
                pass
        plan[key] = {"amount": value, "period": period}
        if key in AWARDS:
            plan[key]["state"] = "Pending"
    return plan


def validate(plan):
    if not isinstance(plan, dict) or set(plan) != {"currency", "months", "fee_state", "notes", *LINES}:
        raise ValueError("Invalid budget fields.")
    if not isinstance(plan["currency"], str) or not re.fullmatch("[A-Z]{3}", plan["currency"]):
        raise ValueError("Enter a three-letter currency code such as EUR.")
    if type(plan["months"]) is not int or not 1 <= plan["months"] <= 120:
        raise ValueError("Choose a duration between 1 and 120 months.")
    if not isinstance(plan["notes"], str) or plan["fee_state"] not in FEE_STATES:
        raise ValueError("Invalid notes or fee status.")
    for key, (label, *_) in LINES.items():
        line = plan[key]
        fields = {"amount", "period", "state"} if key in AWARDS else {"amount", "period"}
        if not isinstance(line, dict) or set(line) != fields or line["period"] not in PERIODS:
            raise ValueError(f"Invalid {label.lower()} entry.")
        if key == "fee" and line["period"] != "Once":
            raise ValueError("The application fee must be a one-time amount.")
        if key in AWARDS and line["state"] not in AWARD_STATES:
            raise ValueError("Choose Confirmed or Pending for each award.")
        try:
            amount(line["amount"])
        except ValueError as exc:
            raise ValueError(f"{label} — {exc}") from exc


def read_budget(record):
    raw = record.get(BUDGET, "")
    if not raw:
        return None
    try:
        plan = json.loads(raw)
        validate(plan)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"Invalid budget for {record.get('University', 'program')}. {exc}") from exc
    return plan


def serialize(plan):
    validate(plan)
    return json.dumps(plan, ensure_ascii=False, separators=(",", ":"))


@dataclass(frozen=True)
class Projection:
    currency: str
    months: int
    totals: dict[str, Decimal]
    expenses: Decimal
    confirmed: Decimal
    pending: Decimal
    unpaid_fee: Decimal

    def balance(self, include_pending=False):
        return self.expenses - self.confirmed - (self.pending if include_pending else ZERO)

    def required(self, include_pending=False):
        return max(ZERO, self.balance(include_pending))


def project(plan, first_year=False):
    """Prorate annual estimates. Round each line once, then sum the displayed amounts."""
    validate(plan)
    months = min(plan["months"], 12) if first_year else plan["months"]
    totals = {}
    for key in LINES:
        line = plan[key]
        value = amount(line["amount"])
        if line["period"] == "Monthly":
            value *= months
        elif line["period"] == "Annual":
            value = value * months / 12
        totals[key] = value.quantize(CENT, rounding=ROUND_HALF_UP)
    if plan["fee_state"] == "Waived":
        totals["fee"] = ZERO
    costs = sum(totals[k] for k in LINES if k not in AWARDS)
    confirmed, pending = (sum((totals[k] for k in AWARDS if plan[k]["state"] == state), ZERO)
                          for state in AWARD_STATES)
    unpaid = totals["fee"] if plan["fee_state"] == "Unpaid" else ZERO
    return Projection(plan["currency"], months, totals, costs, confirmed, pending, unpaid)


def comparison(record):
    plan = read_budget(record)
    if not plan:
        return {}
    result = project(plan)
    return {
        "Budget period": f"{result.months} months",
        "Estimated expenses": f"{result.currency} {result.expenses:,.2f}",
        "Confirmed funding": f"{result.currency} {result.confirmed:,.2f}",
        "Net cost": f"{result.currency} {result.required():,.2f}",
    }
