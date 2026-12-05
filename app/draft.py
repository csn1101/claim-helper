"""Draft a complaint letter to the insurer's grievance officer from an analysis.

No AI writes this letter. It is a fixed template, filled in with facts taken from the analysis,
so a fact can't be invented or changed. Anything that is not known becomes a [PLACEHOLDER] for the person
to fill in, and the person's own reasons for disagreeing are copied in exactly as written.

The draft states facts and makes requests. It does not argue the law and it makes no threats.
It is a starting point: the person should read it, complete it and check it before sending.

Command line (calls Amazon Bedrock once):
    python -m app.draft sample_letters/letter_01_pre_existing.txt --today 2026-04-10
"""
import sys
from datetime import date
from pathlib import Path

from app.deadlines import load_rules
from app.pipeline import analyse_letter

NOTICE = (
    "This draft was filled in from your letter by a fixed template. Read every line, complete the items in "
    "[square brackets], and check the facts against your own documents before you send it. "
    "It is general information, not legal advice. A lawyer or a consumer-rights group can check it for you."
)


def format_inr(amount: int) -> str:
    """245000 -> '2,45,000' (Indian digit grouping)."""
    digits = str(amount)
    if len(digits) <= 3:
        return digits
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return ",".join(groups + [tail])


def format_date(value) -> str:
    d = value if isinstance(value, date) else date.fromisoformat(value)
    return f"{d.day} {d.strftime('%B %Y')}"


def _placeholder(text: str, placeholders: list) -> str:
    token = f"[{text}]"
    placeholders.append(text)
    return token


def draft_grievance_letter(
    analysis: dict,
    sender: dict | None = None,
    grounds: str | None = None,
    insurer_name: str | None = None,
    today: date | None = None,
    rules: dict | None = None,
) -> dict:
    """Return {"text", "placeholders", "facts_used", "warnings", "notice"}.

    analysis: the result of analyse_letter.
    sender: optional {"name", "address", "phone", "email"}.
    grounds: the person's own reasons for disagreeing, in their own words (copied in exactly).
    """
    if analysis["plan_status"] == "blocked":
        raise ValueError("Confirm the letter date and the decision first. A draft needs both.")
    fields = analysis["fields"]
    decision = fields["decision"]["value"]
    if decision not in ("rejected", "partially_settled"):
        raise ValueError("A complaint can only be drafted for a letter that rejected or partly paid the claim.")

    today = today or date.today()
    rules = rules or load_rules()
    reply_days = rules["insurer_resolution_days"]["value"]
    sender = sender or {}
    placeholders: list = []
    facts: list = []
    warnings: list = []

    def use(field: str, statement: str):
        facts.append({"statement": statement, "field": field, "value": fields[field]["value"]})

    def fact(field: str, label: str, formatter=str) -> str:
        value = fields[field]["value"]
        if value is None:
            return _placeholder(label, placeholders)
        use(field, label)
        return formatter(value)

    claim_no = fact("claim_number", "claim number")
    policy_no = fact("policy_number", "policy number")
    letter_date = format_date(fields["letter_date"]["value"])
    use("letter_date", "date of the decision letter")
    amount = fact("claim_amount_inr", "amount claimed", lambda v: f"Rs. {format_inr(v)}")

    admission, discharge = fields["admission_date"]["value"], fields["discharge_date"]["value"]
    if admission and discharge:
        use("admission_date", "admission date")
        use("discharge_date", "discharge date")
        stay = f" for hospitalisation from {format_date(admission)} to {format_date(discharge)}"
    else:
        stay = f" for hospitalisation {_placeholder('dates of hospitalisation', placeholders)}"

    if decision == "rejected":
        subject_kind = "Complaint against the rejection of claim"
        outcome = "was rejected"
        request = "reconsider the claim and settle it in full"
    else:
        subject_kind = "Complaint against the partial settlement of claim"
        paid = _placeholder("amount paid", placeholders)
        outcome = f"was settled only in part (amount paid: {paid})"
        request = "reconsider the deductions and pay the balance"
    use("decision", "outcome of the claim")

    clause = fields["clause_cited"]["value"]
    if clause:
        use("clause_cited", "clause cited in the decision letter")
        clause_line = f"Your letter relies on {clause} of the policy.\n\n"
    else:
        clause_line = "Your letter does not state the clause of the policy on which the decision is based.\n\n"

    to_name = insurer_name or _placeholder("name of the insurer", placeholders)
    name = sender.get("name") or _placeholder("your name", placeholders)
    address = sender.get("address") or _placeholder("your address", placeholders)
    phone = sender.get("phone") or _placeholder("your phone number", placeholders)
    email = sender.get("email") or _placeholder("your email", placeholders)
    reasons = (grounds or "").strip() or _placeholder(
        "write here, in your own words, why you disagree with the decision", placeholders
    )

    text = (
        f"Date: {format_date(today)}\n\n"
        f"To,\nThe Grievance Redressal Officer\n{to_name}\n\n"
        f"Subject: {subject_kind} - Claim No. {claim_no}, Policy No. {policy_no}\n\n"
        "Dear Sir or Madam,\n\n"
        f"I am the policyholder under Policy No. {policy_no}. My claim No. {claim_no}{stay}, "
        f"for {amount}, {outcome}, as stated in your letter dated {letter_date}.\n\n"
        f"{clause_line}"
        f"I do not agree with this decision. My reasons are:\n\n{reasons}\n\n"
        "I request you to:\n"
        f"1. {request};\n"
        "2. give me a written explanation of the decision, with reference to the specific clause of the policy "
        "and the documents on which it is based;\n"
        "3. send me copies of the documents and reports that were relied on; and\n"
        "4. acknowledge this complaint in writing.\n\n"
        f"I ask for a reply within {reply_days} days. I understand that if I receive no reply within one month, "
        "or the reply does not satisfy me, I may approach the Insurance Ombudsman and other forums, and I "
        "reserve my rights.\n\n"
        "Enclosures: a copy of your decision letter; the policy document; "
        f"{_placeholder('other documents, for example discharge summary and bills', placeholders)}.\n\n"
        f"Yours faithfully,\n\n{name}\n{address}\nPhone: {phone}\nEmail: {email}\n"
    )

    if analysis["plan_status"] == "provisional":
        warnings.append("Some facts were read from your letter by the AI alone. Check them: " + ", ".join(analysis["needs_review"]) + ".")
    if not (grounds or "").strip():
        warnings.append("The letter has no reasons yet. A complaint without reasons is weak, so write yours in your own words.")
    if decision == "partially_settled":
        warnings.append("Fill in the amount paid, and say which deductions you dispute in your reasons.")

    return {"text": text, "placeholders": placeholders, "facts_used": facts, "warnings": warnings, "notice": NOTICE}


# ---------- command line ----------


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
    today = date.fromisoformat(option("--today")) if option("--today") else None
    analysis = analyse_letter(Path(args[0]).read_text(encoding="utf-8"), make_ai_extractor(), confirmed=confirmed, today=today)
    sender = {k: option(f"--{k}") for k in ("name", "address", "phone", "email") if option(f"--{k}")}
    draft = draft_grievance_letter(
        analysis, sender=sender, grounds=option("--grounds"), insurer_name=option("--insurer"), today=today
    )
    print(draft["text"])
    for warning in draft["warnings"]:
        print(f"WARNING: {warning}")
    print(f"\n{draft['notice']}")


if __name__ == "__main__":
    main()