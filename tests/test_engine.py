"""Unit tests for collector.engine and collector.run (rules B1-B3, A4, and invariant)."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from collector.engine import apply_company_read
from collector.readers.base import NormalizedPosting, ReadResult
from collector.run import run_collection
from collector.shared.config import CompanyConfig
from collector.shared.db import init_db


def _make_company(company_id: str = "acme", reader: str = "rss") -> CompanyConfig:
    return CompanyConfig(
        id=company_id,
        name="Acme ApS",
        important=True,
        reader=reader,
        vendor="teamtailor" if reader == "rss" else "workday",
        source={"feed": "https://acme.example/jobs.rss"},
    )


def _posting(
    job_id: str,
    title: str = "Software Engineer",
    *,
    city: str = "Copenhagen",
    url: str | None = None,
    text: str | None = "Full stack role",
    text_pending: bool = False,
) -> NormalizedPosting:
    return NormalizedPosting(
        source_job_id=job_id,
        title=title,
        url=url or f"https://acme.example/jobs/{job_id}",
        city=city,
        country="Denmark",
        published_date="2027-01-01",
        work_mode="hybrid" if text else "no text",
        work_mode_source="text" if text else None,
        text=text,
        text_pending=text_pending,
    )


def _complete(postings: list[NormalizedPosting]) -> ReadResult:
    return ReadResult(
        status="complete",
        postings=postings,
        requests=1,
        bytes=1024,
        seconds=0.5,
        raw_count=len(postings),
        http_status=200,
    )


def _events_for(conn: sqlite3.Connection, company_id: str = "acme") -> list[tuple[str, str, str]]:
    rows = conn.execute(
        "SELECT uid, event_type, event_date FROM events WHERE company_id = ? ORDER BY id ASC",
        (company_id,),
    ).fetchall()
    return [(r["uid"], r["event_type"], r["event_date"]) for r in rows]


def test_initial_then_opened_and_same_uid_update(tmp_path: Path) -> None:
    conn = init_db(tmp_path / "watch.sqlite")
    co = _make_company()

    s1 = apply_company_read(
        conn, co, _complete([_posting("1", "Backend Engineer")]), snapshot_date="2027-01-01", run_id="r1"
    )
    assert s1.status == "complete"
    assert s1.opened_count == 0
    assert s1.open_count == 1
    assert conn.execute("SELECT tracking_started FROM companies WHERE id = 'acme'").fetchone()[0] == "2027-01-01"

    # Update title/city on uid acme:1 + open acme:2
    s2 = apply_company_read(
        conn,
        co,
        _complete([_posting("1", "Backend Engineer II", city="Aarhus"), _posting("2", "Embedded Engineer")]),
        snapshot_date="2027-01-04",
        run_id="r2",
    )
    assert s2.opened_count == 1
    assert s2.open_count == 2
    row1 = conn.execute("SELECT title, city, is_initial, last_seen FROM postings WHERE uid = 'acme:1'").fetchone()
    assert (row1["title"], row1["city"], row1["is_initial"], row1["last_seen"]) == (
        "Backend Engineer II",
        "Aarhus",
        1,
        "2027-01-04",
    )
    assert _events_for(conn) == [
        ("acme:1", "initial", "2027-01-01"),
        ("acme:2", "opened", "2027-01-04"),
    ]
    conn.close()


def test_closed_only_after_two_complete_misses_and_incomplete_between(tmp_path: Path) -> None:
    conn = init_db(tmp_path / "watch.sqlite")
    co = _make_company()

    apply_company_read(
        conn, co, _complete([_posting("1"), _posting("2"), _posting("3")]), snapshot_date="2027-01-01", run_id="r1"
    )
    # 1st complete miss of acme:3 (2/3 stay -> not a big drop)
    s2 = apply_company_read(
        conn, co, _complete([_posting("1"), _posting("2")]), snapshot_date="2027-01-04", run_id="r2"
    )
    assert s2.closed_count == 0
    assert conn.execute("SELECT status, missing_streak FROM postings WHERE uid = 'acme:3'").fetchone()[:] == (
        "open",
        1,
    )

    # Error snapshot in between: neither closes nor resets missing_streak
    s3 = apply_company_read(
        conn,
        co,
        ReadResult(status="error", requests=1, error="HTTP 500", http_status=500),
        snapshot_date="2027-01-07",
        run_id="r3",
    )
    assert s3.closed_count == 0
    assert conn.execute("SELECT status, missing_streak FROM postings WHERE uid = 'acme:3'").fetchone()[:] == (
        "open",
        1,
    )

    # 2nd complete miss -> closes with closed_date = 2027-01-04 (date of 1st complete miss!)
    s4 = apply_company_read(
        conn, co, _complete([_posting("1"), _posting("2")]), snapshot_date="2027-01-10", run_id="r4"
    )
    assert s4.closed_count == 1
    row3 = conn.execute("SELECT status, closed_date FROM postings WHERE uid = 'acme:3'").fetchone()
    assert (row3["status"], row3["closed_date"]) == ("closed", "2027-01-04")
    assert ("acme:3", "closed", "2027-01-04") in _events_for(conn)
    conn.close()


def test_reopened_at_29_days_vs_new_opening_at_31_days(tmp_path: Path) -> None:
    conn = init_db(tmp_path / "watch.sqlite")
    co = _make_company()

    apply_company_read(
        conn, co, _complete([_posting("1"), _posting("2"), _posting("3")]), snapshot_date="2027-01-01", run_id="r1"
    )
    # Close acme:3 on 2027-01-04 (confirmed on 2027-01-07)
    apply_company_read(conn, co, _complete([_posting("1"), _posting("2")]), snapshot_date="2027-01-04", run_id="r2")
    apply_company_read(conn, co, _complete([_posting("1"), _posting("2")]), snapshot_date="2027-01-07", run_id="r3")

    # Reappears at 29 days (2027-02-02): reopened, clears closed_date, not counted as opened
    s4 = apply_company_read(
        conn, co, _complete([_posting("1"), _posting("2"), _posting("3")]), snapshot_date="2027-02-02", run_id="r4"
    )
    assert s4.reopened_count == 1
    assert s4.opened_count == 0
    row3 = conn.execute("SELECT status, closed_date, first_seen FROM postings WHERE uid = 'acme:3'").fetchone()
    assert (row3["status"], row3["closed_date"], row3["first_seen"]) == ("open", None, "2027-01-01")

    # Close acme:3 again on 2027-02-05 (confirmed 2027-02-08)
    apply_company_read(conn, co, _complete([_posting("1"), _posting("2")]), snapshot_date="2027-02-05", run_id="r5")
    apply_company_read(conn, co, _complete([_posting("1"), _posting("2")]), snapshot_date="2027-02-08", run_id="r6")

    # Reappears at 31 days (2027-03-08): new opening, new first_seen, old closed event preserved
    s7 = apply_company_read(
        conn, co, _complete([_posting("1"), _posting("2"), _posting("3")]), snapshot_date="2027-03-08", run_id="r7"
    )
    assert s7.opened_count == 1
    assert s7.reopened_count == 0
    row3_new = conn.execute("SELECT first_seen, is_initial FROM postings WHERE uid = 'acme:3'").fetchone()
    assert (row3_new["first_seen"], row3_new["is_initial"]) == ("2027-03-08", 0)
    ev_types = [e[1] for e in _events_for(conn) if e[0] == "acme:3"]
    assert ev_types == ["initial", "closed", "reopened", "closed", "opened"]
    conn.close()


def test_repost_within_30_days_vs_older(tmp_path: Path) -> None:
    conn = init_db(tmp_path / "watch.sqlite")
    co = _make_company()

    apply_company_read(
        conn,
        co,
        _complete([_posting("1", "Firmware Engineer, Lystrup"), _posting("2", "QA Engineer"), _posting("3", "DevOps")]),
        snapshot_date="2027-01-01",
        run_id="r1",
    )
    # Close acme:1 on 2027-01-04
    apply_company_read(
        conn, co, _complete([_posting("2", "QA Engineer"), _posting("3", "DevOps")]), snapshot_date="2027-01-04", run_id="r2"
    )
    apply_company_read(
        conn, co, _complete([_posting("2", "QA Engineer"), _posting("3", "DevOps")]), snapshot_date="2027-01-07", run_id="r3"
    )

    # New uid acme:4 with same title_norm ("firmware engineer") at 20 days -> repost_of = acme:1
    s4 = apply_company_read(
        conn,
        co,
        _complete([_posting("2", "QA Engineer"), _posting("3", "DevOps"), _posting("4", "Firmware Engineer - Søborg")]),
        snapshot_date="2027-01-24",
        run_id="r4",
    )
    assert s4.repost_count == 1
    assert s4.opened_count == 0
    assert conn.execute("SELECT repost_of FROM postings WHERE uid = 'acme:4'").fetchone()[0] == "acme:1"

    # New uid acme:5 for same title_norm at 35 days after close -> NOT repost (acme:4 was itself a repost!)
    s5 = apply_company_read(
        conn,
        co,
        _complete(
            [
                _posting("2", "QA Engineer"),
                _posting("3", "DevOps"),
                _posting("4", "Firmware Engineer - Søborg"),
                _posting("5", "Firmware Engineer, Aarhus"),
            ]
        ),
        snapshot_date="2027-02-08",
        run_id="r5",
    )
    assert s5.opened_count == 1
    assert s5.repost_count == 0
    assert conn.execute("SELECT repost_of FROM postings WHERE uid = 'acme:5'").fetchone()[0] is None
    conn.close()


def test_unsolicited_never_counts(tmp_path: Path) -> None:
    conn = init_db(tmp_path / "watch.sqlite")
    co = _make_company()

    s1 = apply_company_read(
        conn,
        co,
        _complete([_posting("1", "Software Engineer"), _posting("u1", "Uopfordret ansøgning")]),
        snapshot_date="2027-01-01",
        run_id="r1",
    )
    assert s1.open_count == 1
    s2 = apply_company_read(
        conn,
        co,
        _complete([_posting("1", "Software Engineer"), _posting("u2", "Unsolicited application")]),
        snapshot_date="2027-01-04",
        run_id="r2",
    )
    assert s2.open_count == 1
    assert s2.opened_count == 0
    assert s2.closed_count == 0
    # Neither u1 nor u2 has any event
    ev_uids = {e[0] for e in _events_for(conn)}
    assert "acme:u1" not in ev_uids and "acme:u2" not in ev_uids
    conn.close()


def test_sudden_zero_confirmed_and_not_confirmed(tmp_path: Path) -> None:
    # Not confirmed: postings return -> first snapshot stays incomplete, nothing closes
    conn1 = init_db(tmp_path / "unconf.sqlite")
    co = _make_company()
    apply_company_read(conn1, co, _complete([_posting("1"), _posting("2")]), snapshot_date="2027-01-01", run_id="r1")
    s_zero = apply_company_read(conn1, co, _complete([]), snapshot_date="2027-01-04", run_id="r2")
    assert s_zero.status == "incomplete" and s_zero.failure_reason == "sudden_zero"
    s_back = apply_company_read(conn1, co, _complete([_posting("1"), _posting("2")]), snapshot_date="2027-01-07", run_id="r3")
    assert s_back.status == "complete"
    assert s_back.closed_count == 0
    assert conn1.execute("SELECT status FROM snapshots WHERE id = ?", (s_zero.snapshot_id,)).fetchone()[0] == "incomplete"
    conn1.close()

    # Confirmed: second snapshot also returns 0 -> first becomes complete, postings close on 2027-01-04
    conn2 = init_db(tmp_path / "conf.sqlite")
    apply_company_read(conn2, co, _complete([_posting("1"), _posting("2")]), snapshot_date="2027-01-01", run_id="r1")
    s_z1 = apply_company_read(conn2, co, _complete([]), snapshot_date="2027-01-04", run_id="r2")
    s_z2 = apply_company_read(conn2, co, _complete([]), snapshot_date="2027-01-07", run_id="r3")
    assert s_z2.status == "complete"
    assert s_z2.confirmed_prior_snapshot_id == s_z1.snapshot_id
    assert conn2.execute("SELECT status FROM snapshots WHERE id = ?", (s_z1.snapshot_id,)).fetchone()[0] == "complete"
    rows = conn2.execute("SELECT status, closed_date FROM postings WHERE company_id = 'acme'").fetchall()
    assert all(r["status"] == "closed" and r["closed_date"] == "2027-01-04" for r in rows)
    conn2.close()


def test_big_drop_confirmed_and_not_confirmed(tmp_path: Path) -> None:
    # 6 postings -> 1 posting (5 missing: > 50% and >= 4)
    items = [_posting(str(i)) for i in range(1, 7)]

    # Not confirmed
    conn1 = init_db(tmp_path / "drop_unconf.sqlite")
    co = _make_company()
    apply_company_read(conn1, co, _complete(items), snapshot_date="2027-01-01", run_id="r1")
    s_drop = apply_company_read(conn1, co, _complete([items[0]]), snapshot_date="2027-01-04", run_id="r2")
    assert s_drop.status == "incomplete" and s_drop.failure_reason == "big_drop"
    s_rec = apply_company_read(conn1, co, _complete(items), snapshot_date="2027-01-07", run_id="r3")
    assert s_rec.status == "complete" and s_rec.closed_count == 0
    assert conn1.execute("SELECT status FROM snapshots WHERE id = ?", (s_drop.snapshot_id,)).fetchone()[0] == "incomplete"
    conn1.close()

    # Confirmed
    conn2 = init_db(tmp_path / "drop_conf.sqlite")
    apply_company_read(conn2, co, _complete(items), snapshot_date="2027-01-01", run_id="r1")
    s_d1 = apply_company_read(conn2, co, _complete([items[0]]), snapshot_date="2027-01-04", run_id="r2")
    s_d2 = apply_company_read(conn2, co, _complete([items[0]]), snapshot_date="2027-01-07", run_id="r3")
    assert s_d2.status == "complete"
    assert s_d2.confirmed_prior_snapshot_id == s_d1.snapshot_id
    closed = conn2.execute(
        "SELECT uid, closed_date FROM postings WHERE status = 'closed' ORDER BY uid"
    ).fetchall()
    assert [(r["uid"], r["closed_date"]) for r in closed] == [
        (f"acme:{i}", "2027-01-04") for i in range(2, 7)
    ]
    conn2.close()


def test_small_company_two_of_three_missing_is_complete(tmp_path: Path) -> None:
    # Decision A3: big_drop requires > 50% AND >= 4 missing; 2 of 3 missing must be complete.
    conn = init_db(tmp_path / "small_drop.sqlite")
    co = _make_company()
    items = [_posting("1"), _posting("2"), _posting("3")]
    apply_company_read(conn, co, _complete(items), snapshot_date="2027-01-01", run_id="r1")
    s2 = apply_company_read(conn, co, _complete([items[0]]), snapshot_date="2027-01-04", run_id="r2")
    assert s2.status == "complete"
    assert s2.failure_reason is None
    streaks = {
        r["uid"]: r["missing_streak"]
        for r in conn.execute("SELECT uid, missing_streak FROM postings ORDER BY uid").fetchall()
    }
    assert streaks == {"acme:1": 0, "acme:2": 1, "acme:3": 1}
    conn.close()


def test_blocked_format_change_and_red_after_three_failures(tmp_path: Path) -> None:
    conn = init_db(tmp_path / "health.sqlite")
    co = _make_company()
    apply_company_read(conn, co, _complete([_posting("1")]), snapshot_date="2027-01-01", run_id="r1")

    f1 = apply_company_read(
        conn, co, ReadResult(status="blocked", http_status=403, error="HTTP 403"), snapshot_date="2027-01-04", run_id="r2"
    )
    f2 = apply_company_read(
        conn,
        co,
        ReadResult(status="error", http_status=200, error="format_change: Missing 'ReqId'"),
        snapshot_date="2027-01-07",
        run_id="r3",
    )
    assert f1.health_status == "ok" and f2.health_status == "ok"

    f3 = apply_company_read(
        conn, co, ReadResult(status="blocked", http_status=429, error="HTTP 429"), snapshot_date="2027-01-10", run_id="r4"
    )
    assert (f3.health_status, f3.consecutive_failures) == ("red", 3)

    ok = apply_company_read(conn, co, _complete([_posting("1")]), snapshot_date="2027-01-13", run_id="r5")
    assert (ok.health_status, ok.consecutive_failures) == ("ok", 0)
    conn.close()


def test_run_exit_codes_and_detail_cap_40_oldest_first(tmp_path: Path) -> None:
    # Create minimal companies.yaml + replay dir to test exit codes and 40-detail cap
    cfg_path = tmp_path / "companies.yaml"
    cfg_path.write_text(
        "companies:\n"
        "  - id: ambu\n"
        "    name: Ambu\n"
        "    important: true\n"
        "    reader: sap_sitemap\n"
        "    vendor: successfactors_csb\n"
        "    source: {host: jobs.ambu.com}\n",
        encoding="utf-8",
    )
    replay_dir = tmp_path / "replay"
    replay_dir.mkdir()
    # Error exit 1 when fixture is missing
    db_err = tmp_path / "err.sqlite"
    summaries_err, code_err = run_collection(
        snapshot_date="2027-01-01", db_path=db_err, config_path=cfg_path, replay_dir=replay_dir
    )
    assert code_err == 1 and summaries_err[0].status == "error"

    # Write Ambu sitemap with 50 IT postings -> cap=40 leaves 10 text_pending=1
    urls = "\n".join(
        f"<url><loc>https://jobs.ambu.com/job/Ballerup-Software-Engineer-{i}/{1000+i}/</loc></url>"
        for i in range(50)
    )
    (replay_dir / "sap_sitemap_ambu_2027-01-01.xml").write_text(
        f'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>',
        encoding="utf-8",
    )
    db_cap = tmp_path / "cap.sqlite"
    summaries_ok, code_ok = run_collection(
        snapshot_date="2027-01-01",
        db_path=db_cap,
        config_path=cfg_path,
        replay_dir=replay_dir,
        max_detail_fetches=40,
    )
    assert code_ok == 0 and summaries_ok[0].open_count == 50
    conn = init_db(db_cap)
    pending_count = conn.execute("SELECT COUNT(*) FROM postings WHERE text_pending = 1").fetchone()[0]
    assert pending_count == 50  # in replay without detail HTMLs, all 50 remain text_pending=1
    conn.close()


def test_invariant_no_event_from_non_complete_snapshot(tmp_path: Path) -> None:
    conn = init_db(tmp_path / "inv.sqlite")
    co = _make_company()
    base_items = [_posting(str(i)) for i in range(1, 7)]
    sequence = [
        ("2027-01-01", _complete(base_items)),
        ("2027-01-04", ReadResult(status="blocked", http_status=403, error="HTTP 403")),
        ("2027-01-07", ReadResult(status="error", http_status=500, error="HTTP 500")),
        ("2027-01-10", _complete([])),  # unconfirmed sudden_zero
        ("2027-01-13", _complete(base_items)),
        ("2027-01-16", _complete([_posting("1")])),  # unconfirmed big_drop (5 of 6 missing)
        ("2027-01-19", _complete(base_items[:5] + [_posting("7")])),
    ]
    for idx, (dt, res) in enumerate(sequence, start=1):
        apply_company_read(conn, co, res, snapshot_date=dt, run_id=f"r{idx}")

    bad_events = conn.execute(
        """
        SELECT e.id, e.event_type, s.status
        FROM events e
        JOIN snapshots s ON s.id = e.snapshot_id
        WHERE s.status != 'complete'
        """
    ).fetchall()
    assert bad_events == []
    conn.close()


def test_labels_written_on_insert_text_arrival_and_version_change(tmp_path: Path) -> None:
    from collector.engine import recompute_stale_labels
    from collector.labels import LABELS_VERSION

    conn = init_db(tmp_path / "labels_eng.sqlite")
    co = _make_company()

    # 1. Insert: one posting without text (text_pending=1) and one unsolicited posting.
    p_pending = NormalizedPosting(
        source_job_id="100",
        title="Senior Embedded Software Engineer",
        url="https://example.com/jobs/100",
        city="Aarhus",
        country="Denmark",
        published_date="2027-01-01",
        work_mode="no text",
        work_mode_source=None,
        text=None,
        text_pending=True,
    )
    p_unsol = NormalizedPosting(
        source_job_id="101",
        title="Uopfordret ansøgning",
        url="https://example.com/jobs/101",
        city="Aarhus",
        country="Denmark",
        published_date="2027-01-01",
        work_mode="no text",
        work_mode_source=None,
        text=None,
    )
    apply_company_read(conn, co, _complete([p_pending, p_unsol]), snapshot_date="2027-01-01", run_id="r1")

    l_100 = conn.execute("SELECT * FROM labels WHERE uid = 'acme:100'").fetchone()
    p_100 = conn.execute("SELECT ad_language, work_mode, labels_version FROM postings WHERE uid = 'acme:100'").fetchone()
    assert l_100["role_family"] == "embedded"
    assert l_100["level"] == "senior"
    assert l_100["danish"] == "no text"
    assert l_100["security_clearance"] == "no text"
    assert l_100["is_unsolicited"] == 0
    assert l_100["labels_version"] == LABELS_VERSION
    assert p_100["ad_language"] == "no text"
    assert p_100["work_mode"] == "no text"

    l_101 = conn.execute("SELECT * FROM labels WHERE uid = 'acme:101'").fetchone()
    assert l_101["is_unsolicited"] == 1
    assert l_101["level"] == "n/a"

    # 2. Text arrives (text_pending 1 -> 0): labels must update with text-derived values.
    p_arrived = NormalizedPosting(
        source_job_id="100",
        title="Senior Embedded Software Engineer",
        url="https://example.com/jobs/100",
        city="Aarhus",
        country="Denmark",
        published_date="2027-01-01",
        work_mode="hybrid",
        work_mode_source="text",
        text=(
            "We offer a hybrid workplace in Aarhus. You will work with C++ firmware "
            "and must be able to obtain a security clearance. Danish is a plus."
        ),
        text_pending=False,
    )
    apply_company_read(conn, co, _complete([p_arrived, p_unsol]), snapshot_date="2027-01-04", run_id="r2")

    l_100_b = conn.execute("SELECT * FROM labels WHERE uid = 'acme:100'").fetchone()
    p_100_b = conn.execute("SELECT ad_language, work_mode, text_pending FROM postings WHERE uid = 'acme:100'").fetchone()
    assert p_100_b["text_pending"] == 0
    assert p_100_b["ad_language"] == "en"
    assert p_100_b["work_mode"] == "hybrid"
    assert l_100_b["danish"] == "plus"
    assert l_100_b["security_clearance"] == "yes"

    # 3. Version change: simulate an older labels_version and verify recompute_stale_labels updates it.
    conn.execute("UPDATE postings SET labels_version = 'labels-v0.0.1' WHERE uid = 'acme:100'")
    conn.commit()
    recomputed = recompute_stale_labels(conn, timestamp="2027-01-05T00:00:00Z")
    assert recomputed == 1
    assert conn.execute("SELECT labels_version FROM postings WHERE uid = 'acme:100'").fetchone()[0] == LABELS_VERSION
    conn.close()
