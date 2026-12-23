from datetime import datetime, timezone
import json
import os
import time
import requests
from dotenv import load_dotenv

load_dotenv()

APP_ID = (os.getenv("ADZUNA_APP_ID") or "").strip()
APP_KEY = (os.getenv("ADZUNA_APP_KEY") or "").strip()

if not APP_ID or not APP_KEY:
    raise ValueError("Missing ADZUNA_APP_ID or ADZUNA_APP_KEY in .env file.")

# 3 queries x 3 cities = 9 search combinations (from Day 9)
SEARCH_QUERIES = ["data analyst", "SQL", "Power BI"]
CITIES = ["Hyderabad", "Bangalore", "Pune"]
COUNTRY = "in"

# Quota & pacing guardrails
# On Dec 22, 2026 your pending-activation limit was 5/min, 25/day, 25/month.
# Start with PAGES_PER_COMBO = 1 (up to 9 calls). Increase to 2 or 3 only
# after confirming your current remaining quota on the Adzuna Dashboard.
PAGES_PER_COMBO = 1
RESULTS_PER_PAGE = 5      # Verified on Day 8; check Adzuna docs for higher max values
REQUEST_TIMEOUT = 15      # Seconds before timing out a single HTTP call
PAUSE_SECONDS = 15        # Keeps pace below 5 calls/minute (1 call every 12s)
MAX_API_CALLS = 9         # Hard per-run cap so a config typo cannot drain quota
SAVE_RAW_SNAPSHOT = True  # Saves locally to gitignored data/raw/ so calls aren't wasted


def fetch_page(query, city, page):
    """Fetch one page of Adzuna listings. Returns (results_list, status_code)."""
    url = f"https://api.adzuna.com/v1/api/jobs/{COUNTRY}/search/{page}"
    params = {
        "app_id": APP_ID,
        "app_key": APP_KEY,
        "what": query,
        "where": city,
        "results_per_page": RESULTS_PER_PAGE,
        "content-type": "application/json",
    }

    try:
        response = requests.get(url, params=params, timeout=REQUEST_TIMEOUT)
    except requests.exceptions.Timeout:
        print(f"  [TIMEOUT] {query} | {city} | page {page}")
        return [], None
    except requests.exceptions.RequestException as exc:
        print(f"  [REQUEST ERROR] {query} | {city} | page {page}: {exc}")
        return [], None

    if response.status_code != 200:
        print(
            f"  [HTTP {response.status_code}] {query} | {city} | page {page}: "
            f"{response.text[:200]}"
        )
        return [], response.status_code

    try:
        data = response.json()
    except ValueError:
        print(f"  [JSON ERROR] Invalid JSON for {query} | {city} | page {page}")
        return [], response.status_code

    if not isinstance(data, dict):
        print(f"  [JSON ERROR] Unexpected payload for {query} | {city} | page {page}")
        return [], response.status_code

    return data.get("results") or [], response.status_code


def collect_all_jobs():
    """Loop over the 9 search combinations and collect listings into a Python list."""
    all_jobs = []
    api_calls_made = 0
    stop_run = False
    fetched_at = datetime.now(timezone.utc).isoformat()

    combinations = [
        (query, city)
        for query in SEARCH_QUERIES
        for city in CITIES
    ]

    print(
        f"Starting collection: {len(combinations)} combinations x "
        f"up to {PAGES_PER_COMBO} page(s) (hard cap: {MAX_API_CALLS} API calls)\n"
    )

    for query, city in combinations:
        if stop_run or api_calls_made >= MAX_API_CALLS:
            break

        combo_count = 0
        print(f"=== '{query}' in {city} ===")

        for page in range(1, PAGES_PER_COMBO + 1):
            if api_calls_made >= MAX_API_CALLS:
                print(f"  Reached MAX_API_CALLS ({MAX_API_CALLS}); stopping safely.")
                break

            # Pause before each call after the first to avoid an extra trailing wait
            if api_calls_made > 0:
                print(f"  Waiting {PAUSE_SECONDS}s to respect rate limit...")
                time.sleep(PAUSE_SECONDS)

            api_calls_made += 1
            results, status_code = fetch_page(query, city, page)

            # Stop right away on auth failure (401/403) or rate limit (429)
            if status_code in (401, 403, 429):
                print(f"  Stopping run early due to HTTP {status_code}.")
                stop_run = True
                break

            if not results:
                print(f"  Page {page}: 0 jobs returned (stopping pagination for this combo).")
                break

            for job in results:
                job_record = dict(job)
                job_record["_search_query"] = query
                job_record["_search_city"] = city
                job_record["_fetched_at"] = fetched_at
                all_jobs.append(job_record)

            combo_count += len(results)
            print(f"  Page {page}: fetched {len(results)} jobs (call #{api_calls_made})")

            # Fewer results than requested typically means there are no more pages
            if len(results) < RESULTS_PER_PAGE:
                break

        print(f"  Combo total: {combo_count} jobs\n")

    return all_jobs, api_calls_made


def save_snapshot(jobs):
    """Save fetched jobs locally in gitignored data/raw/ so API calls can be reused."""
    os.makedirs("data/raw", exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    filepath = os.path.join("data", "raw", f"adzuna_run_{timestamp}.json")
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(jobs, f, indent=2, ensure_ascii=False)
    return filepath


if __name__ == "__main__":
    jobs_list, total_calls = collect_all_jobs()

    unique_ids = {
        str(job.get("id"))
        for job in jobs_list
        if job.get("id") is not None
    }

    print("=" * 45)
    print(f"API calls made               : {total_calls}")
    print(f"Total jobs fetched (raw list): {len(jobs_list)}")
    print(f"Unique job IDs               : {len(unique_ids)}")
    print("=" * 45)

    if SAVE_RAW_SNAPSHOT and jobs_list:
        saved_path = save_snapshot(jobs_list)
        print(f"Saved local snapshot to: {saved_path}")