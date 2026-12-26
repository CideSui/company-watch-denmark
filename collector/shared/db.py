"""SQLite schema and connection helpers for Company Watch Denmark (plain SQL, no ORM)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS companies (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    company_group TEXT NOT NULL DEFAULT 'A' CHECK (company_group IN ('A', 'C')),
    important INTEGER NOT NULL DEFAULT 0 CHECK (important IN (0, 1)),
    reader TEXT NOT NULL CHECK (
        reader IN ('sap_xml', 'sap_sitemap', 'workday', 'rss', 'json_api', 'schema_page')
    ),
    vendor TEXT NOT NULL,
    source_json TEXT NOT NULL,
    brand_filter TEXT,
    robots_exception INTEGER NOT NULL DEFAULT 0 CHECK (robots_exception IN (0, 1)),
    evidence_url TEXT,
    tracking_started TEXT,
    health_status TEXT NOT NULL DEFAULT 'ok' CHECK (health_status IN ('ok', 'red')),
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    last_request_at TEXT,
    source_kind TEXT NOT NULL DEFAULT 'company' CHECK (source_kind IN ('company', 'portal'))
);

CREATE TABLE IF NOT EXISTS postings (
    uid TEXT PRIMARY KEY CHECK (instr(uid, ':') > 1),
    company_id TEXT NOT NULL REFERENCES companies(id),
    source_job_id TEXT NOT NULL,
    title TEXT NOT NULL,
    title_norm TEXT NOT NULL,
    url TEXT NOT NULL,
    city TEXT NOT NULL DEFAULT '',
    city_norm TEXT NOT NULL DEFAULT '',
    region TEXT NOT NULL DEFAULT 'unknown' CHECK (
        region IN ('Hovedstaden', 'Sjælland', 'Syddanmark', 'Midtjylland', 'Nordjylland', 'unknown')
    ),
    cities TEXT NOT NULL DEFAULT '[]',
    ad_language TEXT NOT NULL DEFAULT 'no text' CHECK (ad_language IN ('da', 'en', 'no text')),
    work_mode TEXT NOT NULL DEFAULT 'no text' CHECK (
        work_mode IN ('remote', 'hybrid', 'on-site', 'not stated', 'no text')
    ),
    work_mode_source TEXT CHECK (work_mode_source IN ('feed', 'text') OR work_mode_source IS NULL),
    published_date TEXT,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    missing_streak INTEGER NOT NULL DEFAULT 0,
    closed_date TEXT,
    status TEXT NOT NULL CHECK (status IN ('open', 'closed')),
    is_initial INTEGER NOT NULL DEFAULT 0 CHECK (is_initial IN (0, 1)),
    repost_of TEXT REFERENCES postings(uid),
    text TEXT,
    text_pending INTEGER NOT NULL DEFAULT 0 CHECK (text_pending IN (0, 1)),
    source_extra TEXT,
    apply_deadline TEXT,
    employment_type TEXT NOT NULL DEFAULT 'unknown' CHECK (
        employment_type IN ('full-time', 'part-time', 'temporary', 'student', 'unknown')
    ),
    salary_text TEXT,
    labels_version TEXT,
    employer_name TEXT,
    also_tracked_uid TEXT REFERENCES postings(uid),
    UNIQUE (company_id, source_job_id)
);

CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    company_id TEXT NOT NULL REFERENCES companies(id),
    snapshot_date TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    reader TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('complete', 'incomplete', 'blocked', 'error')),
    failure_reason TEXT,
    http_status INTEGER,
    requests_count INTEGER NOT NULL DEFAULT 0,
    bytes_downloaded INTEGER NOT NULL DEFAULT 0,
    elapsed_seconds REAL NOT NULL DEFAULT 0.0,
    postings_found INTEGER NOT NULL DEFAULT 0,
    open_count INTEGER NOT NULL DEFAULT 0,
    opened_count INTEGER NOT NULL DEFAULT 0,
    closed_count INTEGER NOT NULL DEFAULT 0,
    reopened_count INTEGER NOT NULL DEFAULT 0,
    repost_count INTEGER NOT NULL DEFAULT 0,
    message TEXT,
    pending_postings_json TEXT,
    UNIQUE (run_id, company_id)
);

CREATE TABLE IF NOT EXISTS labels (
    uid TEXT PRIMARY KEY REFERENCES postings(uid) ON DELETE CASCADE,
    role_family TEXT NOT NULL CHECK (
        role_family IN (
            'software',
            'embedded',
            'hardware',
            'cyber-physical',
            'test',
            'other IT',
            'non-IT'
        )
    ),
    level TEXT NOT NULL CHECK (
        level IN ('student', 'intern', 'graduate', 'junior', 'mid', 'senior', 'lead', 'n/a')
    ),
    danish TEXT NOT NULL CHECK (
        danish IN (
            'required',
            'plus',
            'not required',
            'not stated',
            'no text'
        )
    ),
    security_clearance TEXT NOT NULL CHECK (security_clearance IN ('yes', 'no', 'no text')),
    degree TEXT NOT NULL DEFAULT 'not mentioned' CHECK (
        degree IN (
            'not mentioned',
            'computer science',
            'engineering',
            'computer science + engineering',
            'other',
            'no text'
        )
    ),
    is_unsolicited INTEGER NOT NULL DEFAULT 0 CHECK (is_unsolicited IN (0, 1)),
    labels_version TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK ((is_unsolicited = 1 AND level = 'n/a') OR (is_unsolicited = 0 AND level != 'n/a'))
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uid TEXT NOT NULL REFERENCES postings(uid),
    company_id TEXT NOT NULL REFERENCES companies(id),
    snapshot_id INTEGER REFERENCES snapshots(id),
    event_type TEXT NOT NULL CHECK (
        event_type IN ('initial', 'opened', 'closed', 'reopened', 'repost')
    ),
    event_date TEXT NOT NULL,
    related_uid TEXT REFERENCES postings(uid),
    note TEXT
);

CREATE TABLE IF NOT EXISTS posting_texts (
    uid TEXT NOT NULL REFERENCES postings(uid) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    captured_on TEXT NOT NULL,
    text_hash TEXT NOT NULL,
    text TEXT NOT NULL,
    PRIMARY KEY (uid, version)
);

CREATE TABLE IF NOT EXISTS posting_stack (
    uid TEXT NOT NULL REFERENCES postings(uid) ON DELETE CASCADE,
    term TEXT NOT NULL,
    dictionary_version TEXT NOT NULL,
    PRIMARY KEY (uid, term)
);

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_postings_company_status ON postings(company_id, status);
CREATE INDEX IF NOT EXISTS idx_postings_company_title_norm ON postings(company_id, title_norm);
CREATE INDEX IF NOT EXISTS idx_snapshots_company_date ON snapshots(company_id, snapshot_date);
CREATE INDEX IF NOT EXISTS idx_events_company_date ON events(company_id, event_date);
CREATE INDEX IF NOT EXISTS idx_posting_stack_term ON posting_stack(term);
"""


