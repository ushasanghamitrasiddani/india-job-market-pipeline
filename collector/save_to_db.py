from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import psycopg2
from dotenv import load_dotenv

load_dotenv()

DB_HOST = os.getenv("PG_HOST", "localhost").strip()
DB_PORT = int(os.getenv("PG_PORT", "5432").strip())
DB_NAME = os.getenv("PG_NAME", "job_tracker").strip()
DB_USER = os.getenv("PG_USER", "postgres").strip()
DB_PASSWORD = os.getenv("PG_PASSWORD")

if not DB_PASSWORD:
    raise ValueError("Missing PG_PASSWORD in .env file.")

UPSERT_SQL = """
INSERT INTO jobs (
    job_id,
    title,
    company,
    location,
    salary_min,
    salary_max,
    description,
    created_at,
    url,
    search_query,
    search_city,
    salary_is_predicted,
    contract_type,
    contract_time,
    category_label,
    first_seen_date,
    last_seen_date,
    fetched_at
) VALUES (
    %(job_id)s,
    %(title)s,
    %(company)s,
    %(location)s,
    %(salary_min)s,
    %(salary_max)s,
    %(description)s,
    %(created_at)s,
    %(url)s,
    %(search_query)s,
    %(search_city)s,
    %(salary_is_predicted)s,
    %(contract_type)s,
    %(contract_time)s,
    %(category_label)s,
    CURRENT_DATE,
    CURRENT_DATE,
    %(fetched_at)s
)
ON CONFLICT (job_id) DO UPDATE SET
    last_seen_date      = CURRENT_DATE,
    fetched_at          = EXCLUDED.fetched_at,
    title               = EXCLUDED.title,
    company             = EXCLUDED.company,
    location            = EXCLUDED.location,
    salary_min          = COALESCE(EXCLUDED.salary_min, jobs.salary_min),
    salary_max          = COALESCE(EXCLUDED.salary_max, jobs.salary_max),
    description         = EXCLUDED.description,
    url                 = EXCLUDED.url,
    salary_is_predicted = COALESCE(EXCLUDED.salary_is_predicted, jobs.salary_is_predicted),
    contract_type       = COALESCE(EXCLUDED.contract_type, jobs.contract_type),
    contract_time       = COALESCE(EXCLUDED.contract_time, jobs.contract_time),
    category_label      = COALESCE(EXCLUDED.category_label, jobs.category_label)
RETURNING (xmax = 0) AS inserted;
"""


def get_snapshot_path():
    """Use a CLI path if provided, otherwise pick the latest Day 11 snapshot."""
    if len(sys.argv) > 1:
        return Path(sys.argv[1])

    raw_dir = Path("data/raw")
    snapshots = sorted(raw_dir.glob("adzuna_run_*.json"))
    if not snapshots:
        raise FileNotFoundError(
            "No adzuna_run_*.json snapshot found in data/raw/. Run collector/fetch_jobs.py first."
        )
    return snapshots[-1]


def clean_salary(value):
    """Convert missing values and Adzuna's 0 placeholder to None (SQL NULL)."""
    if value is None or value == "":
        return None
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return None
    return amount if amount > 0 else None


def parse_bool(value):
    """Convert Adzuna flags like '0'/'1' into Python booleans."""
    if isinstance(value, bool):
        return value
    if value in (1, "1", "true", "True"):
        return True
    if value in (0, "0", "false", "False"):
        return False
    return None


def parse_timestamp(value):
    """Parse ISO 8601 UTC strings (ending in 'Z') for TIMESTAMPTZ columns."""
    if not value or not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def transform_job(raw_job):
    """Flatten one raw Adzuna JSON dict into parameters matching the jobs table."""
    raw_id = raw_job.get("id")
    if raw_id is None or str(raw_id).strip() == "":
        return None

    title = (raw_job.get("title") or "").strip()
    if not title:
        return None

    company = ((raw_job.get("company") or {}).get("display_name") or "").strip() or None
    location = ((raw_job.get("location") or {}).get("display_name") or "").strip() or None
    category_label = ((raw_job.get("category") or {}).get("label") or "").strip() or None
    if category_label:
        category_label = category_label[:100]

    contract_type = (raw_job.get("contract_type") or "").strip() or None
    if contract_type:
        contract_type = contract_type[:50]

    contract_time = (raw_job.get("contract_time") or "").strip() or None
    if contract_time:
        contract_time = contract_time[:50]

    fetched_at = parse_timestamp(raw_job.get("_fetched_at")) or datetime.now(timezone.utc)

    return {
        "job_id": str(raw_id).strip(),
        "title": title,
        "company": company,
        "location": location,
        "salary_min": clean_salary(raw_job.get("salary_min")),
        "salary_max": clean_salary(raw_job.get("salary_max")),
        "description": (raw_job.get("description") or "").strip() or None,
        "created_at": parse_timestamp(raw_job.get("created")),
        "url": (raw_job.get("redirect_url") or "").strip() or None,
        "search_query": (raw_job.get("_search_query") or "unknown").strip()[:64],
        "search_city": (raw_job.get("_search_city") or "unknown").strip()[:64],
        "salary_is_predicted": parse_bool(raw_job.get("salary_is_predicted")),
        "contract_type": contract_type,
        "contract_time": contract_time,
        "category_label": category_label,
        "fetched_at": fetched_at,
    }


def save_jobs_to_db(raw_jobs):
    """Upsert raw Adzuna job dicts into PostgreSQL jobs table without duplicates."""
    inserted_count = 0
    updated_count = 0
    skipped_count = 0
    conn = None

    try:
        conn = psycopg2.connect(
            host=DB_HOST,
            port=DB_PORT,
            dbname=DB_NAME,
            user=DB_USER,
            password=DB_PASSWORD,
        )
        with conn:
            with conn.cursor() as cur:
                for raw_job in raw_jobs:
                    record = transform_job(raw_job)
                    if record is None:
                        skipped_count += 1
                        continue

                    cur.execute(UPSERT_SQL, record)
                    was_inserted = cur.fetchone()[0]
                    if was_inserted:
                        inserted_count += 1
                    else:
                        updated_count += 1

                cur.execute("SELECT COUNT(*) FROM jobs;")
                total_rows = cur.fetchone()[0]

        return inserted_count, updated_count, skipped_count, total_rows
    finally:
        if conn is not None:
            conn.close()


if __name__ == "__main__":
    snapshot_path = get_snapshot_path()
    print(f"Loading jobs from: {snapshot_path}")

    with snapshot_path.open("r", encoding="utf-8") as f:
        payload = json.load(f)

    jobs_list = payload if isinstance(payload, list) else payload.get("results", [])

    try:
        inserted, updated, skipped, total = save_jobs_to_db(jobs_list)
    except psycopg2.OperationalError as exc:
        raise SystemExit(
            f"Database connection failed: {exc}\n"
            "Check PG_HOST, PG_PORT, PG_NAME, PG_USER, and PG_PASSWORD in .env, "
            "and confirm PostgreSQL is running."
        )

    print("=" * 45)
    print(f"Records read from file : {len(jobs_list)}")
    print(f"Inserted (new)         : {inserted}")
    print(f"Updated (existing)     : {updated}")
    print(f"Skipped (missing key)  : {skipped}")
    print(f"Total rows in `jobs`   : {total}")
    print("=" * 45)