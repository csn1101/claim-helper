"""Score an extractor against the sample letters and the answer key.

Run from the project root:
    python -m app.evaluate                       the rule-based extractor
    python -m app.evaluate --ai                  the Bedrock AI extractor (calls Amazon Bedrock)
    python -m app.evaluate --ai --model <id>     the AI extractor with a different model
    python -m app.evaluate --ai --cache          reuse earlier AI replies (synthetic letters only)
    python -m app.evaluate --letters <folder>    score a different set of letters, for example sample_letters_hard

`score` takes the extractor as a parameter, so a different extractor
(for example one that calls an AI model) can be scored in exactly the same way.
"""
import json
import sys
from pathlib import Path
from typing import Callable

from app.extract import extract_fields

LETTERS_DIR = Path(__file__).resolve().parent.parent / "sample_letters"

FIELDS = [
    "claim_number",
    "policy_number",
    "letter_date",
    "claim_amount_inr",
    "admission_date",
    "discharge_date",
    "decision",
    "clause_cited",
]


def load_answer_key(letters_dir: Path = LETTERS_DIR) -> list[dict]:
    return json.loads((letters_dir / "answer_key.json").read_text(encoding="utf-8"))


def score(
    extractor: Callable[[str], dict] = extract_fields,
    letters_dir: Path = LETTERS_DIR,
    verbose: bool = False,
) -> dict:
    """Run the extractor on every letter and count the correct fields."""
    answer_key = load_answer_key(letters_dir)
    correct = {field: 0 for field in FIELDS}
    misses = []  # (file, field, expected, got)

    for number, entry in enumerate(answer_key, start=1):
        if verbose:
            print(f"  [{number}/{len(answer_key)}] {entry['file']}", flush=True)
        text = (letters_dir / entry["file"]).read_text(encoding="utf-8")
        result = extractor(text)
        for field in FIELDS:
            if result.get(field) == entry[field]:
                correct[field] += 1
            else:
                misses.append((entry["file"], field, entry[field], result.get(field)))

    return {"total": len(answer_key), "correct": correct, "misses": misses}


def print_report(report: dict) -> None:
    total = report["total"]
    print(f"\n{'Field':<20}{'Correct':>9}{'Accuracy':>10}")
    print("-" * 39)
    for field in FIELDS:
        right = report["correct"][field]
        print(f"{field:<20}{right:>6}/{total:<2}{right / total:>9.0%}")

    if report["misses"]:
        print("\nMistakes:")
        for file, field, expected, got in report["misses"]:
            print(f"  {file}: {field}: expected {expected!r}, got {got!r}")
    else:
        print("\nNo mistakes.")


def main(args: list[str] | None = None) -> None:
    args = sys.argv[1:] if args is None else args
    letters_dir = Path(args[args.index("--letters") + 1]) if "--letters" in args else LETTERS_DIR
    print(f"Letters: {letters_dir}")
    if "--ai" in args:
        from app.bedrock_extract import DEFAULT_MODEL_ID, make_ai_extractor  # imported here: needs boto3

        model_id = args[args.index("--model") + 1] if "--model" in args else DEFAULT_MODEL_ID
        print(f"Scoring the Bedrock AI extractor ({model_id}). One Bedrock call per letter...")
        report = score(make_ai_extractor(model_id=model_id, cache_dir=".ai_cache" if "--cache" in args else None), letters_dir, verbose=True)
    else:
        print("Scoring the rule-based extractor...")
        report = score(letters_dir=letters_dir)
    print_report(report)
    if "--ai" in args:
        from app.bedrock_extract import format_usage

        print("\n" + format_usage())


if __name__ == "__main__":
    main()