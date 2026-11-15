"""Score an extractor against the sample letters and the answer key.

Run from the project root:   python -m app.evaluate

`score` takes the extractor as a parameter, so a different extractor
(for example one that calls an AI model) can be scored in exactly the same way.
"""
import json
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


def score(extractor: Callable[[str], dict] = extract_fields, letters_dir: Path = LETTERS_DIR) -> dict:
    """Run the extractor on every letter and count the correct fields."""
    answer_key = load_answer_key(letters_dir)
    correct = {field: 0 for field in FIELDS}
    misses = []  # (file, field, expected, got)

    for entry in answer_key:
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


if __name__ == "__main__":
    print_report(score())