def make_uid(company_id: str, source_job_id: str) -> str:
    """Build the canonical posting uid '<company_id>:<source_job_id>'."""
    if not company_id or ":" in company_id:
        raise ValueError(f"Invalid company_id for uid: {company_id!r}")
    if not source_job_id:
        raise ValueError("source_job_id must be non-empty")
    return f"{company_id}:{source_job_id}"


def connect_db(db_path: str | Path) -> sqlite3.Connection:
    """Open a SQLite connection with Row factory and foreign keys enabled."""
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def ensure_schema_migrations(conn: sqlite3.Connection) -> None:
    """Add Round 2 columns to pre-existing databases if missing."""
    migrations = {
        "companies": {
            "health_status": "TEXT NOT NULL DEFAULT 'ok' CHECK (health_status IN ('ok', 'red'))",
            "consecutive_failures": "INTEGER NOT NULL DEFAULT 0",
            "last_request_at": "TEXT",
            "source_kind": "TEXT NOT NULL DEFAULT 'company'",
        },
        "postings": {
            "text_pending": "INTEGER NOT NULL DEFAULT 0 CHECK (text_pending IN (0, 1))",
            "city_norm": "TEXT NOT NULL DEFAULT ''",
            "region": "TEXT NOT NULL DEFAULT 'unknown'",
            "cities": "TEXT NOT NULL DEFAULT '[]'",
            "source_extra": "TEXT",
            "apply_deadline": "TEXT",
            "employment_type": "TEXT NOT NULL DEFAULT 'unknown'",
            "employer_name": "TEXT",
            "also_tracked_uid": "TEXT",
        },
        "snapshots": {
            "pending_postings_json": "TEXT",
        },
        "labels": {
            "degree": "TEXT NOT NULL DEFAULT 'not mentioned'",
        },
    }
    for table, cols in migrations.items():
        existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        for col, col_def in cols.items():
            if col not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_def}")


def init_db(db_path: str | Path) -> sqlite3.Connection:
    """Create parent directories if needed, initialize all contract tables, and return connection."""
    target = str(db_path)
    if target != ":memory:":
        Path(target).parent.mkdir(parents=True, exist_ok=True)
    conn = connect_db(target)
    conn.executescript(SCHEMA_SQL)
    ensure_schema_migrations(conn)
    conn.commit()
    return conn
