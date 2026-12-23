import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sample_path = Path("data/raw/adzuna_sample.json")

with sample_path.open("r", encoding="utf-8") as f:
    data = json.load(f)

results = data.get("results", [])
print(f"Total matches reported: {data.get('count')} | Jobs in sample file: {len(results)}")

if not results:
    raise SystemExit("No job listings found in data/raw/adzuna_sample.json.")

first_job = results[0]

print("\n=== Full JSON of results[0] ===")
print(json.dumps(first_job, indent=2, ensure_ascii=False))

print("\n=== Field names and Python types (results[0]) ===")
for key, value in first_job.items():
    print(f"- {key}: {type(value).__name__}")
    if isinstance(value, dict):
        sub_keys = ", ".join(f"{k} ({type(v).__name__})" for k, v in value.items())
        print(f"    nested keys -> {sub_keys}")

print("\n=== Key presence across all saved jobs ===")
all_keys = sorted({k for job in results for k in job.keys()})
for key in all_keys:
    present = sum(1 for job in results if job.get(key) is not None)
    print(f"- {key}: present in {present}/{len(results)} jobs")
