"""Tests for Round 7 Part A: go-live reset guards, archive safety, empty site, initial snapshot, force guard."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from collector.engine import apply_company_read, upsert_company
from collector.publish import publish_site
from collector.readers.base import NormalizedPosting, ReadResult
from collector.reset import reset_for_go_live
from collector.run import can_force_run, is_collection_due
from collector.shared.config import CompanyConfig, load_config
from collector.shared.db import init_db

REPO_ROOT = Path(__file__).resolve().parent.parent


def _make_dryrun_db(db_path: Path, *, is_dryrun: str = "1") -> None:
    cfg = load_config(REPO_ROOT / "companies.yaml")
    conn = init_db(db_path)
    try:
        with conn:
            conn.execute(
                "INSERT OR REPLACE INTO meta (key, value) VALUES ('is_dryrun', ?)",
                (is_dryrun,),
            )
            co = cfg.companies[0]
            upsert_company(conn, co)
            conn.execute(
                "UPDATE companies SET last_request_at = ? WHERE id = ?",
                ("2026-12-30T10:00:00Z", co.id),
            )
            res = ReadResult(
                status="complete",
                http_status=200,
                requests=1,
                postings=[
                    NormalizedPosting(
                        source_job_id="1001",
                        title="Software Engineer",
                        url="https://example.com/1001",
                        city="Copenhagen",
                        country="Denmark",
                        published_date=None,
                        work_mode="not stated",
                        work_mode_source=None,
                        text="Python developer role in Copenhagen.",
                    )
                ],
            )
            apply_company_read(conn, co, res, snapshot_date="2026-12-26", run_id="r1")
    finally:
        conn.close()


def test_a2_scheduled_reset_safety(tmp_path: Path) -> None:
    db = tmp_path / "watch.sqlite"
    archive = tmp_path / "watch.dryrun-2026.sqlite"
    _make_dryrun_db(db, is_dryrun="1")

    # Before 31 Dec 2026 -> no-op
    res_early = reset_for_go_live(
        db,
        archive,
        scheduled=True,
        now_utc=datetime(2026, 12, 30, 20, 0, tzinfo=timezone.utc),
    )
    assert res_early["did_reset"] is False
    assert not archive.exists()

    # On 31 Dec 2026 with is_dryrun=1 -> resets
    res_ok = reset_for_go_live(
        db,
        archive,
        scheduled=True,
        now_utc=datetime(2026, 12, 31, 19, 43, tzinfo=timezone.utc),
    )
    assert res_ok["did_reset"] is True
    assert res_ok["archived_postings"] == 1
    assert archive.is_file()

    # On 31 Dec 2027 with is_dryrun=0 -> no-op (does not wipe live DB)
    res_2027 = reset_for_go_live(
        db,
        tmp_path / "archive2.sqlite",
        scheduled=True,
        now_utc=datetime(2027, 12, 31, 19, 43, tzinfo=timezone.utc),
    )
    assert res_2027["did_reset"] is False

    # Manual reset refused when is_dryrun != '1'
    with pytest.raises(ValueError, match="is_dryrun"):
        reset_for_go_live(db, tmp_path / "archive3.sqlite", confirm=True)


def test_a3_fallback_reset_safety(tmp_path: Path) -> None:
    db = tmp_path / "watch.sqlite"
    archive = tmp_path / "watch.dryrun-2026.sqlite"
    _make_dryrun_db(db, is_dryrun="1")

    # Before 1 Jan 2027 -> no-op
    res_before = reset_for_go_live(
        db,
        archive,
        fallback=True,
        now_utc=datetime(2026, 12, 31, 23, 59, tzinfo=timezone.utc),
    )
    assert res_before["did_reset"] is False

    # On 1 Jan 2027 with is_dryrun=1 -> resets
    res_jan1 = reset_for_go_live(
        db,
        archive,
        fallback=True,
        now_utc=datetime(2027, 1, 1, 5, 17, tzinfo=timezone.utc),
    )
    assert res_jan1["did_reset"] is True

    # Already live -> no-op
    res_again = reset_for_go_live(
        db,
        tmp_path / "archive_again.sqlite",
        fallback=True,
        now_utc=datetime(2027, 1, 2, 5, 17, tzinfo=timezone.utc),
    )
    assert res_again["did_reset"] is False


def test_a4_archive_never_overwritten_and_verified(tmp_path: Path) -> None:
    db = tmp_path / "watch.sqlite"
    archive = tmp_path / "watch.dryrun-2026.sqlite"
    _make_dryrun_db(db, is_dryrun="1")
    archive.write_bytes(b"existing-archive")

    with pytest.raises(FileExistsError, match="Refusing to overwrite"):
        reset_for_go_live(db, archive, confirm=True)
    assert archive.read_bytes() == b"existing-archive"

    # Source DB must remain untouched
    conn = sqlite3.connect(str(db))
    try:
        assert conn.execute("SELECT COUNT(*) FROM postings").fetchone()[0] == 1
    finally:
        conn.close()


def test_a5_empty_site_after_reset(tmp_path: Path) -> None:
    db = tmp_path / "watch.sqlite"
    archive = tmp_path / "watch.dryrun-2026.sqlite"
    out = tmp_path / "dist"
    _make_dryrun_db(db, is_dryrun="1")
    reset_for_go_live(db, archive, confirm=True)

    stats = publish_site(db, out, config_path=REPO_ROOT / "companies.yaml")
    assert stats["open_count"] == 0
    assert stats["entry_count"] == 0
    index_html = (out / "index.html").read_text(encoding="utf-8")
    assert "No new roles" in index_html or "No open" in index_html
    assert "dry-run" not in index_html.lower() or "DRY RUN" not in index_html


def test_a6_first_live_run_due_and_initial_after_skip(tmp_path: Path) -> None:
    db = tmp_path / "watch.sqlite"
    archive = tmp_path / "watch.dryrun-2026.sqlite"
    _make_dryrun_db(db, is_dryrun="1")
    reset_for_go_live(db, archive, confirm=True)

    due, _ = is_collection_due(db, now_utc=datetime(2027, 1, 1, 5, 17, tzinfo=timezone.utc))
    assert due is True

    # A robots_exception company skipped on 1 Jan gets is_initial=1 on its first complete snapshot (4 Jan)
    conn = init_db(db)
    try:
        co = CompanyConfig(
            id="terma",
            name="Terma",
            important=False,
            reader="sap_xml",
            vendor="successfactors_classic",
            source={"host": "x", "company": "y", "country_field": "filter4"},
            robots_exception=True,
        )
        upsert_company(conn, co)
        res = ReadResult(
            status="complete",
            http_status=200,
            requests=1,
            postings=[
                NormalizedPosting(
                    source_job_id="9001",
                    title="Test Engineer",
                    url="https://example.com/9001",
                    city="Lystrup",
                    country="Denmark",
                    published_date=None,
                    work_mode="not stated",
                    work_mode_source=None,
                    text="Software test engineer in Lystrup.",
                )
            ],
        )
        apply_company_read(conn, co, res, snapshot_date="2027-01-04", run_id="run-2027-01-04")
        p_row = conn.execute("SELECT is_initial FROM postings WHERE uid='terma:9001'").fetchone()
        ev_row = conn.execute("SELECT event_type FROM events WHERE uid='terma:9001'").fetchone()
        assert p_row["is_initial"] == 1
        assert ev_row["event_type"] == "initial"
    finally:
        conn.close()


def test_a7_force_run_24h_guard(tmp_path: Path) -> None:
    db = tmp_path / "watch.sqlite"
    _make_dryrun_db(db, is_dryrun="0")
    conn = sqlite3.connect(str(db))
    try:
        latest_ts = conn.execute("SELECT MAX(started_at) FROM snapshots").fetchone()[0]
    finally:
        conn.close()
    last_dt = datetime.fromisoformat(str(latest_ts).replace("Z", "+00:00"))

    ok_early, msg_early = can_force_run(db, now_utc=last_dt + timedelta(hours=2))
    assert ok_early is False
    assert "24h" in msg_early

    ok_later, _ = can_force_run(db, now_utc=last_dt + timedelta(hours=25))
    assert ok_later is True
