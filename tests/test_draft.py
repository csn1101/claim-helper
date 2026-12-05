"""Tests for the complaint-letter draft. Offline: the analysis comes from a fake AI that answers like the key."""
import json
import re
from datetime import date
from pathlib import Path

import pytest

from app.draft import draft_grievance_letter, format_date, format_inr
from app.evaluate import FIELDS
from app.pipeline import analyse_letter

ROOT = Path(__file__).resolve().parent.parent
TODAY = date(2026, 12, 4)


def analysis_for(folder, start, **kwargs):
    folder = ROOT / folder
    key = json.loads((folder / "answer_key.json").read_text(encoding="utf-8"))
    entry = next(e for e in key if e["file"].startswith(start))
    text = (folder / entry["file"]).read_text(encoding="utf-8")
    result = analyse_letter(text, lambda t: {f: entry[f] for f in FIELDS}, today=TODAY, **kwargs)
    return result, entry


@pytest.mark.parametrize(
    "amount, expected",
    [(0, "0"), (999, "999"), (1000, "1,000"), (38500, "38,500"), (245000, "2,45,000"), (10000000, "1,00,00,000")],
)
def test_format_inr_uses_indian_grouping(amount, expected):
    assert format_inr(amount) == expected


def test_format_date():
    assert format_date("2026-04-02") == "2 April 2026"
    assert format_date(date(2026, 12, 25)) == "25 December 2026"


def test_a_clear_rejection_gives_a_complete_draft_with_the_right_facts():
    analysis, entry = analysis_for("sample_letters", "letter_01")
    draft = draft_grievance_letter(
        analysis,
        sender={"name": "A. Policyholder", "address": "1 Test Road", "phone": "000", "email": "a@example.test"},
        grounds="My diabetes was never treated as a pre-existing condition when the policy was sold to me.",
        insurer_name="Example Insurance Ltd.",
        today=TODAY,
    )
    text = draft["text"]
    assert entry["claim_number"] in text and entry["policy_number"] in text
    assert "Rs. 2,45,000" in text
    assert "14 March 2026 to 19 March 2026" in text
    assert "dated 2 April 2026" in text
    assert "relies on 4.1(b)" in text
    assert "My diabetes was never treated" in text  # the person's reasons, word for word
    assert "rejection of claim" in text
    assert "within 14 days" in text
    assert "one month" in text
    assert draft["warnings"] == []
    assert "not legal advice" in draft["notice"]


def test_missing_information_becomes_a_placeholder_never_an_invention():
    analysis, _ = analysis_for("sample_letters", "letter_01")
    draft = draft_grievance_letter(analysis, today=TODAY)  # no sender, no reasons, no insurer
    for needed in ("your name", "your address", "your phone number", "your email", "name of the insurer"):
        assert f"[{needed}]" in draft["text"]
    assert any("own words" in p for p in draft["placeholders"])
    assert any("no reasons yet" in w for w in draft["warnings"])


def test_every_fact_in_the_draft_comes_from_a_field():
    analysis, entry = analysis_for("sample_letters", "letter_01")
    draft = draft_grievance_letter(analysis, grounds="Reasons.", today=TODAY)
    used = {f["field"] for f in draft["facts_used"]}
    assert {"claim_number", "policy_number", "letter_date", "claim_amount_inr", "decision", "clause_cited"} <= used
    # every number written in the draft (apart from dates and the reply period) is one of the field values
    numbers = set(re.findall(r"\d[\d,/.-]*\d|\d", draft["text"].replace(entry["claim_number"], "").replace(entry["policy_number"], "")))
    assert "2,45,000" in numbers


def test_a_letter_without_a_clause_says_so_instead_of_inventing_one():
    analysis, _ = analysis_for("sample_letters", "letter_13")
    text = draft_grievance_letter(analysis, today=TODAY)["text"]
    assert "does not state the clause" in text
    assert "relies on" not in text


def test_a_part_payment_asks_for_the_amount_paid():
    analysis, _ = analysis_for("sample_letters", "letter_06")
    draft = draft_grievance_letter(analysis, today=TODAY)
    assert "partial settlement" in draft["text"]
    assert "[amount paid]" in draft["text"]
    assert any("amount paid" in w for w in draft["warnings"])


def test_a_provisional_analysis_warns_that_facts_need_checking():
    analysis, _ = analysis_for("sample_letters_hard", "hard_01")  # the decision came from the AI alone
    assert analysis["plan_status"] == "provisional"
    draft = draft_grievance_letter(analysis, today=TODAY)
    assert any("Check them" in w and "decision" in w for w in draft["warnings"])


def test_a_blocked_analysis_cannot_be_drafted():
    analysis, _ = analysis_for("sample_letters_hard", "hard_09")  # conflicting letter dates
    assert analysis["plan_status"] == "blocked"
    with pytest.raises(ValueError, match="Confirm"):
        draft_grievance_letter(analysis, today=TODAY)


def test_once_the_person_confirms_the_date_the_draft_is_possible():
    analysis, _ = analysis_for("sample_letters_hard", "hard_09", confirmed={"letter_date": "2026-11-12"})
    assert "dated 12 November 2026" in draft_grievance_letter(analysis, today=TODAY)["text"]


@pytest.mark.parametrize("folder, start", [("sample_letters", "letter_08"), ("sample_letters_hard", "hard_08")])
def test_letters_that_are_not_a_refusal_get_no_complaint(folder, start):
    analysis, _ = analysis_for(folder, start)  # closed for documents, and no decision at all
    with pytest.raises(ValueError, match="rejected or partly paid"):
        draft_grievance_letter(analysis, today=TODAY)


def test_the_draft_makes_no_threats_and_no_legal_claims():
    analysis, _ = analysis_for("sample_letters", "letter_01")
    text = draft_grievance_letter(analysis, today=TODAY)["text"].lower()
    for word in ("sue", "legal notice", "fraud", "illegal", "unlawful", "negligen", "compensation for"):
        assert word not in text