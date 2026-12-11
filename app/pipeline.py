"""The backend core: one function that turns a letter's text into one structured result.

    text -> rules extractor + AI extractor -> cross-check -> what the decision means -> deadline plan

Principles:
  * A value is shown as certain only when the rules and the AI agree (see app/combine.py),
    or when the person has confirmed it.
  * The deadline plan is "ready" only when the decision and the letter date are certain.
    If they come from the AI alone it is "provisional". If they are unknown or in conflict it is "blocked",
    and the person is asked to confirm them. The plan is never worked out from a guess.
  * No AI decides a date or a deadline. The AI only reads the letter.

Command line (calls Amazon Bedrock once):
    python -m app.pipeline sample_letters/letter_01_pre_existing.txt --today 2026-04-10
"""
import json
import sys
from datetime import date
from pathlib import Path
from typing import Callable

from app.combine import combine
from app.crosscheck import POLICIES
from app.deadlines import escalation_plan
from app.evaluate import FIELDS
from app.extract import extract_fields

DECISION_TEXT = {
    "rejected": "The insurer has refused to pay this claim.",
    "partially_settled": "The insurer has paid only part of this claim.",
    "closed_pending_documents": (
        "The insurer has closed the claim because documents are missing. This is not a decision on the merits."
    ),
    None: "The letter does not state a decision.",
}


def _as_date(value) -> date | None:
    if value is None or isinstance(value, date):
        return value
    return date.fromisoformat(value)


def to_jsonable(value):
    """Turn dates into ISO strings so the result can be sent as JSON (for example from a Lambda function)."""
    if isinstance(value, dict):
        return {key: to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_jsonable(item) for item in value]
    if isinstance(value, date):
        return value.isoformat()
    return value


def _apply_confirmations(fields: dict, confirmed: dict) -> None:
    unknown = set(confirmed) - set(FIELDS)
    if unknown:
        raise ValueError(f"cannot confirm unknown fields: {sorted(unknown)}")
    for field, value in confirmed.items():
        fields[field] = {
            **fields[field],
            "value": value,
            "status": "confirmed",
            "status_before_confirmation": fields[field]["status"],
            "needs_review": False,
            "confirmed_by_user": True,
        }


