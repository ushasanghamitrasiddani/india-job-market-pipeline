import os
import json
from datetime import date, datetime, timezone
from pathlib import Path

import requests
import psycopg2
from bs4 import BeautifulSoup
from dotenv import load_dotenv

load_dotenv()

COMPANIES = ["stripe", "databricks", "rubrik"]
CITY_KEYWORDS = ["india", "hyderabad", "bangalore", "bengaluru", "pune"]
ROLE_KEYWORDS = ["data", "analyst", "analytics", "bi", "sql"]


def clean_html(raw_html: str) -> str:
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "html.parser")
    return " ".join(soup.get_text(" ").split())


def fetch_greenhouse_jobs():
    all_jobs = []
    for company in COMPANIES:
        url = f"https://boards-api.greenhouse.io/v1/boards/{company}/jobs?content=true"
        try:
            resp = requests.get(url, timeout=20)
            if resp.status_code != 200:
                print(f"[{company}] skipped (status {resp.status_code})")
                continue

            jobs = resp.json().get("jobs", [])
            matched = 0

            for j in jobs:
                loc = j.get("location", {}).get("name", "")
                title = j.get("title", "")

                if any(c in loc.lower() for c in CITY_KEYWORDS) and any(
                    k in title.lower() for k in ROLE_KEYWORDS
                ):
                    all_jobs.append(
                        {
                            "job_id": f"greenhouse_{company}_{j['id']}",
                            "title": title,
                            "company": company.title(),
                            "location": loc,
                            "description": clean_html(j.get("content", "")),
                            "url": j.get("absolute_url"),
                            "created_at": j.get("updated_at"),
                            "source": "greenhouse",
                        }
                    )
                    matched += 1

            print(f"[{company}] Total: {len(jobs)} | Matched India data roles: {matched}")
        except requests.exceptions.RequestException as e:
            print(f"[{company}] error: {e}")

    return all_jobs


def save_raw_snapshot(jobs):
    raw_dir = Path("data/raw")
    raw_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_path = raw_dir / f"greenhouse_run_{ts}.json"
    out_path.write_text(json.dumps(jobs, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved raw snapshot: {out_path}")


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
            job_id, title, company, location, description,
            url, created_at, search_query, search_city,
            first_seen_date, last_seen_date, fetched_at, source
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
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
                j["job_id"],
                j["title"],
                j["company"],
                j["location"],
                j["description"],
                j["url"],
                j["created_at"],
                "greenhouse_board",
                j["location"][:64],
                today,
                today,
                now,
                j["source"],
            ),
        )

    conn.commit()
    cur.execute("SELECT source, COUNT(*) FROM jobs GROUP BY source ORDER BY source;")
    print("Sources in jobs table now:", cur.fetchall())
    cur.close()
    conn.close()


if __name__ == "__main__":
    fetched_jobs = fetch_greenhouse_jobs()
    save_raw_snapshot(fetched_jobs)
    save_to_postgres(fetched_jobs)
