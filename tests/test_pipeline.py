"""Tests for the whole analysis. Offline: the AI is replaced by a fake that answers like the answer key."""
import json
from datetime import date
from pathlib import Path

import pytest

from app.evaluate import FIELDS
from app.pipeline import analyse_letter, to_jsonable

ROOT = Path(__file__).resolve().parent.parent
TODAY = date(2026, 12, 4)


def load(folder, name_start):
    folder = ROOT / folder
    key = json.loads((folder / "answer_key.json").read_text(encoding="utf-8"))
    entry = next(e for e in key if e["file"].startswith(name_start))
    return (folder / entry["file"]).read_text(encoding="utf-8"), entry


def fake_ai(entry, **changes):
    """An AI that answers exactly like the answer key for this letter, optionally with changes."""
    answer = {field: entry[field] for field in FIELDS}
    answer.update(changes)
    return lambda text: dict(answer)


def run(folder, name_start, **kwargs):
    text, entry = load(folder, name_start)
    ai = kwargs.pop("ai", None) or fake_ai(entry)
    kwargs.setdefault("today", TODAY)
    return analyse_letter(text, ai, **kwargs), entry


def step(result, step_id):
    return next(s for s in result["plan"]["steps"] if s["id"] == step_id)


def test_a_clear_letter_gives_a_ready_plan():
    result, entry = run("sample_letters", "letter_01")
    assert result["needs_review"] == []
    assert result["plan_status"] == "ready"
    assert result["decision_summary"] == "The insurer has refused to pay this claim."
    assert result["clause_cited"] == "4.1(b)"
    assert step(result, "consumer_commission")["by"] == date(2028, 4, 2)  # two years from 2026-04-02


def test_a_decision_from_the_ai_alone_makes_the_plan_provisional():
    # hard letter 1: the rules find no decision keyword, the AI says "rejected"
    result, _ = run("sample_letters_hard", "hard_01")
    assert "decision" in result["needs_review"]
    assert result["plan_status"] == "provisional"
    assert any("decision" in note for note in result["notes"])


def test_conflicting_dates_block_the_plan_until_the_person_confirms():
    # hard letter 9: the rules read the policy start date, the AI reads the date of issue
    result, entry = run("sample_letters_hard", "hard_09")
    assert result["plan_status"] == "blocked"
    assert result["plan"] is None
    assert entry["letter_date"] in result["blocked_reason"]
    assert result["fields"]["letter_date"]["rules"] == "2025-04-01"

    confirmed, _ = run("sample_letters_hard", "hard_09", confirmed={"letter_date": entry["letter_date"]})
    assert confirmed["plan_status"] == "ready"
    assert confirmed["fields"]["letter_date"]["confirmed_by_user"] is True
    assert confirmed["fields"]["letter_date"]["status"] == "confirmed"
    assert confirmed["fields"]["letter_date"]["status_before_confirmation"] == "conflict"
    assert confirmed["plan"] is not None


def test_a_letter_with_no_decision_gets_no_deadlines():
    result, _ = run("sample_letters_hard", "hard_08")
    assert result["decision_summary"] == "The letter does not state a decision."
    assert result["plan"]["applies"] is False
    assert result["plan_status"] == "ready"


def test_a_letter_closed_for_missing_documents_is_not_escalated():
    result, _ = run("sample_letters", "letter_08")
    assert result["plan"]["applies"] is False
    assert [s["id"] for s in result["plan"]["steps"]] == ["send_documents"]


def test_conflicting_decisions_block_the_plan():
    text, entry = load("sample_letters", "letter_01")
    result = analyse_letter(text, fake_ai(entry, decision="partially_settled"), today=TODAY)
    assert result["plan_status"] == "blocked"
    assert "decision" in result["blocked_reason"]


def test_a_part_payment_asks_for_the_amount_paid():
    result, _ = run("sample_letters", "letter_06")
    assert any("amount paid" in note for note in result["notes"])


def test_a_large_refused_claim_gets_the_ombudsman_limit_warning():
    text, entry = load("sample_letters", "letter_01")
    big = analyse_letter(
        text,
        fake_ai(entry, claim_amount_inr=6_000_000),
        today=TODAY,
        rules_extractor=lambda t: {**{f: entry[f] for f in FIELDS}, "claim_amount_inr": 6_000_000},
    )
    assert any("above the Ombudsman's limit" in w for w in big["plan"]["warnings"])


def test_what_happened_since_the_letter_changes_the_plan():
    result, _ = run(
        "sample_letters",
        "letter_01",
        complaint_date="2026-04-10",
        insurer_reply="rejected",
        insurer_reply_date="2026-04-20",
    )
    assert step(result, "ombudsman")["by"] == date(2027, 4, 20)


def test_confirming_an_unknown_field_is_refused():
    with pytest.raises(ValueError):
        run("sample_letters", "letter_01", confirmed={"favourite_colour": "blue"})


def test_an_unknown_policy_is_refused():
    with pytest.raises(ValueError):
        run("sample_letters", "letter_01", policy="reckless")


def test_the_result_can_be_sent_as_json():
    result, _ = run("sample_letters", "letter_01")
    text = json.dumps(to_jsonable(result))
    assert json.loads(text)["plan_status"] == "ready"
    assert isinstance(json.loads(text)["plan"]["steps"][0]["opens"], (str, type(None)))


def test_a_perfect_ai_never_produces_a_blocked_plan_on_the_first_set():
    key = json.loads((ROOT / "sample_letters" / "answer_key.json").read_text(encoding="utf-8"))
    for entry in key:
        text = (ROOT / "sample_letters" / entry["file"]).read_text(encoding="utf-8")
        result = analyse_letter(text, fake_ai(entry), today=TODAY)
        assert result["plan_status"] in ("ready", "provisional"), entry["file"]


@pytest.mark.parametrize("quality, expected", [("good", "ready"), (None, "ready"), ("fair", "provisional"), ("poor", "provisional")])
def test_a_plan_from_a_poorly_read_picture_is_never_ready(quality, expected):
    result, _ = run("sample_letters", "letter_01", scan_quality=quality)
    assert result["plan_status"] == expected
    assert result["scan_quality"] == quality


def test_a_poor_picture_asks_for_a_check_of_every_field():
    result, _ = run("sample_letters", "letter_01", scan_quality="poor")
    assert any("check every field" in note for note in result["notes"])
    assert any("not read clearly" in note for note in result["notes"])


def test_a_blocked_plan_stays_blocked_whatever_the_picture_quality():
    result, _ = run("sample_letters_hard", "hard_09", scan_quality="good")
    assert result["plan_status"] == "blocked"