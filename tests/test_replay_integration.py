"""Replay integration tests on real 2026-12-04 -> 2026-12-08 fixtures (B5)."""

from __future__ import annotations

from pathlib import Path

from collector.run import run_collection
from collector.shared.db import init_db

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = REPO_ROOT / "fixtures"

TWO_SNAPSHOT_COMPANIES = [
    "ambu",
    "ws-audiology",
    "force-technology",
    "soundboks",
    "teton",
    "beumer",
    "schneider-kolding",
]


def test_replay_two_snapshots_dec4_to_dec8_no_closures(tmp_path: Path) -> None:
    db_path = tmp_path / "replay.sqlite"

    s1, code1 = run_collection(
        snapshot_date="2026-12-04",
        db_path=db_path,
        replay_dir=FIXTURES_DIR,
        company_ids=TWO_SNAPSHOT_COMPANIES,
    )
    assert code1 == 0
    assert all(s.status == "complete" for s in s1)
    assert all(s.opened_count == 0 and s.closed_count == 0 for s in s1)

    s2, code2 = run_collection(
        snapshot_date="2026-12-08",
        db_path=db_path,
        replay_dir=FIXTURES_DIR,
        company_ids=TWO_SNAPSHOT_COMPANIES,
    )
    assert code2 == 0
    assert all(s.status == "complete" for s in s2)
    assert all(s.closed_count == 0 for s in s2)

    conn = init_db(db_path)
    try:
        bad = conn.execute(
            """
            SELECT e.id FROM events e
            JOIN snapshots s ON s.id = e.snapshot_id
            WHERE s.status != 'complete'
            """
        ).fetchall()
        assert bad == []
    finally:
        conn.close()


def test_replay_full_30_company_watchlist(tmp_path: Path) -> None:
    db_path = tmp_path / "full30.sqlite"
    summaries, code = run_collection(
        snapshot_date="2026-12-08",
        db_path=db_path,
        replay_dir=FIXTURES_DIR,
        fallback_fixtures=True,
    )
    assert code == 0
    assert len(summaries) == 32
    assert all(s.status == "complete" for s in summaries)
