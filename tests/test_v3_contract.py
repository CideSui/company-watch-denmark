"""Tests for Data Contract v3, reset, 72h guard, due-check, and replay PII audit."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from collector.engine import apply_company_read
from collector.readers.base import NormalizedPosting, ReadResult
from collector.readers.common import (
    extract_apply_deadline,
    extract_employment_type,
    is_foreign_based_in_title,
    normalize_city_and_region,
    sanitize_source_extra,
)
from collector.reset import reset_for_go_live
from collector.run import is_collection_due, run_collection
from collector.shared.config import CompanyConfig, load_config
from collector.shared.db import init_db

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = REPO_ROOT / "fixtures"


def test_b1_foreign_based_in_title_dropped_across_engine() -> None:
    assert is_foreign_based_in_title("Service Manager ECSA - Based in Brazil") is True
    assert is_foreign_based_in_title("Cloud Engineer - Based in Copenhagen") is False
    assert is_foreign_based_in_title("Systems Engineer (Based in Denmark)") is False

    co = CompanyConfig(
        id="acme",
        name="Acme",
        important=False,
        reader="workday",
        vendor="workday",
        source={"host": "x", "tenant": "t", "sites": ["s"]},
    )
    conn = init_db(":memory:")
    res = ReadResult(
        status="complete",
        postings=[
            NormalizedPosting(
                source_job_id="1",
                title="Service Manager ECSA - Based in Brazil",
                url="https://example.com/1",
                city="Tinglev",
                country="Denmark",
                published_date=None,
                work_mode="no text",
                work_mode_source=None,
                text=None,
            ),
            NormalizedPosting(
                source_job_id="2",
                title="Embedded Engineer - Based in Denmark",
                url="https://example.com/2",
                city="Soeborg",
                country="Denmark",
                published_date=None,
                work_mode="no text",
                work_mode_source=None,
                text="Apply by 15 January 2027. Full-time role in Søborg and Ballerup.",
            ),
        ],
    )
    summary = apply_company_read(conn, co, res, snapshot_date="2027-01-05", run_id="r1")
    assert summary.open_count == 1
    row = conn.execute("SELECT * FROM postings WHERE uid = 'acme:2'").fetchone()
    assert row["city_norm"] == "Søborg"
    assert row["region"] == "Hovedstaden"
    assert json.loads(row["cities"]) == ["Søborg", "Ballerup"]
    assert row["apply_deadline"] == "2027-01-15"
    assert row["employment_type"] == "full-time"
    conn.close()


def test_d4_posting_texts_versioning_same_vs_changed_text() -> None:
    co = CompanyConfig(
        id="acme",
        name="Acme",
        important=False,
        reader="rss",
        vendor="teamtailor",
        source={"feed": "https://example.com/jobs.rss"},
    )
    conn = init_db(":memory:")

    def _make_res(txt: str) -> ReadResult:
        return ReadResult(
            status="complete",
            postings=[
                NormalizedPosting(
                    source_job_id="42",
                    title="Software Engineer",
                    url="https://example.com/42",
                    city="Aarhus",
                    country="Denmark",
                    published_date="2027-01-01",
                    work_mode="hybrid",
                    work_mode_source="text",
                    text=txt,
                )
            ],
        )

    apply_company_read(conn, co, _make_res("Version one text."), snapshot_date="2027-01-01", run_id="r1")
    apply_company_read(conn, co, _make_res("Version one text."), snapshot_date="2027-01-04", run_id="r2")
    rows1 = conn.execute("SELECT version, text FROM posting_texts WHERE uid = 'acme:42' ORDER BY version").fetchall()
    assert [(r["version"], r["text"]) for r in rows1] == [(1, "Version one text.")]

    apply_company_read(conn, co, _make_res("Version two updated text."), snapshot_date="2027-01-07", run_id="r3")
    rows2 = conn.execute("SELECT version, text FROM posting_texts WHERE uid = 'acme:42' ORDER BY version").fetchall()
    assert [(r["version"], r["text"]) for r in rows2] == [
        (1, "Version one text."),
        (2, "Version two updated text."),
    ]
    latest_text = conn.execute("SELECT text FROM postings WHERE uid = 'acme:42'").fetchone()[0]
    assert latest_text == "Version two updated text."
    conn.close()


def test_d2_d3_d5_helpers_sanitize_deadline_employment_city() -> None:
    extra = sanitize_source_extra(
        {
            "department": "R&D",
            "contact_person": "Jane Doe",
            "recruiter": "Bob",
            "email": "hr@example.com",
            "phone": "+45 12 34 56 78",
            "description": "<p>Duplicate HTML</p>",
            "note": "Write to jobs@example.com or call +45 87654321",
        }
    )
    assert extra is not None
    assert "contact_person" not in extra and "recruiter" not in extra and "description" not in extra
    assert "jobs@example.com" not in extra["note"]
    assert "87654321" not in extra["note"]

    assert extract_apply_deadline("Ansøgningsfrist: 15. januar 2027") == "2027-01-15"
    assert extract_apply_deadline("Please apply by 2027-02-01.") == "2027-02-01"
    assert extract_employment_type("Student Worker, IT (15 hours per week)", None) == "student"

    c_norm, reg, cities = normalize_city_and_region("Bronshoj")
    assert c_norm == "Brønshøj" and reg == "Hovedstaden" and cities == ["Brønshøj"]


def test_d7_full_replay_db_contains_no_emails_or_phones(tmp_path: Path) -> None:
    db_path = tmp_path / "pii_audit.sqlite"
    _, code = run_collection(
        snapshot_date="2026-12-08",
        db_path=db_path,
        replay_dir=FIXTURES_DIR,
        fallback_fixtures=True,
    )
    assert code == 0

    email_re = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
    intl_phone_re = re.compile(r"\+\s*\d{1,3}(?:[\s.-]*\d){6,12}")

    conn = sqlite3.connect(str(db_path))
    for uid, text, extra in conn.execute("SELECT uid, text, source_extra FROM postings").fetchall():
        for col_val in (text, extra):
            if not col_val:
                continue
            assert not email_re.search(col_val), f"Email leaked in {uid}"
            assert not intl_phone_re.search(col_val), f"Phone leaked in {uid}"
    for uid, text in conn.execute("SELECT uid, text FROM posting_texts").fetchall():
        assert not email_re.search(text), f"Email leaked in posting_texts {uid}"
        assert not intl_phone_re.search(text), f"Phone leaked in posting_texts {uid}"
    conn.close()


def test_c3_e1_e4_reset_preserves_72h_guard_and_due_check(tmp_path: Path) -> None:
    db_path = tmp_path / "watch.sqlite"
    archive_path = tmp_path / "watch.dryrun-2026.sqlite"
    t_recent = datetime(2026, 12, 31, 10, 0, tzinfo=timezone.utc)

    conn = init_db(db_path)
    cfg = load_config(REPO_ROOT / "companies.yaml")
    terma = next(c for c in cfg.companies if c.id == "terma")
    apply_company_read(
        conn,
        terma,
        ReadResult(status="complete", requests=1, postings=[]),
        snapshot_date="2026-12-31",
        run_id="r-dry",
        timestamp=t_recent.strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
    conn.close()

    stats = reset_for_go_live(db_path, archive_path, confirm=True)
    assert archive_path.is_file()
    assert stats["preserved_robots_guards"] == 1

    new_conn = sqlite3.connect(str(db_path))
    new_conn.row_factory = sqlite3.Row
    assert new_conn.execute("SELECT COUNT(*) FROM postings").fetchone()[0] == 0
    assert new_conn.execute("SELECT value FROM meta WHERE key = 'is_dryrun'").fetchone()[0] == "0"
    assert new_conn.execute("SELECT last_request_at FROM companies WHERE id = 'terma'").fetchone()[0] == t_recent.strftime("%Y-%m-%dT%H:%M:%SZ")
    new_conn.close()

    # E1: Within 72h of 31 Dec fetch, 1 Jan run must skip Terma and leave tracking_started NULL
    summaries, _ = run_collection(
        snapshot_date="2027-01-01",
        db_path=db_path,
        company_ids=["terma"],
        now_utc=t_recent + timedelta(hours=24),
    )
    assert summaries == []

    # E4: All-error snapshot must still count as due the next day
    due_db = tmp_path / "due.sqlite"
    d_conn = init_db(due_db)
    apply_company_read(
        d_conn,
        terma,
        ReadResult(status="error", requests=1, http_status=500, error="HTTP 500"),
        snapshot_date="2027-01-02",
        run_id="r-err",
        timestamp="2027-01-02T05:17:00Z",
    )
    d_conn.close()
    due, _ = is_collection_due(due_db, now_utc=datetime(2027, 1, 3, 5, 17, tzinfo=timezone.utc))
    assert due is True


def test_portal_also_tracked_uid_matching() -> None:
    conn = init_db(":memory:")
    emp_co = CompanyConfig(
        id="acme-robotics",
        name="BlinkTroll Robotics",
        important=False,
        reader="schema_page",
        vendor="hitalento",
        source={"listing": "https://example.com"},
    )
    portal_co = CompanyConfig(
        id="portal-robotic-careers",
        name="Robotics Cluster Portal",
        important=False,
        reader="schema_page",
        vendor="robotic_careers_html",
        source={"listing": "https://robotic-careers.com/"},
        source_kind="portal",
    )
    apply_company_read(
        conn,
        emp_co,
        ReadResult(
            status="complete",
            postings=[
                NormalizedPosting(
                    source_job_id="10",
                    title="Electronics Engineer",
                    url="https://example.com/jobs/10",
                    city="Odense",
                    country="Denmark",
                    published_date=None,
                    work_mode="no text",
                    work_mode_source=None,
                    text=None,
                )
            ],
        ),
        snapshot_date="2027-01-05",
        run_id="r1",
    )
    apply_company_read(
        conn,
        portal_co,
        ReadResult(
            status="complete",
            postings=[
                NormalizedPosting(
                    source_job_id="365215",
                    title="Electronics Engineer",
                    url="https://recruit.hr-on.com/redirectjob.php?jobpostid=365215",
                    city="Odense",
                    country="Denmark",
                    published_date=None,
                    work_mode="no text",
                    work_mode_source=None,
                    text=None,
                    employer_name="BlinkTroll Robotics",
                )
            ],
        ),
        snapshot_date="2027-01-05",
        run_id="r1",
    )
    row = conn.execute(
        "SELECT employer_name, also_tracked_uid FROM postings WHERE uid = 'portal-robotic-careers:365215'"
    ).fetchone()
    assert row["employer_name"] == "BlinkTroll Robotics"
    assert row["also_tracked_uid"] == "acme-robotics:10"
    conn.close()
