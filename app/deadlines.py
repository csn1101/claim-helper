"""Deadline and next-step logic for a rejected or partly paid health insurance claim.

Plain Python, no AI. Every number comes from config/escalation_rules.json, together with its source,
so the rules can be checked and updated without touching the code. Information only, not legal advice.

From the repo root:
    python -m app.deadlines rejected 2026-08-25
    python -m app.deadlines rejected 2026-08-25 --complaint 2026-09-01
    python -m app.deadlines rejected 2026-08-25 --complaint 2026-09-01 --reply rejected --reply-date 2026-09-10
"""
import json
import sys
from calendar import monthrange
from datetime import date, timedelta
from pathlib import Path

RULES_PATH = Path(__file__).resolve().parent.parent / "config" / "escalation_rules.json"

DISCLAIMER = (
    "This is general information, not legal advice. Dates are worked out from the rules in "
    "config/escalation_rules.json and assume each letter was received on the date given. "
    "Check them before relying on them, and act well before any deadline."
)

DECISIONS_THAT_CAN_BE_ESCALATED = ("rejected", "partially_settled")


# ---------- the rules file ----------


def load_rules(path: Path = RULES_PATH) -> dict:
    """Read the rules file into {rule id: rule}."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {rule["id"]: rule for rule in data["rules"]}


def stale_rules(rules: dict, today: date, max_age_days: int = 180) -> list[str]:
    """IDs of rules that were last checked more than max_age_days ago."""
    return [
        rule_id
        for rule_id, rule in rules.items()
        if (today - date.fromisoformat(rule["last_checked"])).days > max_age_days
    ]


# ---------- calendar arithmetic (always the cautious choice) ----------


def add_months(start: date, months: int) -> date:
    """Same day number N months later. If that day doesn't exist, the last day of the month (31 Jan + 1 month = 28 Feb)."""
    index = start.year * 12 + (start.month - 1) + months
    year, month = divmod(index, 12)
    month += 1
    return date(year, month, min(start.day, monthrange(year, month)[1]))


def add_years(start: date, years: int) -> date:
    """Same date N years later. 29 Feb becomes 28 Feb, which is the earlier date and so the cautious one."""
    return add_months(start, 12 * years)


# ---------- the plan ----------


def _step(step_id, title, status, opens=None, by=None, notes=None, rule_ids=()):
    return {
        "id": step_id,
        "title": title,
        "status": status,
        "opens": opens,
        "by": by,
        "notes": list(notes or []),
        "rules": list(rule_ids),
    }


