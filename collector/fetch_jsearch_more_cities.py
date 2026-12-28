import os
import json
import time
from datetime import date, datetime, timezone
from pathlib import Path

import requests
import psycopg2
from dotenv import load_dotenv

load_dotenv()

API_KEY = (os.getenv("JSEARCH_API_KEY") or "").strip()
if not API_KEY:
    raise ValueError("Missing JSEARCH_API_KEY in .env file.")

ENDPOINT = "https://api.openwebninja.com/jsearch/search"
HEADERS = {"X-API-Key": API_KEY}

QUERIES = [
    "Data Analyst",
    "Business Analyst",
    "Data Engineer",
    "BI Analyst",
]
CITIES = [
    "Mumbai",
    "Delhi",
    "Chennai",
    "Gurgaon",
    "Noida",
    "Kolkata",
    "Coimbatore",
    "Kerala",
]
START_PAGE = "1"
NUM_PAGES = "1"   # 4 roles x 8 cities x 1 page = 32 API requests max


def clean_salary(val):
    if val is None or val == "":
        return None
    try:
        num = float(val)
        return num if num > 0 else None
    except (TypeError, ValueError):
        return None


def fetch_more_cities():
    all_jobs = []
    seen_ids = set()
    calls_made = 0

    for query in QUERIES:
        for city in CITIES:
            search_str = f"{query} in {city}, India"
            params = {
                "query": search_str,
                "page": START_PAGE,
                "num_pages": NUM_PAGES,
                "country": "in",
            }
            try:
                resp = requests.get(ENDPOINT, headers=HEADERS, params=params, timeout=30)
                calls_made += 1
                if resp.status_code != 200:
                    print(f"[{search_str}] skipped (status {resp.status_code}): {resp.text[:120]}")
                    if resp.status_code in (403, 429):
                        print("Quota or rate limit reached — stopping safely and saving fetched rows.")
                        return all_jobs
                    continue

                jobs = resp.json().get("data", []) or []
                added = 0

                for j in jobs:
                    raw_id = j.get("job_id")
                    if not raw_id:
                        continue
                    job_id = f"jsearch_{raw_id}"[:64]
                    if job_id in seen_ids:
                        continue
                    seen_ids.add(job_id)

                    loc_parts = [j.get("job_city"), j.get("job_state"), j.get("job_country")]
                    location = ", ".join(p for p in loc_parts if p) or city

                    all_jobs.append(
                        {
                            "job_id": job_id,
                            "title": (j.get("job_title") or "").strip() or "Unknown",
                            "company": (j.get("employer_name") or "").strip() or None,
                            "location": location,
                            "salary_min": clean_salary(j.get("job_min_salary")),
                            "salary_max": clean_salary(j.get("job_max_salary")),
                            "description": (j.get("job_description") or "").strip() or None,
                            "created_at": j.get("job_posted_at_datetime_utc"),
                            "url": j.get("job_apply_link"),
                            "search_query": query,
                            "search_city": city,
                            "contract_type": (j.get("job_employment_type") or "")[:50] or None,
                            "source": "jsearch",
                        }
                    )
                    added += 1

                print(f"[{search_str}] Returned: {len(jobs)} | New unique in run: {added}")
            except requests.exceptions.RequestException as e:
                print(f"[{search_str}] error: {e}")

            time.sleep(1)

    print(f"\nAPI requests sent: {calls_made} | Unique jobs fetched: {len(all_jobs)}")
    return all_jobs


def save_raw_snapshot(jobs):
    if not jobs:
        return
    raw_dir = Path("data/raw")
    raw_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_path = raw_dir / f"jsearch_more_cities_roles_{ts}.json"
    out_path.write_text(json.dumps(jobs, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Saved raw snapshot: {out_path}")


def save_to_postgres(jobs):
    if not jobs:
        print("No jobs to insert.")
        return

    conn = psycopg2.connect(
        host=os.getenv("PG_HOST", "localhost"),
        port=int(os.getenv("PG_PORT", "5432")),
        dbname=os.getenv("PG_NAME", "job_tracker"),
        user=os.getenv("PG_USER", "postgres"),
        password=os.getenv("PG_PASSWORD"),
    )
    cur = conn.cursor()
    today = date.today()
    now = datetime.now(timezone.utc)

    upsert_sql = """
        INSERT INTO jobs (
            job_id, title, company, location, salary_min, salary_max,
            description, created_at, url, search_query, search_city,
            contract_type, first_seen_date, last_seen_date, fetched_at, source
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (job_id) DO UPDATE SET
            title = EXCLUDED.title,
            location = EXCLUDED.location,
            salary_min = COALESCE(EXCLUDED.salary_min, jobs.salary_min),
            salary_max = COALESCE(EXCLUDED.salary_max, jobs.salary_max),
            description = EXCLUDED.description,
            url = EXCLUDED.url,
            last_seen_date = EXCLUDED.last_seen_date,
            fetched_at = EXCLUDED.fetched_at,
            source = EXCLUDED.source;
    """

    for j in jobs:
        cur.execute(
            upsert_sql,
            (
                j["job_id"],
                j["title"],
                j["company"],
                j["location"],
                j["salary_min"],
                j["salary_max"],
                j["description"],
                j["created_at"],
                j["url"],
                j["search_query"],
                j["search_city"],
                j["contract_type"],
                today,
                today,
                now,
                j["source"],
            ),
        )

    conn.commit()
    cur.execute("SELECT source, COUNT(*) FROM jobs GROUP BY source ORDER BY source;")
    print("Sources in jobs table now:", cur.fetchall())
    cur.execute("SELECT COUNT(*) FROM jobs;")
    print("Total rows in jobs table:", cur.fetchone()[0])
    cur.close()
    conn.close()


if __name__ == "__main__":
    fetched_jobs = fetch_more_cities()
    save_raw_snapshot(fetched_jobs)
    save_to_postgres(fetched_jobs)
