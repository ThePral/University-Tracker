"""Aggregate saved facts and generate explainable, local suggestions."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from statistics import median

from tracker_budget import project, read_budget
from tracker_decision import GAP, REVIEW, checks, rank, verdict
from tracker_details import checklist_items
from tracker_schedule import Event, PRIMARY, program_name

SUBMITTED = {"Applied", "Interview", "Accepted", "Rejected", "Waitlisted"}
CLOSED = {"Rejected", "Withdrawn"}
BUCKETS = ("Overdue", "Today", "1–7 days", "8–30 days", "31–60 days", "Later", "Undated")


def bucket(days):
    if days is None:
        return BUCKETS[-1]
    for label, end in zip(BUCKETS, (-1, 0, 7, 30, 60)):
        if days <= end:
            return label
    return BUCKETS[-2]


def fraction(part, total):
    return f"{part / total:.0%}" if total else "—"


def overview(records):
    states = Counter(r.get("Application Status") for r in records)
    submitted = sum(states[s] for s in SUBMITTED)
    accepted = states["Accepted"]
    decided = accepted + states["Rejected"]
    docs = [item for r in records for item in checklist_items(r.get("Document Checklist"))]
    ready = sum(item["ready"] for item in docs)
    return (len(records), submitted, accepted, decided, ready, len(docs))


def breakdown(records, field):
    groups = defaultdict(list)
    for record in records:
        groups[record.get(field) or "Unspecified"].append(record)
    rows = []
    for label, group in sorted(groups.items(), key=lambda pair: (-len(pair[1]), pair[0].casefold())):
        total, sent, accepted, decided, ready, docs = overview(group)
        rows.append([label, str(total), str(sent), str(decided), str(accepted),
                     fraction(accepted, decided), fraction(ready, docs)])
    return rows


def finances(records):
    groups = defaultdict(list)
    for record in records:
        plan = read_budget(record)
        if plan:
            groups[plan["currency"]].append(project(plan))
    rows = []
    for code, estimates in sorted(groups.items()):
        expenses = sum(p.expenses for p in estimates)
        covered = sum(min(p.confirmed, p.expenses) for p in estimates)
        rows.append([code, str(len(estimates)), f"{median(p.required() for p in estimates):,.2f}",
                     fraction(covered, expenses), f"{sum(p.unpaid_fee for p in estimates):,.2f}"])
    return rows


@dataclass(frozen=True)
class Advice:
    urgency: int
    index: int
    action: str
    reason: str
    destination: str
    event: Event | None = None
    days: int = 100000


def analyze(records, indices, events, documents, profile, weights, today):
    """Keep original row indices so a filtered suggestion opens the right record."""
    agenda = defaultdict(list)
    workload = Counter()
    expiring = defaultdict(list)
    advice = []
    candidates = []
    eligibility = {}
    for event in events:
        if event.index not in indices or event.done:
            continue
        stage = records[event.index].get("Application Status")
        if stage in CLOSED or (event.kind == PRIMARY and stage in SUBMITTED):
            continue
        days = (event.due - today).days if event.due else None
        workload[bucket(days)] += 1
        agenda[event.index].append((days, event))
    for doc in documents:
        if doc["expires"]:
            remaining = (date.fromisoformat(doc["expires"]) - today).days
            if remaining <= 30:
                for uid in {uid for uid, _ in doc["links"]}:
                    expiring[uid].append((remaining, doc))

    for i in sorted(indices):
        r = records[i]
        status = r.get("Application Status")
        results = checks(r, profile)
        eligibility[i] = verdict(results)
        if status in CLOSED:
            continue
        preparing = status not in SUBMITTED
        high = r.get("Priority") == "High" or r.get("Pinned") == "Yes"
        deadline = None
        for days, event in agenda[i]:
            if event.kind == PRIMARY:
                deadline = days
            if days is not None and days <= 14:
                unit = "day" if abs(days) == 1 else "days"
                timing = (f"{-days} {unit} overdue" if days < 0 else "Due today" if not days
                          else f"Due in {days} {unit}")
                action = "Review deadline" if event.kind == PRIMARY else event.title
                advice.append(Advice(0 if days <= 2 else 1, i, action,
                                     f"{timing} · {event.due:%d %b %Y}", "Calendar", event, days))
        for days, doc in expiring[r.uid]:
            verb = "Expired" if days < 0 else "Expires"
            advice.append(Advice(0 if days <= 2 else 1, i, "Renew " + doc["name"],
                                 f"{verb} {doc['expires']} · check the linked file", "Documents", days=days))
        if preparing:
            if deadline is None:
                reason = "Check the date format" if r.get("Application Deadline") else "No deadline recorded"
                advice.append(Advice(2 if high else 3, i, "Verify the deadline", reason, "Program"))
            incomplete = [t["title"] for t in checklist_items(r.get("Document Checklist")) if not t["ready"]]
            if incomplete:
                soon = deadline is not None and deadline <= 14
                advice.append(Advice(1 if soon else 2, i, "Prepare missing documents",
                                     f"{len(incomplete)} unchecked · {incomplete[0]}", "Program",
                                     days=deadline if deadline is not None else 100000))
            issues = [c for c in results if c.state in (GAP, REVIEW)]
            if issues:
                first = min(issues, key=lambda c: c.state != GAP)
                advice.append(Advice(1 if first.state == GAP else 3, i, "Check " + first.name,
                                     first.reason, "Eligibility"))
            if eligibility[i] == "Checks passed" and (deadline is None or deadline >= 0):
                candidates.append(i)
        if preparing or status == "Accepted":
            plan = read_budget(r)
            if plan is None:
                advice.append(Advice(2 if high or status == "Accepted" else 3, i,
                                     "Estimate net cost", "No budget saved for this program", "Budget"))
            else:
                estimate = project(plan)
                if estimate.pending and estimate.required():
                    advice.append(Advice(2, i, "Review pending funding",
                                         f"{estimate.currency} {estimate.required():,.2f} needed before pending awards",
                                         "Budget"))
    advice.sort(key=lambda a: (a.urgency, a.days, records[a.index].get("Priority") != "High",
                               program_name(records[a.index]).casefold()))
    ranked, skipped = rank([records[i] for i in candidates], weights) if candidates else ([], {})
    return workload, eligibility, advice, ranked, skipped
