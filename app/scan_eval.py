"""Measure how well the whole system copes with scanned and photographed letters.

For every picture in sample_scans/: read it with Textract, compare the text with the original letter,
run the extractors on the text, and count the correct fields against the answer key.

    python scripts/make_scans.py                  (once: makes the pictures)
    python -m app.scan_eval                       Textract + the rule-based extractor
    python -m app.scan_eval --ai                  also the Bedrock AI extractor
    python -m app.scan_eval --ai --cache          reuse earlier AI replies (synthetic letters only)
    python -m app.scan_eval --letters-text        print the text Textract read for each picture
"""
import json
import sys
from difflib import SequenceMatcher
from pathlib import Path
from typing import Callable

from app.combine import combine
from app.evaluate import FIELDS, load_answer_key
from app.extract import extract_fields

ROOT = Path(__file__).resolve().parent.parent
SCANS_DIR = ROOT / "sample_scans"


def normalise(text: str) -> str:
    """Collapse all whitespace, so that line breaks and spacing do not count as reading mistakes."""
    return " ".join(text.split())


def similarity(original: str, read: str) -> float:
    """0 to 1: how much of the original text was read correctly (a rough measure)."""
    return SequenceMatcher(None, normalise(original), normalise(read), autojunk=False).ratio()


def evaluate_scans(
    scans_dir: Path,
    ocr: Callable[[bytes], dict],
    ai_extractor: Callable[[str], dict] | None = None,
    root: Path = ROOT,
) -> list[dict]:
    index = json.loads((scans_dir / "index.json").read_text(encoding="utf-8"))
    rows = []
    for name, info in sorted(index.items()):
        folder, letter_file = info["letter"].split("/")
        entry = next(e for e in load_answer_key(root / folder) if e["file"] == letter_file)
        original = (root / folder / letter_file).read_text(encoding="utf-8")

        scan = ocr((scans_dir / name).read_bytes())
        rules = extract_fields(scan["text"])
        row = {
            "scan": name,
            "kind": info["quality"],
            "ocr_quality": scan["quality"],
            "mean_confidence": scan["mean_confidence"],
            "similarity": similarity(original, scan["text"]),
            "rules_correct": sum(rules.get(f) == entry[f] for f in FIELDS),
            "rules_wrong_fields": [f for f in FIELDS if rules.get(f) != entry[f]],
            "text": scan["text"],
        }
        if ai_extractor:
            ai = ai_extractor(scan["text"])
            merged = combine(rules, ai, strict_fields=("decision",))
            row["ai_correct"] = sum(ai.get(f) == entry[f] for f in FIELDS)
            row["ai_wrong_fields"] = [f for f in FIELDS if ai.get(f) != entry[f]]
            row["flagged"] = [f for f, info_ in merged.items() if info_["needs_review"]]
            row["flagged_and_ai_wrong"] = [f for f in row["flagged"] if f in row["ai_wrong_fields"]]
            row["wrong_but_not_flagged"] = [f for f in row["ai_wrong_fields"] if f not in row["flagged"]]
        rows.append(row)
    return rows


def print_report(rows: list[dict]) -> None:
    with_ai = "ai_correct" in rows[0]
    header = f"{'Scan':<48}{'Kind':<7}{'OCR':<6}{'Conf':>6}{'Read':>7}{'Rules':>7}" + (f"{'AI':>5}{'Flag':>6}{'Missed':>8}" if with_ai else "")
    print("\n" + header)
    print("-" * len(header))
    for r in rows:
        line = (
            f"{r['scan']:<48}{r['kind']:<7}{r['ocr_quality']:<6}{r['mean_confidence']:>6.1f}"
            f"{r['similarity']:>7.0%}{str(r['rules_correct']) + '/8':>7}"
        )
        if with_ai:
            line += f"{str(r['ai_correct']) + '/8':>5}{len(r['flagged']):>6}{len(r['wrong_but_not_flagged']):>8}"
        print(line)
    print(
        "\nConf = Textract's mean confidence. Read = share of the original text read correctly. "
        "Rules/AI = correct fields out of 8."
    )
    if with_ai:
        print("Flag = fields sent for a person to check. Missed = AI errors that were NOT flagged (the worrying number).")
    for r in rows:
        problems = []
        if r["rules_wrong_fields"]:
            problems.append("rules wrong: " + ", ".join(r["rules_wrong_fields"]))
        if with_ai and r["ai_wrong_fields"]:
            problems.append("AI wrong: " + ", ".join(r["ai_wrong_fields"]))
        if problems:
            print(f"  {r['scan']}: " + "; ".join(problems))


def main(args: list[str] | None = None) -> None:
    args = sys.argv[1:] if args is None else args
    from app.ocr import extract_text

    ai = None
    if "--ai" in args:
        from app.bedrock_extract import make_ai_extractor  # imported here: needs boto3

        ai = make_ai_extractor(cache_dir=".ai_cache" if "--cache" in args else None)
    rows = evaluate_scans(SCANS_DIR, extract_text, ai)
    print_report(rows)
    if ai is not None:
        from app.bedrock_extract import format_usage

        print("\n" + format_usage())
    if "--letters-text" in args:
        for r in rows:
            print(f"\n===== {r['scan']} =====\n{r['text']}")


if __name__ == "__main__":
    main()