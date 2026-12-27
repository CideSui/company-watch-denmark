"""Tests for the SQLite schema in collector.shared.db."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from collector.shared.db import init_db, make_uid


def test_init_db_creates_contract_tables(tmp_path: Path) -> None:
    db_file = tmp_path / "watch.sqlite"
    conn = init_db(db_file)
    try:
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        }
        assert tables == {
            "companies",
            "postings",
            "snapshots",
            "labels",
            "events",
            "posting_texts",
            "posting_stack",
            "meta",
        }

        company_cols = {
            row["name"] for row in conn.execute("PRAGMA table_info(companies)").fetchall()
        }
        assert {"health_status", "consecutive_failures", "tracking_started"}.issubset(company_cols)

        posting_cols = {
            row["name"] for row in conn.execute("PRAGMA table_info(postings)").fetchall()
        }
        assert {
            "uid",
            "company_id",
            "source_job_id",
            "title",
            "title_norm",
            "url",
            "city",
            "ad_language",
            "work_mode",
            "published_date",
            "first_seen",
            "last_seen",
            "closed_date",
            "status",
            "is_initial",
            "repost_of",
            "text",
            "text_pending",
            "salary_text",
            "labels_version",
        }.issubset(posting_cols)
    finally:
        conn.close()


def test_uid_uniqueness_and_constraints(tmp_path: Path) -> None:
    conn = init_db(tmp_path / "watch.sqlite")
    try:
        conn.execute(
            """
            INSERT INTO companies (id, name, reader, vendor, source_json, important, robots_exception)
            VALUES ('terma', 'Terma', 'sap_xml', 'successfactors_classic', '{}', 1, 1)
            """
        )
        uid = make_uid("terma", "1179")
        assert uid == "terma:1179"

        conn.execute(
            """
            INSERT INTO postings (
                uid, company_id, source_job_id, title, title_norm, url, city,
                first_seen, last_seen, status, is_initial
            )
            VALUES (?, 'terma', '1179', 'Advanced Systems Engineer', 'advanced systems engineer',
                    'https://example.dk/1179', 'Lystrup', '2027-01-01', '2027-01-01', 'open', 1)
            """,
            (uid,),
        )

        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO postings (
                    uid, company_id, source_job_id, title, title_norm, url, city,
                    first_seen, last_seen, status, is_initial
                )
                VALUES (?, 'terma', '1179-dup', 'Duplicate', 'duplicate',
                        'https://example.dk/1179', 'Lystrup', '2027-01-01', '2027-01-01', 'open', 1)
                """,
                (uid,),
            )

        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO postings (
                    uid, company_id, source_job_id, title, title_norm, url, city,
                    first_seen, last_seen, status, is_initial
                )
                VALUES ('terma:other', 'terma', '1179', 'Same Source ID', 'same source id',
                        'https://example.dk/1179', 'Lystrup', '2027-01-01', '2027-01-01', 'open', 1)
                """
            )
    finally:
        conn.close()


def test_snapshots_labels_and_events_constraints(tmp_path: Path) -> None:
    conn = init_db(tmp_path / "watch.sqlite")
    try:
        conn.execute(
            """
            INSERT INTO companies (id, name, reader, vendor, source_json)
            VALUES ('terma', 'Terma', 'sap_xml', 'successfactors_classic', '{}')
            """
        )
        conn.execute(
            """
            INSERT INTO postings (
                uid, company_id, source_job_id, title, title_norm, url,
                first_seen, last_seen, status, is_initial
            )
            VALUES ('terma:1179', 'terma', '1179', 'Systems Engineer', 'systems engineer',
                    'https://example.dk/1179', '2027-01-01', '2027-01-01', 'open', 1)
            """
        )

        for idx, status in enumerate(["complete", "incomplete", "blocked", "error"]):
            conn.execute(
                """
                INSERT INTO snapshots (run_id, company_id, snapshot_date, started_at, reader, status)
                VALUES (?, 'terma', '2027-01-01', '2027-01-01T00:00:00Z', 'sap_xml', ?)
                """,
                (f"run-{idx}", status),
            )

        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO snapshots (run_id, company_id, snapshot_date, started_at, reader, status)
                VALUES ('run-bad', 'terma', '2027-01-01', '2027-01-01T00:00:00Z', 'sap_xml', 'unknown')
                """
            )

        conn.execute(
            """
            INSERT INTO labels (
                uid, role_family, level, danish, security_clearance, is_unsolicited,
                labels_version, updated_at
            )
            VALUES ('terma:1179', 'cyber-physical', 'senior', 'plus', 'yes', 0, '0.0', '2027-01-01T00:00:00Z')
            """
        )
        conn.execute(
            """
            INSERT INTO events (uid, company_id, snapshot_id, event_type, event_date)
            VALUES ('terma:1179', 'terma', 1, 'initial', '2027-01-01')
            """
        )

        # B1: 'not stated (no text)' must be rejected by DB
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO labels (
                    uid, role_family, level, danish, security_clearance, is_unsolicited,
                    labels_version, updated_at
                )
                VALUES ('terma:1179', 'non-IT', 'mid', 'not stated (no text)', 'no text', 0, '0.0', '2027-01-01T00:00:00Z')
                """
            )

        # B2: level='n/a' allowed only when is_unsolicited=1
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO labels (
                    uid, role_family, level, danish, security_clearance, is_unsolicited,
                    labels_version, updated_at
                )
                VALUES ('terma:1179', 'non-IT', 'n/a', 'no text', 'no text', 0, '0.0', '2027-01-01T00:00:00Z')
                """
            )

        conn.commit()
    finally:
        conn.close()
