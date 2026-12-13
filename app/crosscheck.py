"""Measure the cross-check: how often does comparing the rules with the AI catch an AI mistake,
and how many correct fields does it send to a person for no reason?

Run from the project root (calls Amazon Bedrock once per letter):
    python -m app.crosscheck                              the first letter set
    python -m app.crosscheck --letters sample_letters_hard
    python -m app.crosscheck --model <model-id>
    python -m app.crosscheck --cache              reuse earlier AI replies (synthetic letters only)
"""
import sys
from pathlib import Path
from typing import Callable

from app.combine import STATUSES, STRICT_FIELDS, compare_field, needs_review
from app.evaluate import FIELDS, LETTERS_DIR, load_answer_key
from app.extract import extract_fields

# The review policies that are measured. "balanced" is lenient, except for the decision.
POLICIES = {
    "lenient": {"strict": False, "strict_fields": ()},
    "balanced": {"strict": False, "strict_fields": STRICT_FIELDS},
    "strict": {"strict": True, "strict_fields": ()},
}


def crosscheck_report(
    ai_extractor: Callable[[str], dict],
    letters_dir: Path = LETTERS_DIR,
    rules_extractor: Callable[[str], dict] = extract_fields,
    verbose: bool = False,
) -> dict:
    """Run both extractors on every letter and count what the cross-check would have done."""
    answer_key = load_answer_key(letters_dir)
    by_status = {s: {"fields": 0, "ai_right": 0, "rules_right": 0} for s in STATUSES}
    policy_counts = {p: {"flagged": 0, "caught": 0, "missed": 0, "false_alarms": 0} for p in POLICIES}
    total_fields = 0
    ai_wrong = 0

    for number, entry in enumerate(answer_key, start=1):
        if verbose:
            print(f"  [{number}/{len(answer_key)}] {entry['file']}", flush=True)
        text = (letters_dir / entry["file"]).read_text(encoding="utf-8")
        rules, ai = rules_extractor(text), ai_extractor(text)
        for field in FIELDS:
            expected = entry[field]
            status = compare_field(rules.get(field), ai.get(field))
            ai_ok = ai.get(field) == expected
            total_fields += 1
            ai_wrong += not ai_ok
            by_status[status]["fields"] += 1
            by_status[status]["ai_right"] += ai_ok
            by_status[status]["rules_right"] += rules.get(field) == expected
            for policy, settings in POLICIES.items():
                flagged = needs_review(status, field=field, **settings)
                counts = policy_counts[policy]
                counts["flagged"] += flagged
                counts["caught"] += flagged and not ai_ok
                counts["missed"] += (not flagged) and not ai_ok
                counts["false_alarms"] += flagged and ai_ok

    return {"total_fields": total_fields, "ai_wrong": ai_wrong, "by_status": by_status, "policies": policy_counts}


def print_report(report: dict) -> None:
    total = report["total_fields"]
    print(f"\n{total} field checks. The AI was wrong on {report['ai_wrong']}.\n")

    print(f"{'Situation':<12}{'Fields':>8}{'AI right':>10}{'Rules right':>13}")
    print("-" * 43)
    for status in STATUSES:
        row = report["by_status"][status]
        print(f"{status:<12}{row['fields']:>8}{row['ai_right']:>10}{row['rules_right']:>13}")

    print(f"\n{'Policy':<10}{'Flagged':>9}{'Caught':>8}{'Missed':>8}{'False alarms':>14}")
    print("-" * 49)
    for policy in POLICIES:
        c = report["policies"][policy]
        print(f"{policy:<10}{c['flagged']:>5} ({c['flagged'] / total:>3.0%}){c['caught']:>6}{c['missed']:>8}{c['false_alarms']:>14}")
    print("\nlenient: flag rules_only and conflict.  balanced: lenient, plus any AI-only decision.  strict: flag every disagreement.")
    print(
        "\nCaught = flagged, and the AI really was wrong.  Missed = not flagged, but the AI was wrong.\n"
        "False alarms = flagged, but the AI was right (a person is asked to check for nothing)."
    )


def main(args: list[str] | None = None) -> None:
    args = sys.argv[1:] if args is None else args
    letters_dir = Path(args[args.index("--letters") + 1]) if "--letters" in args else LETTERS_DIR
    from app.bedrock_extract import DEFAULT_MODEL_ID, make_ai_extractor  # imported here: needs boto3

    model_id = args[args.index("--model") + 1] if "--model" in args else DEFAULT_MODEL_ID
    print(f"Letters: {letters_dir}")
    print(f"Cross-check with the Bedrock AI extractor ({model_id}). One Bedrock call per letter...")
    print_report(crosscheck_report(make_ai_extractor(model_id=model_id, cache_dir=".ai_cache" if "--cache" in args else None), letters_dir, verbose=True))
    from app.bedrock_extract import format_usage

    print("\n" + format_usage())


if __name__ == "__main__":
    main()