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
URL = "https://api.openwebninja.com/jsearch/search"
HEADERS = {"x-api-key": API_KEY}

# 30 targeted page 2/3 queries (1 call each = 30 API calls)
# Leaves ~40 calls in reserve—or trim/extend as needed based on your OpenWeb Ninja dashboard
SEARCH_GRID = [
    ("Data Analyst", "Hyderabad, India", "2"),
    ("Data Analyst", "Hyderabad, India", "3"),
    ("Data Analyst", "Bengaluru, India", "2"),
    ("Data Analyst", "Bengaluru, India", "3"),
    ("Data Analyst", "Pune, India", "2"),
    ("Data Analyst", "Pune, India", "3"),
    ("Data Analyst", "Mumbai, India", "2"),
    ("Data Analyst", "Mumbai, India", "3"),
    ("Data Analyst", "Delhi NCR, India", "2"),
    ("Data Analyst", "Delhi NCR, India", "3"),
    ("Data Analyst", "Chennai, India", "2"),
    ("Data Analyst", "Kolkata, India", "2"),
    ("Data Analyst", "Noida, India", "2"),
    ("Data Analyst", "Gurugram, India", "2"),
    ("Data Analyst", "Ahmedabad, India", "2"),
    ("Data Scientist", "Bengaluru, India", "2"),
    ("Data Scientist", "Hyderabad, India", "2"),
    ("Data Scientist", "Pune, India", "2"),
    ("Data Scientist", "Mumbai, India", "2"),
    ("Data Scientist", "Delhi NCR, India", "2"),
    ("BI Analyst", "Bengaluru, India", "2"),
    ("BI Analyst", "Hyderabad, India", "2"),
    ("Business Analyst", "Bengaluru, India", "2"),
    ("Business Analyst", "Hyderabad, India", "2"),
    ("Business Analyst", "Pune, India", "2"),
    ("Data Engineer", "Bengaluru, India", "2"),
    ("Data Engineer", "Hyderabad, India", "2"),
    ("Senior Data Analyst", "India", "2"),
    ("Analytics Manager", "India", "2"),
    ("Product Analyst", "Bengaluru, India", "2"),
]


def fetch_jsearch():
    if not API_KEY:
        raise ValueError("JSEARCH_API_KEY not found in .env")

    all_jobs = []
    seen_ids = set()

    for i, (role, city, page_num) in enumerate(SEARCH_GRID, start=1):
        query_str = f"{role} in {city}"
        params = {
            "query": query_str,
            "country": "in",
            "page": page_num,
            "num_pages": "1",
        }
        try:
            resp = requests.get(URL, headers=HEADERS, params=params, timeout=20)
            if resp.status_code != 200:
                print(f"[{i}/{len(SEARCH_GRID)}] {query_str} (p{page_num}) -> HTTP {resp.status_code}: {resp.text[:150]}")
                if resp.status_code in (403, 429):
                    print("Quota/rate limit reached — stopping cleanly and saving fetched rows.")
                    break
                continue

            items = resp.json().get("data", []) or []
            added = 0
            for j in items:
                raw_id = j.get("job_id")
                if not raw_id:
                    continue
                job_id = f"js_{raw_id}"[:64]
                if job_id in seen_ids:
                    continue
                seen_ids.add(job_id)

                loc_parts = [j.get("job_city"), j.get("job_state"), j.get("job_country")]
                location = ", ".join(p for p in loc_parts if p) or city

                all_jobs.append({
                    "job_id": job_id,
                    "title": (j.get("job_title") or "Unknown").strip(),
                    "company": (j.get("employer_name") or "").strip() or None,
                    "location": location,
                    "salary_min": j.get("job_min_salary"),
                    "salary_max": j.get("job_max_salary"),
                    "description": (j.get("job_description") or "").strip() or None,
                    "created_at": j.get("job_posted_at_datetime_utc"),
                    "url": j.get("job_apply_link"),
                    "search_query": role[:64],
                    "search_city": city.split(",")[0][:64],
                    "contract_type": (j.get("job_employment_type") or "")[:50] or None,
                    "source": "jsearch",
                })
                added += 1

            print(f"[{i}/{len(SEARCH_GRID)}] {query_str} (p{page_num}) -> fetched {len(items)}, unique added {added}")
        except requests.exceptions.RequestException as e:
            print(f"[{i}/{len(SEARCH_GRID)}] {query_str} (p{page_num}) -> error: {e}")

        time.sleep(1.5)

    return all_jobs


def save_raw_snapshot(jobs):
    raw_dir = Path("data/raw")
    raw_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_path = raw_dir / f"jsearch_batch6_{ts}.json"
    out_path.write_text(json.dumps(jobs, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved raw snapshot: {out_path}")


def save_to_postgres(jobs):
    if not jobs:
        print("No jobs fetched.")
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
                j["job_id"], j["title"], j["company"], j["location"],
                j["salary_min"], j["salary_max"], j["description"],
                j["created_at"], j["url"], j["search_query"], j["search_city"],
                j["contract_type"], today, today, now, j["source"],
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
    fetched = fetch_jsearch()
    print(f"\nTotal unique jobs fetched in this batch: {len(fetched)}")
    save_raw_snapshot(fetched)
    save_to_postgres(fetched)
