"""Tests for the deadline logic. All offline, and every test fixes 'today' so the result never depends on the real date."""
from datetime import date

import pytest

from app.deadlines import add_months, add_years, escalation_plan, load_rules, stale_rules

RULES = load_rules()
DECISION = date(2026, 8, 25)


def plan(**kwargs):
    kwargs.setdefault("decision", "rejected")
    kwargs.setdefault("decision_date", DECISION)
    kwargs.setdefault("today", date(2026, 9, 1))
    kwargs.setdefault("rules", RULES)
    return escalation_plan(**kwargs)


def step(result, step_id):
    return next(s for s in result["steps"] if s["id"] == step_id)


# ---------- calendar arithmetic ----------


@pytest.mark.parametrize(
    "start, months, expected",
    [
        (date(2026, 1, 31), 1, date(2026, 2, 28)),  # no 31 February
        (date(2028, 1, 31), 1, date(2028, 2, 29)),  # leap year
        (date(2026, 8, 25), 1, date(2026, 9, 25)),
        (date(2026, 12, 15), 1, date(2027, 1, 15)),  # across the year end
        (date(2026, 3, 31), 12, date(2027, 3, 31)),
    ],
)
def test_add_months(start, months, expected):
    assert add_months(start, months) == expected


def test_add_years_uses_the_earlier_date_for_29_february():
    assert add_years(date(2028, 2, 29), 1) == date(2029, 2, 28)
    assert add_years(date(2026, 10, 5), 1) == date(2027, 10, 5)
    assert add_years(date(2026, 8, 25), 2) == date(2028, 8, 25)


# ---------- the rules file ----------


def test_rules_have_a_source_a_confidence_and_a_check_date():
    for rule_id, rule in RULES.items():
        for key in ("title", "value", "unit", "source", "url", "confidence", "last_checked", "note"):
            assert key in rule, f"{rule_id} is missing {key}"
        assert rule["confidence"] in ("rule_text", "secondary")
        assert rule["url"].startswith("http")
        date.fromisoformat(rule["last_checked"])


def test_the_numbers_in_the_rules_file():
    assert RULES["insurer_reply_window_months"]["value"] == 1
    assert RULES["ombudsman_filing_window_years"]["value"] == 1
    assert RULES["ombudsman_amount_limit_inr"]["value"] == 5_000_000
    assert RULES["consumer_limitation_years"]["value"] == 2
    assert RULES["consumer_forum_thresholds_inr"]["value"]["district_up_to"] == 5_000_000


def test_old_rules_are_reported_as_stale():
    assert stale_rules(RULES, date(2026, 12, 20)) == []
    assert set(stale_rules(RULES, date(2027, 12, 20))) == set(RULES)


def test_stale_rules_appear_as_a_warning_in_the_plan():
    result = plan(today=date(2027, 12, 20))
    assert any("last checked" in w for w in result["warnings"])


# ---------- the plan ----------


def test_before_any_complaint():
    result = plan()
    assert result["applies"] is True
    assert step(result, "complaint_to_insurer")["status"] == "to_do"
    assert step(result, "ombudsman")["status"] == "waiting"
    assert step(result, "ombudsman")["by"] is None
    assert step(result, "consumer_commission")["by"] == date(2028, 8, 25)
    assert "disclaimer" in result and "not legal advice" in result["disclaimer"]


def test_complaint_sent_and_the_insurer_has_not_replied_yet():
    result = plan(complaint_date=date(2026, 9, 1), today=date(2026, 9, 10))
    ombudsman = step(result, "ombudsman")
    assert ombudsman["opens"] == date(2026, 10, 1)  # one month after the complaint
    assert ombudsman["by"] == date(2027, 10, 1)  # one year after that
    assert ombudsman["status"] == "waiting"
    assert step(result, "insurer_reply")["status"] == "waiting"
    assert step(result, "insurer_reply")["by"] == date(2026, 9, 15)


def test_no_reply_after_one_month_opens_the_ombudsman_route():
    result = plan(complaint_date=date(2026, 9, 1), today=date(2026, 10, 15))
    assert step(result, "ombudsman")["status"] == "available"
    assert step(result, "insurer_reply")["status"] == "overdue"  # past the 14 days


def test_rejected_reply_starts_the_one_year_clock_at_the_reply_date():
    result = plan(
        complaint_date=date(2026, 9, 1),
        insurer_reply="rejected",
        insurer_reply_date=date(2026, 9, 10),
        today=date(2026, 9, 12),
    )
    ombudsman = step(result, "ombudsman")
    assert ombudsman["opens"] == date(2026, 9, 10)
    assert ombudsman["by"] == date(2027, 9, 10)
    assert ombudsman["status"] == "available"
    assert step(result, "insurer_reply")["status"] == "done"


def test_a_missed_ombudsman_deadline_is_overdue_with_a_caution():
    result = plan(
        complaint_date=date(2026, 9, 1),
        insurer_reply="rejected",
        insurer_reply_date=date(2026, 9, 10),
        today=date(2027, 9, 11),
    )
    ombudsman = step(result, "ombudsman")
    assert ombudsman["status"] == "overdue"
    assert any("condonation" in note for note in ombudsman["notes"])


def test_the_last_day_is_still_inside_the_window():
    result = plan(
        complaint_date=date(2026, 9, 1),
        insurer_reply="rejected",
        insurer_reply_date=date(2026, 9, 10),
        today=date(2027, 9, 10),
    )
    assert step(result, "ombudsman")["status"] == "available"


def test_consumer_deadline_runs_from_the_decision_letter():
    assert step(plan(today=date(2028, 8, 25)), "consumer_commission")["status"] == "available"
    assert step(plan(today=date(2028, 8, 26)), "consumer_commission")["status"] == "overdue"


def test_amount_above_the_ombudsman_limit_gives_a_warning():
    result = plan(amount_in_dispute_inr=6_000_000)
    assert any("above the Ombudsman's limit" in w for w in result["warnings"])
    assert not any("above the Ombudsman's limit" in w for w in plan(amount_in_dispute_inr=245_000)["warnings"])


def test_partial_settlement_can_be_escalated_too():
    assert plan(decision="partially_settled")["applies"] is True


def test_a_letter_closing_the_claim_for_missing_documents_is_not_escalated():
    result = plan(decision="closed_pending_documents")
    assert result["applies"] is False
    assert [s["id"] for s in result["steps"]] == ["send_documents"]


def test_no_decision_means_no_deadlines():
    result = plan(decision=None)
    assert result["applies"] is False
    assert not any(s["by"] for s in result["steps"])


@pytest.mark.parametrize(
    "kwargs",
    [
        {"insurer_reply": "maybe"},
        {"insurer_reply": "rejected"},  # reply without dates
        {"complaint_date": date(2026, 8, 1)},  # complaint before the decision letter
        {"complaint_date": date(2026, 9, 1), "insurer_reply": "rejected", "insurer_reply_date": date(2026, 8, 30)},
    ],
)
def test_impossible_inputs_are_refused(kwargs):
    with pytest.raises(ValueError):
        plan(**kwargs)


def test_summary_tells_the_user_to_complain_first_when_no_complaint_exists():
    summary = plan()["summary"]
    assert "written complaint to the insurer" in summary
    assert "2028-08-25" in summary


def test_summary_names_the_earliest_deadline_once_a_complaint_exists():
    result = plan(complaint_date=date(2026, 9, 1), today=date(2026, 10, 15))
    assert "2027-10-01" in result["summary"]