"""Compare the rule-based result with the AI result, field by field.

For every field there are four possible situations:

    agree        both found the same value (this includes both finding nothing)
    ai_only      the AI found a value, the rules found nothing
    rules_only   the rules found a value, the AI found nothing
    conflict     both found a value, and the values differ

A value is shown as certain only when the two agree. Otherwise the field is marked
"please check" and both candidates are kept, so a person (or the app) can decide.
"""
from app.evaluate import FIELDS

AGREE = "agree"
AI_ONLY = "ai_only"
RULES_ONLY = "rules_only"
CONFLICT = "conflict"
STATUSES = [AGREE, AI_ONLY, RULES_ONLY, CONFLICT]


def compare_field(rules_value, ai_value) -> str:
    """Which of the four situations is this?"""
    if rules_value == ai_value:
        return AGREE
    if rules_value is None:
        return AI_ONLY
    if ai_value is None:
        return RULES_ONLY
    return CONFLICT


# High-stakes fields where an AI-only value is not good enough, even in the balanced policy.
# The decision is the field a user relies on most, and "the rules found nothing" there is a real signal.
STRICT_FIELDS = frozenset({"decision"})


def needs_review(status: str, strict: bool = False, field: str | None = None, strict_fields=()) -> bool:
    """Should a person look at this field?

    Lenient (the default): only rules_only and conflict. The rules finding nothing is common
    (they only know a few phrasings), so an AI-only value is accepted.
    Strict: anything except agreement, including ai_only.
    strict_fields: fields that are treated strictly even when strict is False.
    """
    if strict or field in strict_fields:
        return status != AGREE
    return status in (RULES_ONLY, CONFLICT)


def combine(rules: dict, ai: dict, strict: bool = False, strict_fields=()) -> dict:
    """Merge the two results.

    Returns {field: {"value", "status", "needs_review", "rules", "ai"}}.
    "value" is the agreed value, or the AI's value when only the AI found one (provisional).
    For rules_only and conflict it is None: an unconfirmed value is never shown as the answer.
    """
    merged = {}
    for field in FIELDS:
        rules_value, ai_value = rules.get(field), ai.get(field)
        status = compare_field(rules_value, ai_value)
        value = rules_value if status == AGREE else ai_value if status == AI_ONLY else None
        merged[field] = {
            "value": value,
            "status": status,
            "needs_review": needs_review(status, strict, field, strict_fields),
            "rules": rules_value,
            "ai": ai_value,
        }
    return merged