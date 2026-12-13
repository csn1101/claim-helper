"""AWS Lambda entry point: takes a letter's text, returns the analysis as JSON.

    event  = {"text": "<the letter>", "confirmed": {"letter_date": "2026-08-25"},
              "complaint_date": "2026-09-01", "insurer_reply": "rejected", "insurer_reply_date": "2026-09-10",
              "policy": "balanced"}
    result = {"ok": True, "result": {...}}   or   {"ok": False, "error": "..."}

Only "text" is required. The letter text is NEVER written to the logs: only its length and the outcome.
"""
import logging
import os
from datetime import date, datetime, timedelta, timezone

from app.bedrock_extract import DEFAULT_MODEL_ID, MAX_LETTER_CHARS, DailyQuotaError, make_ai_extractor
from app.crosscheck import POLICIES
from app.evaluate import FIELDS
from app.pipeline import analyse_letter, to_jsonable

log = logging.getLogger()
log.setLevel(logging.INFO)

ALLOWED_KEYS = {"text", "confirmed", "complaint_date", "insurer_reply", "insurer_reply_date", "policy"}
INDIA_TIME = timezone(timedelta(hours=5, minutes=30))

_extractor = None  # created on first use and reused while the function stays warm


def _today_in_india() -> date:
    """Lambda runs on UTC. Use the date in India, so deadlines don't shift around midnight."""
    return datetime.now(INDIA_TIME).date()


def _get_extractor():
    global _extractor
    if _extractor is None:
        # Lambda handles one letter per call: no pacing, and a short patience for throttling.
        _extractor = make_ai_extractor(
            model_id=os.environ.get("MODEL_ID", DEFAULT_MODEL_ID),
            min_interval=0,
            max_attempts=3,
            base_delay=2.0,
        )
    return _extractor


def _check_event(event) -> dict:
    """Return the cleaned arguments for analyse_letter, or raise ValueError with a message for the caller."""
    if not isinstance(event, dict):
        raise ValueError("The request must be a JSON object.")
    unknown = set(event) - ALLOWED_KEYS
    if unknown:
        raise ValueError(f"Unknown fields in the request: {sorted(unknown)}")

    text = event.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("'text' is required and must be the text of the letter.")
    if len(text) > MAX_LETTER_CHARS:
        raise ValueError(f"The letter is too long (more than {MAX_LETTER_CHARS} characters).")

    confirmed = event.get("confirmed") or {}
    if not isinstance(confirmed, dict) or set(confirmed) - set(FIELDS):
        raise ValueError(f"'confirmed' must be an object using only these fields: {FIELDS}")
    for value in confirmed.values():
        if value is not None and not isinstance(value, (str, int)) or isinstance(value, bool):
            raise ValueError("Confirmed values must be text or whole numbers.")

    for key in ("complaint_date", "insurer_reply_date"):
        if event.get(key) is not None:
            try:
                date.fromisoformat(event[key])
            except (TypeError, ValueError):
                raise ValueError(f"'{key}' must be a date written as YYYY-MM-DD.") from None
    if event.get("insurer_reply") not in (None, "rejected", "not_satisfied"):
        raise ValueError("'insurer_reply' must be 'rejected' or 'not_satisfied'.")
    policy = event.get("policy", "balanced")
    if policy not in POLICIES:
        raise ValueError(f"'policy' must be one of {sorted(POLICIES)}.")

    return {
        "text": text,
        "confirmed": confirmed,
        "complaint_date": event.get("complaint_date"),
        "insurer_reply": event.get("insurer_reply"),
        "insurer_reply_date": event.get("insurer_reply_date"),
        "policy": policy,
    }


def handle_event(
    event, ai_extractor, today: date | None = None, scan_quality: str | None = None, fallback_without_ai: bool = False
) -> dict:
    """The whole job, with the AI passed in so that it can be tested without AWS.

    scan_quality is set by the program that read the picture, never by the caller's request.
    fallback_without_ai: if the AI's daily limit is reached, answer with the simple (rule-based) reader only.
        Every fact it finds then has to be confirmed by the person, and the plan stays blocked until they do.
    """
    try:
        args = _check_event(event)
        text = args.pop("text")
        when = today or _today_in_india()
        try:
            result = analyse_letter(text, ai_extractor, today=when, scan_quality=scan_quality, **args)
            result["ai_available"] = True
        except DailyQuotaError:
            if not fallback_without_ai:
                raise
            log.warning("The AI's daily limit was reached: used the simple reader only")
            result = analyse_letter(text, lambda _text: {}, today=when, scan_quality=scan_quality, **args)
            result["ai_available"] = False
            result["notes"].insert(
                0,
                "The AI reader has reached its daily limit, so only the simple reader was used. "
                "Check every fact against your letter and confirm each one.",
            )
    except ValueError as problem:  # the caller's mistake: say what is wrong
        log.info("Rejected request: %s", problem)
        return {"ok": False, "error": str(problem)}
    except DailyQuotaError:
        log.error("Analysis failed (DailyQuotaError)")
        return {"ok": False, "error": "The service has reached its daily limit. Please try again tomorrow."}
    except Exception as problem:  # anything else: say nothing about the letter, log only the kind of error
        log.error("Analysis failed (%s)", type(problem).__name__)
        return {"ok": False, "error": "The analysis is temporarily unavailable. Please try again."}

    log.info("Analysed a letter of %s characters: plan %s, fields to check: %s", len(text), result["plan_status"], result["needs_review"])
    return {"ok": True, "result": to_jsonable(result)}


def lambda_handler(event, context):
    return handle_event(event, _get_extractor())