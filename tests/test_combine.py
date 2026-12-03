"""Tests for comparing the rule-based result with the AI result. All offline, no AWS."""
import json
from pathlib import Path

import pytest

from app.combine import AGREE, AI_ONLY, CONFLICT, RULES_ONLY, STRICT_FIELDS, combine, compare_field, needs_review
from app.crosscheck import crosscheck_report
from app.evaluate import FIELDS

ROOT = Path(__file__).resolve().parent.parent
FIRST_SET = ROOT / "sample_letters"
HARD_SET = ROOT / "sample_letters_hard"


@pytest.mark.parametrize(
    "rules, ai, expected",
    [
        ("A", "A", AGREE),
        (None, None, AGREE),  # neither found anything: nothing to argue about
        (None, "A", AI_ONLY),
        ("A", None, RULES_ONLY),
        ("A", "B", CONFLICT),
        (0, None, RULES_ONLY),  # a real 0 is a value, not "nothing"
    ],
)
def test_compare_field(rules, ai, expected):
    assert compare_field(rules, ai) == expected


def test_review_policies():
    assert [needs_review(s) for s in (AGREE, AI_ONLY, RULES_ONLY, CONFLICT)] == [False, False, True, True]
    assert [needs_review(s, strict=True) for s in (AGREE, AI_ONLY, RULES_ONLY, CONFLICT)] == [False, True, True, True]


def test_combine_shows_a_value_only_when_it_is_safe():
    rules = {field: None for field in FIELDS}
    ai = {field: None for field in FIELDS}
    rules.update(claim_number="X1", policy_number="P-RULES", letter_date="2026-01-01", decision=None)
    ai.update(claim_number="X1", policy_number="P-AI", letter_date=None, decision="rejected")
    merged = combine(rules, ai)

    assert merged["claim_number"]["value"] == "X1"  # agree
    assert merged["claim_number"]["needs_review"] is False

    assert merged["policy_number"]["value"] is None  # conflict: neither is trusted
    assert merged["policy_number"]["needs_review"] is True
    assert (merged["policy_number"]["rules"], merged["policy_number"]["ai"]) == ("P-RULES", "P-AI")

    assert merged["letter_date"]["value"] is None  # rules_only: the AI did not confirm it
    assert merged["letter_date"]["needs_review"] is True

    assert merged["decision"]["value"] == "rejected"  # ai_only: provisional value
    assert merged["decision"]["needs_review"] is False
    assert combine(rules, ai, strict=True)["decision"]["needs_review"] is True


def test_the_letter_8_trade_off():
    """The old letter 8 mistake: the rules said 'no decision', the AI said 'closed'.

    The lenient policy accepts an AI-only value. The strict policy flags it, and so does the
    balanced policy (strict only for the decision).
    """
    rules = {field: None for field in FIELDS}
    ai = {**rules, "decision": "closed_pending_documents"}
    assert combine(rules, ai)["decision"]["needs_review"] is False
    assert combine(rules, ai, strict=True)["decision"]["needs_review"] is True
    assert combine(rules, ai, strict_fields=STRICT_FIELDS)["decision"]["needs_review"] is True


def test_balanced_policy_is_lenient_for_other_fields():
    rules = {field: None for field in FIELDS}
    ai = {**rules, "letter_date": "2026-01-01"}  # AI-only value in a field that is not strict
    assert combine(rules, ai, strict_fields=STRICT_FIELDS)["letter_date"]["needs_review"] is False


def perfect_ai(folder):
    """An AI that answers exactly like the answer key (what the real AI scores on both sets today)."""
    key = {e["file"]: e for e in json.loads((folder / "answer_key.json").read_text(encoding="utf-8"))}
    by_claim = {e["claim_number"]: e for e in key.values()}

    def extractor(text):
        entry = next(e for claim, e in by_claim.items() if claim in text)
        return {field: entry[field] for field in FIELDS}

    return extractor


def test_report_totals_add_up():
    report = crosscheck_report(perfect_ai(FIRST_SET), FIRST_SET)
    assert report["total_fields"] == 13 * len(FIELDS)
    assert sum(row["fields"] for row in report["by_status"].values()) == report["total_fields"]
    assert report["ai_wrong"] == 0
    for counts in report["policies"].values():
        assert counts["caught"] == counts["missed"] == 0  # nothing to catch
        assert counts["flagged"] == counts["false_alarms"]


def test_report_when_the_ai_makes_one_mistake():
    """The old letter 8 mistake, replayed: lenient misses it, strict catches it."""
    key = json.loads((HARD_SET / "answer_key.json").read_text(encoding="utf-8"))
    perfect = perfect_ai(HARD_SET)

    def ai_with_one_mistake(text):
        result = perfect(text)
        if "AAC/2026/HOSP/134092" in text:  # hard letter 8
            result["decision"] = "closed_pending_documents"
        return result

    report = crosscheck_report(ai_with_one_mistake, HARD_SET)
    assert len(key) == 9 and report["ai_wrong"] == 1
    assert report["policies"]["lenient"]["caught"] == 0
    assert report["policies"]["lenient"]["missed"] == 1
    assert report["policies"]["balanced"]["caught"] == 1
    assert report["policies"]["strict"]["caught"] == 1
    assert report["policies"]["strict"]["missed"] == 0