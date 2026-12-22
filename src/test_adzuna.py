import json
import os
import time
from pathlib import Path
import requests
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

APP_ID = (os.getenv("ADZUNA_APP_ID") or "").strip()
APP_KEY = (os.getenv("ADZUNA_APP_KEY") or "").strip()

if not APP_ID or not APP_KEY:
    raise ValueError("Missing ADZUNA_APP_ID or ADZUNA_APP_KEY in .env file.")

ENDPOINT = "https://api.adzuna.com/v1/api/jobs/in/search/1"
CITIES = ["Hyderabad", "Bangalore", "Pune"]
QUERY = "data analyst"

sample_saved = False

for city in CITIES:
    params = {
        "app_id": APP_ID,
        "app_key": APP_KEY,
        "what": QUERY,
        "where": city,
        "results_per_page": 5,
        "content-type": "application/json",
    }

    print(f"\n=== Testing city: {city} ===")
    try:
        response = requests.get(ENDPOINT, params=params, timeout=15)
        print(f"Status Code: {response.status_code}")

        if response.status_code != 200:
            print(f"Error response: {response.text[:300]}")
            continue

        data = response.json()
        results = data.get("results", [])
        print(f"Total matches reported: {data.get('count', 'N/A')} | Returned: {len(results)}")

        for i, job in enumerate(results, start=1):
            title = job.get("title", "N/A")
            company = (job.get("company") or {}).get("display_name", "N/A")
            location = (job.get("location") or {}).get("display_name", "N/A")
            created = job.get("created", "N/A")
            desc = (job.get("description") or "N/A").strip().replace("\n", " ")
            print(f"{i}. {title} ({created[:10]})")
            print(f"   Company: {company} | Location: {location}")
            print(f"   Description: {desc[:120]}...")

        if not sample_saved and results:
            sample_path = PROJECT_ROOT / "data" / "raw" / "adzuna_sample.json"
            sample_path.parent.mkdir(parents=True, exist_ok=True)
            with open(sample_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            print(f"Saved raw JSON sample to {sample_path.relative_to(PROJECT_ROOT)}")
            sample_saved = True

    except (requests.exceptions.RequestException, ValueError) as e:
        print(f"Request or JSON parsing failed for {city}: {e}")

    time.sleep(1)