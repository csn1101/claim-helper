"""Write a test event file for the Lambda function from a letter.

    python scripts/make_event.py sample_letters/letter_01_pre_existing.txt event.json
    python scripts/make_event.py sample_letters_hard/hard_09_date_of_issue_label.txt event.json --confirm letter_date=2026-11-12
    options: --complaint DATE  --reply rejected|not_satisfied  --reply-date DATE  --policy balanced|lenient|strict

event*.json files are ignored by git.
"""
import json
import sys
from pathlib import Path

args = sys.argv[1:]
if len(args) < 2:
    print(__doc__)
    sys.exit(1)


def option(name):
    return args[args.index(name) + 1] if name in args else None


event = {"text": Path(args[0]).read_text(encoding="utf-8")}
for flag, key in [("--complaint", "complaint_date"), ("--reply", "insurer_reply"),
                  ("--reply-date", "insurer_reply_date"), ("--policy", "policy")]:
    if option(flag):
        event[key] = option(flag)
confirmed = {}
for i, arg in enumerate(args):
    if arg == "--confirm":
        field, _, value = args[i + 1].partition("=")
        confirmed[field] = int(value) if value.isdigit() else value
if confirmed:
    event["confirmed"] = confirmed

Path(args[1]).write_text(json.dumps(event, ensure_ascii=False), encoding="utf-8")
print(f"Wrote {args[1]} ({len(event['text'])} characters of letter text)")