def escalation_plan(
    decision: str | None,
    decision_date: date,
    amount_in_dispute_inr: int | None = None,
    complaint_date: date | None = None,
    insurer_reply: str | None = None,
    insurer_reply_date: date | None = None,
    today: date | None = None,
    rules: dict | None = None,
) -> dict:
    """Where the policyholder stands and what is due.

    decision: "rejected", "partially_settled", "closed_pending_documents" or None (from the extractor).
    decision_date: the date of the insurer's decision letter.
    amount_in_dispute_inr: the amount claimed minus the amount paid.
    complaint_date: when the written complaint reached the insurer (None if not sent yet).
    insurer_reply: None (no reply yet), "rejected" or "not_satisfied".
    insurer_reply_date: when that reply was received.
    """
    today = today or date.today()
    rules = rules or load_rules()
    if insurer_reply not in (None, "rejected", "not_satisfied"):
        raise ValueError("insurer_reply must be None, 'rejected' or 'not_satisfied'")
    if insurer_reply and (complaint_date is None or insurer_reply_date is None):
        raise ValueError("an insurer reply needs both the complaint date and the reply date")
    if complaint_date and complaint_date < decision_date:
        raise ValueError("the complaint to the insurer cannot be dated before the decision letter")
    if insurer_reply_date and insurer_reply_date < complaint_date:
        raise ValueError("the insurer's reply cannot be dated before the complaint")

    warnings = []
    old = stale_rules(rules, today)
    if old:
        warnings.append("These rules were last checked more than 180 days ago, so check them again: " + ", ".join(old))

    plan = {"applies": False, "summary": "", "steps": [], "warnings": warnings, "disclaimer": DISCLAIMER}

    if decision == "closed_pending_documents":
        plan["summary"] = (
            "This letter is not a decision on the merits. The claim was closed because documents are missing."
        )
        plan["steps"] = [
            _step(
                "send_documents",
                "Send the missing documents",
                "to_do",
                notes=["Use the period stated in the letter. The claim can then be reopened."],
            )
        ]
        return plan
    if decision not in DECISIONS_THAT_CAN_BE_ESCALATED:
        plan["summary"] = "The letter states no decision, so no escalation deadlines apply yet."
        plan["steps"] = [
            _step("reply_to_insurer", "Answer any request in the letter", "to_do", notes=["Check what the letter asks for."])
        ]
        return plan

    plan["applies"] = True
    reply_months = rules["insurer_reply_window_months"]["value"]
    ombudsman_years = rules["ombudsman_filing_window_years"]["value"]
    consumer_years = rules["consumer_limitation_years"]["value"]
    resolution_days = rules["insurer_resolution_days"]["value"]
    limit = rules["ombudsman_amount_limit_inr"]["value"]

    # 1. Written complaint to the insurer
    if complaint_date is None:
        plan["steps"].append(
            _step(
                "complaint_to_insurer",
                "Write to the insurer's grievance officer",
                "to_do",
                notes=[
                    "The Ombudsman can only be approached after a written complaint to the insurer.",
                    "No fixed deadline for this step was found, but the later deadlines run from these dates, so do it soon.",
                ],
                rule_ids=["insurer_reply_window_months"],
            )
        )
    else:
        plan["steps"].append(_step("complaint_to_insurer", "Write to the insurer's grievance officer", "done", opens=complaint_date))

    # 2. The insurer's reply
    if complaint_date is not None:
        expected = complaint_date + timedelta(days=resolution_days)
        if insurer_reply:
            status = "done"
        else:
            status = "overdue" if today > expected else "waiting"
        plan["steps"].append(
            _step(
                "insurer_reply",
                "Insurer's reply to your complaint",
                status,
                by=expected,
                notes=[f"IRDAI's circular expects a final reply within {resolution_days} days (checked in secondary sources only)."],
                rule_ids=["insurer_resolution_days"],
            )
        )

    # 3. The Insurance Ombudsman
    ombudsman_notes = [
        "The complaint is free and made in writing. It must concern the same dispute, and the same dispute must not already be before a court or a consumer commission.",
    ]
    ombudsman_rules = ["ombudsman_filing_window_years", "insurer_reply_window_months", "ombudsman_amount_limit_inr", "one_forum_at_a_time"]
    if amount_in_dispute_inr is not None and amount_in_dispute_inr > limit:
        warnings.append(
            f"The amount in dispute (Rs {amount_in_dispute_inr:,}) is above the Ombudsman's limit of Rs {limit:,}. "
            "A consumer commission may be the right forum. Ask a lawyer."
        )
    if complaint_date is None:
        plan["steps"].append(
            _step(
                "ombudsman",
                "Insurance Ombudsman",
                "waiting",
                notes=["Not possible yet: complain to the insurer in writing first."] + ombudsman_notes,
                rule_ids=ombudsman_rules,
            )
        )
    else:
        if insurer_reply:
            opens = insurer_reply_date
            ombudsman_notes.insert(0, "The one-year clock runs from the date the insurer's reply was received.")
        else:
            opens = add_months(complaint_date, reply_months)
            ombudsman_notes.insert(0, "The insurer has not replied, so the route opens after one month, and the one-year clock starts then.")
        by = add_years(opens, ombudsman_years)
        if today < opens:
            status = "waiting"
        elif today <= by:
            status = "available"
        else:
            status = "overdue"
            ombudsman_notes.append(
                "The Rules mention condonation of delay, but do not rely on it. Ask the Ombudsman's office, or a lawyer."
            )
        plan["steps"].append(
            _step("ombudsman", "Insurance Ombudsman", status, opens=opens, by=by, notes=ombudsman_notes, rule_ids=ombudsman_rules)
        )

    # 4. Consumer Commission
    consumer_by = add_years(decision_date, consumer_years)
    plan["steps"].append(
        _step(
            "consumer_commission",
            "Consumer Commission (court route)",
            "overdue" if today > consumer_by else "available",
            opens=decision_date,
            by=consumer_by,
            notes=[
                f"The limit is {consumer_years} years from the cause of action. The date of the decision letter is used, which is the cautious choice.",
                "Which commission hears the case depends on the value of the premium paid, not on the amount claimed. Ask a lawyer.",
            ],
            rule_ids=["consumer_limitation_years", "consumer_forum_thresholds_inr"],
        )
    )

    # 5. IRDAI's Bima Bharosa
    plan["steps"].append(
        _step(
            "bima_bharosa",
            "Complaint to IRDAI through the Bima Bharosa portal",
            "info",
            notes=["Available if the insurer does not resolve the complaint. No fixed deadline was found in the sources checked."],
        )
    )

    if complaint_date is None:
        plan["summary"] = (
            "The decision can be challenged. Start with a written complaint to the insurer, because the Ombudsman "
            "deadline only starts counting after that. The outer limit found is " + consumer_by.isoformat()
            + " (Consumer Commission)."
        )
    else:
        earliest = [s["by"] for s in plan["steps"] if s["by"] and s["status"] in ("available", "waiting")]
        plan["summary"] = (
            "The decision can be challenged. The earliest deadline found is " + min(earliest).isoformat() + "."
            if earliest
            else "The decision can be challenged, but the deadlines found have passed or are not yet known."
        )
    return plan


# ---------- command line ----------


def _print_plan(plan: dict) -> None:
    print(f"\n{plan['summary']}\n")
    for step in plan["steps"]:
        dates = []
        if step["opens"]:
            dates.append(f"from {step['opens']}")
        if step["by"]:
            dates.append(f"by {step['by']}")
        print(f"[{step['status'].upper():<9}] {step['title']}" + (f"  ({', '.join(dates)})" if dates else ""))
        for note in step["notes"]:
            print(f"             - {note}")
    for warning in plan["warnings"]:
        print(f"\nWARNING: {warning}")
    print(f"\n{plan['disclaimer']}")


def main(args: list[str] | None = None) -> None:
    args = sys.argv[1:] if args is None else args
    if len(args) < 2:
        print(__doc__)
        return

    def option(name):
        return args[args.index(name) + 1] if name in args else None

    day = lambda text: date.fromisoformat(text) if text else None
    plan = escalation_plan(
        decision=args[0] if args[0] != "none" else None,
        decision_date=date.fromisoformat(args[1]),
        amount_in_dispute_inr=int(option("--amount")) if option("--amount") else None,
        complaint_date=day(option("--complaint")),
        insurer_reply=option("--reply"),
        insurer_reply_date=day(option("--reply-date")),
        today=day(option("--today")),
    )
    _print_plan(plan)


if __name__ == "__main__":
    main()