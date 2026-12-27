"""Tests for HR-Manager take=100 truncation guard and Weibel pending snapshot recovery."""

from __future__ import annotations

from pathlib import Path

from collector.engine import apply_company_read, upsert_company
from collector.readers import rss
from collector.readers.base import NormalizedPosting, ReadResult
from collector.shared.config import CompanyConfig, load_config
from collector.shared.db import init_db
from collector.shared.http import FetchResult

REPO_ROOT = Path(__file__).resolve().parent.parent


class _StaticFetcher:
    def __init__(self, body: bytes) -> None:
        self.body = body

    def get(self, url: str, *, headers=None) -> FetchResult:
        return FetchResult(status="ok", http_status=200, body=self.body, url=url, attempts=1)


def _make_hr_rss(count: int) -> bytes:
    items = []
    for i in range(count):
        pid = 144000 + i
        items.append(
            f"<item><title>Engineer {i:03d}</title>"
            f"<link>https://candidate.hr-manager.net/ApplicationInit.aspx?cid=1&amp;ProjectId={pid}</link>"
            f"<description>Role in Allerød, Denmark.</description></item>"
        )
    return (
        '<?xml version="1.0" encoding="utf-8"?>'
        f'<rss version="2.0"><channel><title>Jobs</title>{"".join(items)}</channel></rss>'
    ).encode("utf-8")


def _weibel_config() -> CompanyConfig:
    cfg = load_config(REPO_ROOT / "companies.yaml")
    return next(c for c in cfg.companies if c.id == "weibel")


def test_hrmanager_take_100_complete_at_25_incomplete_at_100(tmp_path: Path) -> None:
    co = _weibel_config()
    assert "take=100" in co.source["feed"]

    res_25 = rss.read(co, _StaticFetcher(_make_hr_rss(25)))
    assert res_25.status == "complete"
    assert res_25.raw_count == 25

    res_100 = rss.read(co, _StaticFetcher(_make_hr_rss(100)))
    assert res_100.status == "incomplete"
    assert res_100.raw_count == 100
    assert res_100.error == "possibly_truncated"

    # Engine must record incomplete/possibly_truncated and open/close nothing.
    db_path = tmp_path / "hm.sqlite"
    conn = init_db(db_path)
    try:
        upsert_company(conn, co)
        s = apply_company_read(conn, co, res_100, snapshot_date="2026-12-29", run_id="r1")
        assert s.status == "incomplete"
        assert s.failure_reason == "possibly_truncated"
        assert s.opened_count == 0
        assert s.closed_count == 0
        assert conn.execute("SELECT COUNT(*) FROM postings").fetchone()[0] == 0
    finally:
        conn.close()


def test_weibel_pending_big_drop_then_full_list_closes_none_of_the_11(tmp_path: Path) -> None:
    co = _weibel_config()
    db_path = tmp_path / "weibel.sqlite"
    conn = init_db(db_path)
    try:
        upsert_company(conn, co)

        def _p(pid: str, title: str) -> NormalizedPosting:
            return NormalizedPosting(
                source_job_id=pid,
                title=title,
                url=f"https://candidate.hr-manager.net/ApplicationInit.aspx?cid=1&ProjectId={pid}",
                city="Allerød",
                country="Denmark",
                published_date=None,
                work_mode="not stated",
                work_mode_source=None,
                text="Role in Allerød.",
            )

        kept_11 = [_p(str(144200 + i), f"A Role {i}") for i in range(11)]
        cut_off_11 = [_p(str(144300 + i), f"Z Role {i}") for i in range(11)]
        expired_2 = [_p("144401", "Expired 1"), _p("144402", "Expired 2")]
        new_14 = [_p(str(144500 + i), f"B New Role {i}") for i in range(14)]

        s1 = apply_company_read(
            conn,
            co,
            ReadResult(status="complete", http_status=200, requests=1, postings=kept_11 + cut_off_11 + expired_2),
            snapshot_date="2026-12-17",
            run_id="r1",
        )
        assert s1.status == "complete" and s1.open_count == 24

        # Simulated 23 Dec truncated feed (25 items: 11 kept + 14 new -> big_drop)
        s2 = apply_company_read(
            conn,
            co,
            ReadResult(status="complete", http_status=200, requests=1, postings=kept_11 + new_14),
            snapshot_date="2026-12-23",
            run_id="r2",
        )
        assert s2.status == "incomplete" and s2.failure_reason == "big_drop"

        # 29 Dec full list restores the 11 cut-off postings while the 2 expired remain absent
        s3 = apply_company_read(
            conn,
            co,
            ReadResult(status="complete", http_status=200, requests=1, postings=kept_11 + cut_off_11 + new_14),
            snapshot_date="2026-12-29",
            run_id="r3",
        )
        assert s3.status == "complete"
        assert s3.closed_count == 0
        for p in cut_off_11:
            row = conn.execute(
                "SELECT status, missing_streak FROM postings WHERE uid = ?",
                (f"weibel:{p.source_job_id}",),
            ).fetchone()
            assert row["status"] == "open"
            assert row["missing_streak"] == 0
    finally:
        conn.close()
