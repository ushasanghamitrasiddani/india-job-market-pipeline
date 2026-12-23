-- Day 10: PostgreSQL setup for the India Job Market Pipeline
-- Run this script while connected to the `job_tracker` database.
-- Create the database first in pgAdmin (or run separately):
-- CREATE DATABASE job_tracker;

CREATE TABLE IF NOT EXISTS jobs (
    -- Core job fields (verified offline from data/raw/adzuna_sample.json on Day 9)
    job_id              VARCHAR(64)    PRIMARY KEY,
    title               TEXT           NOT NULL,
    company             TEXT,
    location            TEXT,
    salary_min          NUMERIC(12, 2),
    salary_max          NUMERIC(12, 2),
    description         TEXT,
    created_at          TIMESTAMPTZ,
    url                 TEXT,

    -- Search & optional Adzuna metadata
    search_query        VARCHAR(64)    NOT NULL,
    search_city         VARCHAR(64)    NOT NULL,
    salary_is_predicted BOOLEAN,
    contract_type       VARCHAR(50),
    contract_time       VARCHAR(50),
    category_label      VARCHAR(100),

    -- Daily tracking dates (Day 10 requirement)
    first_seen_date     DATE           NOT NULL DEFAULT CURRENT_DATE,
    last_seen_date      DATE           NOT NULL DEFAULT CURRENT_DATE,

    -- Optional fetch timestamp (from Day 9 design)
    fetched_at          TIMESTAMPTZ    NOT NULL DEFAULT NOW()
);
