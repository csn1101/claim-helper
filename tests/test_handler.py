"""Tests for the Lambda entry point. Offline: the AI is a fake, and nothing here touches AWS."""
import json
import logging
from datetime import date
from pathlib import Path

import pytest

from app.evaluate import FIELDS
from app.bedrock_extract import DailyQuotaError
from app.handler import MAX_LETTER_CHARS, handle_event

ROOT = Path(__file__).resolve().parent.parent
TODAY = date(2026, 12, 4)


def letter(folder="sample_letters", start="letter_01"):
    key = json.loads((ROOT / folder / "answer_key.json").read_text(encoding="utf-8"))
    entry = next(e for e in key if e["file"].startswith(start))
    return (ROOT / folder / entry["file"]).read_text(encoding="utf-8"), entry


def fake_ai(entry):
    return lambda text: {field: entry[field] for field in FIELDS}


def test_a_good_request_returns_the_analysis_as_json():
    text, entry = letter()
    response = handle_event({"text": text}, fake_ai(entry), today=TODAY)
    assert response["ok"] is True
    assert response["result"]["plan_status"] == "ready"
    assert "not legal advice" in response["result"]["plan"]["disclaimer"]
    json.dumps(response)  # must be sendable as JSON


def test_confirmed_values_and_dates_are_passed_on():
    text, entry = letter("sample_letters_hard", "hard_09")
    blocked = handle_event({"text": text}, fake_ai(entry), today=TODAY)
    assert blocked["result"]["plan_status"] == "blocked"
    fixed = handle_event({"text": text, "confirmed": {"letter_date": "2026-11-12"}}, fake_ai(entry), today=TODAY)
    assert fixed["result"]["plan_status"] == "ready"


@pytest.mark.parametrize(
    "event, expected_word",
    [
        ("not an object", "JSON object"),
        ({}, "'text'"),
        ({"text": "   "}, "'text'"),
        ({"text": 42}, "'text'"),
        ({"text": "x" * (MAX_LETTER_CHARS + 1)}, "too long"),
        ({"text": "hello", "surprise": 1}, "Unknown fields"),
        ({"text": "hello", "confirmed": {"favourite_colour": "blue"}}, "confirmed"),
        ({"text": "hello", "confirmed": {"letter_date": [1, 2]}}, "Confirmed values"),
        ({"text": "hello", "complaint_date": "05/09/2026"}, "YYYY-MM-DD"),
        ({"text": "hello", "insurer_reply": "maybe"}, "insurer_reply"),
        ({"text": "hello", "policy": "reckless"}, "policy"),
    ],
)
def test_bad_requests_are_refused_with_a_clear_message(event, expected_word):
    response = handle_event(event, lambda text: {}, today=TODAY)
    assert response["ok"] is False
    assert expected_word in response["error"]


def test_inconsistent_dates_are_reported_to_the_caller():
    text, entry = letter()
    response = handle_event(
        {"text": text, "complaint_date": "2026-01-01"}, fake_ai(entry), today=TODAY  # before the letter date
    )
    assert response["ok"] is False
    assert "before the decision letter" in response["error"]


def test_an_aws_failure_gives_a_generic_message_and_never_logs_the_letter(caplog):
    text, entry = letter()

    def broken_ai(_text):
        raise RuntimeError("ExpiredToken for " + entry["claim_number"])

    with caplog.at_level(logging.INFO):
        response = handle_event({"text": text}, broken_ai, today=TODAY)

    assert response == {"ok": False, "error": "The analysis is temporarily unavailable. Please try again."}
    assert "RuntimeError" in caplog.text  # the kind of error is logged
    assert entry["claim_number"] not in caplog.text  # nothing from the letter or the error text


def test_a_successful_call_logs_only_metadata(caplog):
    text, entry = letter()
    with caplog.at_level(logging.INFO):
        handle_event({"text": text}, fake_ai(entry), today=TODAY)
    assert entry["claim_number"] not in caplog.text
    assert entry["policy_number"] not in caplog.text
    assert "characters" in caplog.text


def test_a_daily_limit_gets_its_own_clear_message():
    text, entry = letter()

    def over_the_limit(_text):
        raise DailyQuotaError("limit")

    response = handle_event({"text": text}, over_the_limit, today=TODAY)
    assert response["ok"] is False
    assert "daily limit" in response["error"]


def test_the_scan_quality_is_passed_on_by_the_program_and_cannot_be_set_by_the_request():
    text, entry = letter()
    response = handle_event({"text": text}, fake_ai(entry), today=TODAY, scan_quality="poor")
    assert response["result"]["plan_status"] == "provisional"
    forged = handle_event({"text": text, "scan_quality": "good"}, fake_ai(entry), today=TODAY)
    assert forged["ok"] is False and "Unknown fields" in forged["error"]