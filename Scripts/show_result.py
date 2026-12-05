"""Print the output of the Lambda function (out.json) in a readable form.

    python scripts/show_result.py out.json
"""
import json
import sys
from pathlib import Path

if len(sys.argv) < 2:
    print(__doc__)
    sys.exit(1)

data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))

if "errorMessage" in data:  # the function itself crashed
    print("The function crashed:", data["errorMessage"])
    sys.exit(1)
if not data.get("ok"):
    print("Refused:", data.get("error"))
    sys.exit(0)

result = data["result"]
print("ok:", data["ok"])
print("plan status:", result["plan_status"])
print("decision:", result["decision_summary"])
if result.get("blocked_reason"):
    print("blocked because:", result["blocked_reason"])
print("fields to check:", result["needs_review"] or "none")
print("\nFields:")
for name, info in result["fields"].items():
    print(f"  {name:<18}{str(info['value']):<40}[{info['status']}]")
if result.get("plan"):
    print("\nPlan:", result["plan"]["summary"])
    for step in result["plan"]["steps"]:
        print(f"  {step['status']:<10}{step['title']}  opens={step['opens']}  by={step['by']}")