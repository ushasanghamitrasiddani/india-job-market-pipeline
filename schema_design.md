# Day 9: Adzuna Job Table Design Note

Verified offline against `data/raw/adzuna_sample.json` (5 Hyderabad listings, 0 API calls).

## Target Table: `jobs`
Primary key: `job_id` (prevents duplicates across multiple search queries).

### Core Columns
| Column | JSON Path | Raw Python Type | Presence | SQL Type | Pandas Type | Nullable | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `job_id` | `id` | `str` | 5/5 | `VARCHAR(64)` PK | `string` | No | Keep as text |
| `title` | `title` | `str` | 5/5 | `TEXT` | `string` | No | Job title |
| `company` | `company.display_name` | `dict -> str` | 5/5 | `TEXT` | `string` | Yes | Extract safely with `.get()` |
| `location` | `location.display_name` | `dict -> str` | 5/5 | `TEXT` | `string` | Yes | `location.area` is a `[country, state, city]` list |
| `salary_min` | `salary_min` | `int` | 1/5 | `NUMERIC(12, 2)` | `float64` | Yes | Mostly absent; convert `0` placeholders to `NULL` |
| `salary_max` | `salary_max` | `int` | 1/5 | `NUMERIC(12, 2)` | `float64` | Yes | Example in `results[0]`: `800000` |
| `description` | `description` | `str` | 5/5 | `TEXT` | `string` | Yes | Clean stray CSS/HTML during transformation |
| `created_at` | `created` | `str` | 5/5 | `TIMESTAMP` | `datetime64[ns]` | Yes | Parse from string; mixed posting ages observed |
| `url` | `redirect_url` | `str` | 5/5 | `TEXT` | `string` | Yes | Tracking URL (`utm_source`, not `app_key`) |

### Optional Metadata Columns
| Column | Source / JSON Path | Raw Python Type | Presence | SQL Type | Nullable | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `search_query` | `what` param | Script input | — | `VARCHAR(64)` | No | `"data analyst"`, `"SQL"`, or `"Power BI"` |
| `search_city` | `where` param | Script input | — | `VARCHAR(64)` | No | `"Hyderabad"`, `"Bangalore"`, or `"Pune"` |
| `salary_is_predicted` | `salary_is_predicted` | `str` | 5/5 | `BOOLEAN` | Yes | Convert string flag to boolean |
| `contract_type` | `contract_type` | Optional | 1/5 | `VARCHAR(50)` | Yes | Missing from `results[0]`; read with `.get()` |
| `contract_time` | `contract_time` | `str` | 4/5 | `VARCHAR(50)` | Yes | Optional in API |
| `category_label` | `category.label` | `dict -> str` | 5/5 | `VARCHAR(100)` | Yes | Optional job category |
| `fetched_at` | Script clock | Script timestamp | — | `TIMESTAMP` | No | Time when collector fetched the row |

### Skipped Fields
- `__CLASS__` (internal Adzuna metadata, 5/5)
- `adref` (internal reference string, 5/5)
- `latitude` / `longitude` (`float`, 5/5 — omit unless mapping later)

## Planned Search Grid (3 x 3 = 9 combinations)
- **Queries (`what`):** `"data analyst"`, `"SQL"`, `"Power BI"`
- **Cities (`where`):** `"Hyderabad"`, `"Bangalore"`, `"Pune"`
- **Endpoint:** India (`in`)
- **Quota note:** Pending activation limits (5/min, 25/day, 25/month) — pace requests with `time.sleep(15)` and hold off on daily scheduled runs until full access activates.
