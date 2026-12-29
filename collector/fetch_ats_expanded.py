import os
import json
import time
from datetime import date, datetime, timezone
from pathlib import Path

import requests
import psycopg2
from dotenv import load_dotenv

load_dotenv()

# Add or remove slugs anytime!
GREENHOUSE_COMPANIES = [
    "stripe", "databricks", "rubrik", "coinbase", "robinhood",
    "elastic", "confluent", "mongodb", "figma", "notion",
    "razorpay", "groww", "swiggy", "airbnb", "cloudflare",
     "inmobi", "druva", "hackerrank", "glance", "netskope",
    "sumologic", "zscaler", "okta", "purestorage",
    "myntra", "coforge", "livecareer", "orioninnovation",
    "phdata", "castaigroupinc", "alphagrepsecurities"
]

LEVER_COMPANIES = [
    "cred", "meesho",
     "paytm", "zeta", "fampay"
]

CITY_KEYWORDS = [
    "india", "hyderabad", "bangalore", "bengaluru", "pune",
    "mumbai", "delhi", "gurgaon", "gurugram", "noida",
    "chennai", "kolkata", "ahmedabad", "kochi", "coimbatore"
]

ROLE_KEYWORDS = [
    "data", "analyst", "analytics", "bi", "sql", "power bi",
    "science", "scientist", "business intelligence", "machine learning"
]


def is_india_data_role(title: str, location: str) -> bool:
    t = (title or "").lower()
    loc = (location or "").lower()
    return any(c in loc for c in CITY_KEYWORDS) and any(r in t for r in ROLE_KEYWORDS)


def fetch_greenhouse():
    results = []
    for company in GREENHOUSE_COMPANIES:
        url = f"https://boards-api.greenhouse.io/v1/boards/{company}/jobs?content=true"
        try:
            resp = requests.get(url, timeout=15)
            if resp.status_code != 200:
                print(f"[Greenhouse:{company}] skipped ({resp.status_code})")
                continue

            jobs = resp.json().get("jobs", []) or []
            matched = 0
            for j in jobs:
                title = (j.get("title") or "").strip()
                location = (j.get("location") or {}).get("name") or ""
                if not is_india_data_role(title, location):
                    continue

                raw_id = j.get("id")
                if not raw_id:
                    continue

                results.append({
                    "job_id": f"gh_{company}_{raw_id}"[:64],
                    "title": title or "Unknown",
                    "company": company.title(),
                    "location": location or "India",
                    "salary_min": None,
                    "salary_max": None,
                    "description": (j.get("content") or "").strip() or None,
                    "created_at": j.get("updated_at"),
                    "url": j.get("absolute_url"),
                    "search_query": "ATS_Data_Roles",
                    "search_city": location[:50] or "India",
                    "contract_type": None,
                    "source": "greenhouse",
                })
                matched += 1

            print(f"[Greenhouse:{company}] Total: {len(jobs)} | Matched India data roles: {matched}")
        except requests.exceptions.RequestException as e:
            print(f"[Greenhouse:{company}] error: {e}")
        time.sleep(0.5)
    return results


def fetch_lever():
    results = []
    for company in LEVER_COMPANIES:
        url = f"https://api.lever.co/v0/postings/{company}?mode=json"
        try:
            resp = requests.get(url, timeout=15)
            if resp.status_code != 200:
                print(f"[Lever:{company}] skipped ({resp.status_code})")
                continue

            jobs = resp.json() if isinstance(resp.json(), list) else []
            matched = 0
            for j in jobs:
                title = (j.get("text") or "").strip()
                categories = j.get("categories") or {}
                location = (categories.get("location") or "").strip()
                if not is_india_data_role(title, location):
                    continue

                raw_id = j.get("id")
                if not raw_id:
                    continue

                created_ms = j.get("createdAt")
                created_iso = None
                if isinstance(created_ms, (int, float)):
                    created_iso = datetime.fromtimestamp(created_ms / 1000, tz=timezone.utc).isoformat()

                results.append({
                    "job_id": f"lv_{company}_{raw_id}"[:64],
                    "title": title or "Unknown",
                    "company": company.title(),
                    "location": location or "India",
                    "salary_min": None,
                    "salary_max": None,
                    "description": (j.get("descriptionPlain") or j.get("description") or "").strip() or None,
                    "created_at": created_iso,
                    "url": j.get("hostedUrl"),
                    "search_query": "ATS_Data_Roles",
                    "search_city": location[:50] or "India",
                    "contract_type": (categories.get("commitment") or "")[:50] or None,
                    "source": "lever",
                })
                matched += 1

            print(f"[Lever:{company}] Total: {len(jobs)} | Matched India data roles: {matched}")
        except requests.exceptions.RequestException as e:
            print(f"[Lever:{company}] error: {e}")
        time.sleep(0.5)
    return results


def save_raw_snapshot(jobs):
    raw_dir = Path("data/raw")
    raw_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_path = raw_dir / f"ats_expanded_{ts}.json"
    out_path.write_text(json.dumps(jobs, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved raw snapshot: {out_path}")


def save_to_postgres(jobs):
    if not jobs:
        print("No matching ATS jobs found.")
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
    print("--- Fetching Greenhouse ---")
    gh_jobs = fetch_greenhouse()
    print("\n--- Fetching Lever ---")
    lv_jobs = fetch_lever()
    all_jobs = gh_jobs + lv_jobs
    print(f"\nTotal matched across ATS boards: {len(all_jobs)} (Greenhouse: {len(gh_jobs)}, Lever: {len(lv_jobs)})")
    save_raw_snapshot(all_jobs)
    save_to_postgres(all_jobs)
