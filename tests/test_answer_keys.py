"""Checks on the answer keys themselves, for both letter sets, and a floor for the hard set.

A wrong answer key is worse than no key: it makes a correct extractor look wrong
(this is how the letter 11 clause mistake was found). These tests catch key mistakes offline.
"""
import json
import re
from pathlib import Path

import pytest

from app.evaluate import FIELDS, score

ROOT = Path(__file__).resolve().parent.parent
SETS = [ROOT / "sample_letters", ROOT / "sample_letters_hard"]


def entries():
    for folder in SETS:
        for entry in json.loads((folder / "answer_key.json").read_text(encoding="utf-8")):
            yield pytest.param(folder, entry, id=f"{folder.name}/{entry['file']}")


@pytest.mark.parametrize("folder, entry", list(entries()))
def test_key_values_really_appear_in_the_letter(folder, entry):
    text = (folder / entry["file"]).read_text(encoding="utf-8")
    for field in ("claim_number", "policy_number", "clause_cited"):
        if entry[field] is not None:
            assert entry[field] in text, f"{field} {entry[field]!r} is not written in the letter"
    if entry["claim_amount_inr"] is not None:
        assert re.search(rf"(?<!\d){entry['claim_amount_inr']}(?!\d)", text.replace(",", ""))


@pytest.mark.parametrize("folder, entry", list(entries()))
def test_key_has_every_scored_field_and_valid_dates(folder, entry):
    for field in FIELDS:
        assert field in entry
    for field in ("letter_date", "admission_date", "discharge_date"):
        if entry[field] is not None:
            assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", entry[field])


# The rule-based extractor on the HARD letters: the lowest score each field may have.
# These numbers are low on purpose. They record where plain rules fail today.
# Raise a number when you improve the rules, so the gain is locked in.
HARD_MIN_CORRECT = {
    "claim_number": 6,
    "policy_number": 5,
    "letter_date": 5,
    "claim_amount_inr": 5,
    "admission_date": 5,
    "discharge_date": 5,
    "decision": 4,
    "clause_cited": 5,
}


@pytest.mark.parametrize("field", FIELDS)
def test_rule_based_score_on_hard_letters_does_not_drop(field):
    report = score(letters_dir=ROOT / "sample_letters_hard")
    assert report["total"] == 9
    assert report["correct"][field] >= HARD_MIN_CORRECT[field]
