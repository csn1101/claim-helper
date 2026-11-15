"""The scoreboard must never get worse.

MIN_CORRECT is the lowest number of letters (out of 13) each field may get right.
When you improve the extractor, raise the number here so the improvement is locked in.
"""
import pytest

from app.evaluate import FIELDS, score

MIN_CORRECT = {
    "claim_number": 13,
    "policy_number": 13,
    "letter_date": 13,
    "claim_amount_inr": 13,
    "admission_date": 13,
    "discharge_date": 13,
    "decision": 13,
    "clause_cited": 11,
}


def test_every_scored_field_has_a_floor():
    assert set(MIN_CORRECT) == set(FIELDS)


@pytest.mark.parametrize("field", FIELDS)
def test_field_accuracy_does_not_drop(field):
    report = score()
    assert report["total"] == 13
    assert report["correct"][field] >= MIN_CORRECT[field]