def analyse_letter(
    text: str,
    ai_extractor: Callable[[str], dict],
    *,
    policy: str = "balanced",
    confirmed: dict | None = None,
    complaint_date=None,
    insurer_reply: str | None = None,
    insurer_reply_date=None,
    today: date | None = None,
    rules_extractor: Callable[[str], dict] = extract_fields,
    escalation_rules: dict | None = None,
    scan_quality: str | None = None,
) -> dict:
    """Analyse one letter.

    scan_quality: "good", "fair" or "poor" when the text came from a photo or scan (see app/ocr.py).
        Anything but "good" means the text may contain reading mistakes, so a plan is never called "ready".

    confirmed: values the person has checked and confirmed, for example {"letter_date": "2026-08-25"}.
    complaint_date, insurer_reply, insurer_reply_date: what has happened since the letter (see app/deadlines.py).
    """
    if policy not in POLICIES:
        raise ValueError(f"policy must be one of {sorted(POLICIES)}")

    merged = combine(rules_extractor(text), ai_extractor(text), **POLICIES[policy])
    fields = {name: {**info, "confirmed_by_user": False} for name, info in merged.items()}
    _apply_confirmations(fields, confirmed or {})
    review = [name for name, info in fields.items() if info["needs_review"]]

    decision = fields["decision"]["value"]
    letter_date = _as_date(fields["letter_date"]["value"])
    result = {
        "fields": fields,
        "needs_review": review,
        "decision_summary": DECISION_TEXT.get(decision, DECISION_TEXT[None]),
        "clause_cited": fields["clause_cited"]["value"],
        "plan": None,
        "plan_status": "blocked",
        "blocked_reason": None,
        "notes": [],
        "scan_quality": scan_quality,
    }

    # The plan needs the letter date, and needs to know whether there is a decision.
    if letter_date is None:
        candidates = [v for v in (fields["letter_date"]["rules"], fields["letter_date"]["ai"]) if v]
        result["blocked_reason"] = (
            "We could not read the date of the letter with confidence. Please enter it."
            + (f" The candidates were: {', '.join(candidates)}." if candidates else "")
        )
        return result
    if decision is None and fields["decision"]["needs_review"]:
        result["blocked_reason"] = (
            "We could not tell what the insurer decided. Please check the decision."
            f" The candidates were: {fields['decision']['rules']!r} (rules) and {fields['decision']['ai']!r} (AI)."
        )
        return result

    # For a plain refusal the disputed amount is the amount claimed. For a part payment it is unknown here.
    claim_amount = fields["claim_amount_inr"]["value"]
    amount_in_dispute = claim_amount if decision == "rejected" else None
    if decision == "partially_settled":
        result["notes"].append("Enter the amount paid to check the Ombudsman's limit. The amount in dispute is the claim minus the amount paid.")

    result["plan"] = escalation_plan(
        decision=decision,
        decision_date=letter_date,
        amount_in_dispute_inr=amount_in_dispute,
        complaint_date=_as_date(complaint_date),
        insurer_reply=insurer_reply,
        insurer_reply_date=_as_date(insurer_reply_date),
        today=today,
        rules=escalation_rules,
    )

    uncertain = [name for name in ("decision", "letter_date") if fields[name]["needs_review"]]
    if uncertain:
        result["plan_status"] = "provisional"
        result["notes"].append("The plan is provisional until you check: " + ", ".join(uncertain) + ".")
    elif scan_quality in ("fair", "poor"):
        # The text came from a picture that was not read cleanly: the person must look at the key facts.
        result["plan_status"] = "provisional"
        result["notes"].append(
            "The plan is provisional because the picture was not read clearly. Check the decision and the date "
            "of the letter against the original, then confirm them."
        )
    else:
        result["plan_status"] = "ready"
    if scan_quality == "poor":
        result["notes"].append("The picture is hard to read, so check every field. A clearer photo would help.")
    return result


# ---------- command line ----------


def _print_result(result: dict) -> None:
    print(f"\n{result['decision_summary']}")
    if result["clause_cited"]:
        print(f"The letter relies on: {result['clause_cited']}")
    print(f"\nPlan status: {result['plan_status'].upper()}")
    if result["blocked_reason"]:
        print(result["blocked_reason"])
    for note in result["notes"]:
        print(f"- {note}")
    print("\nFields:")
    for name in FIELDS:
        info = result["fields"][name]
        flag = "  <-- please check" if info["needs_review"] else ""
        print(f"  {name:<18}{str(info['value']):<42}[{info['status']}]{flag}")
    if result["plan"]:
        from app.deadlines import _print_plan

        _print_plan(result["plan"])


def main(args: list[str] | None = None) -> None:
    args = sys.argv[1:] if args is None else args
    if not args:
        print(__doc__)
        return

    def option(name):
        return args[args.index(name) + 1] if name in args else None

    from app.bedrock_extract import make_ai_extractor  # imported here: needs boto3

    confirmed = {}
    for item in [args[i + 1] for i, a in enumerate(args) if a == "--confirm"]:
        field, _, value = item.partition("=")
        confirmed[field] = int(value) if value.isdigit() else value
    text = Path(args[0]).read_text(encoding="utf-8")
    result = analyse_letter(
        text,
        make_ai_extractor(),
        policy=option("--policy") or "balanced",
        confirmed=confirmed,
        complaint_date=option("--complaint"),
        insurer_reply=option("--reply"),
        insurer_reply_date=option("--reply-date"),
        today=_as_date(option("--today")),
    )
    if "--json" in args:
        print(json.dumps(to_jsonable(result), indent=2, ensure_ascii=False))
    else:
        _print_result(result)


if __name__ == "__main__":
    main()