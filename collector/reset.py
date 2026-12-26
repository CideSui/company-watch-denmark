"""Reset the dry-run SQLite database for 1 January go-live (Round 5 & Round 7 Part A)."""

from __future__ import annotations

import argparse
import shutil
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from collector.engine import recompute_stale_labels, upsert_company
from collector.shared.config import load_config
from collector.shared.db import init_db

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = REPO_ROOT / "data" / "watch.sqlite"
DEFAULT_ARCHIVE_PATH = REPO_ROOT / "data" / "watch.dryrun-2026.sqlite"
DEFAULT_CONFIG_PATH = REPO_ROOT / "companies.yaml"

SCHEDULED_MIN_DATE = date(2026, 12, 31)
FALLBACK_MIN_DATE = date(2027, 1, 1)


def _read_is_dryrun(db_path: Path) -> str | None:
    if not db_path.is_file():
        return None
    conn = sqlite3.connect(str(db_path))
    try:
        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='meta'"
        ).fetchone()
        if row is None:
            return None
        meta_row = conn.execute(
            "SELECT value FROM meta WHERE key = 'is_dryrun'"
        ).fetchone()
        return str(meta_row[0]) if meta_row is not None else None
    finally:
        conn.close()


def _verify_sqlite_archive(archive_path: Path, expected_postings: int) -> None:
    """Verify the archive DB opens cleanly, passes integrity_check, and matches posting count."""
    if not archive_path.is_file():
        raise RuntimeError(f"Archive verification failed: {archive_path} does not exist")
    conn = sqlite3.connect(str(archive_path))
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()
        if not integrity or integrity[0] != "ok":
            raise RuntimeError(f"Archive integrity check failed: {integrity!r}")
        archived_postings = conn.execute("SELECT COUNT(*) FROM postings").fetchone()[0]
        if archived_postings != expected_postings:
            raise RuntimeError(
                f"Archive postings mismatch: archive={archived_postings}, source={expected_postings}"
            )
    finally:
        conn.close()


def reset_for_go_live(
    db_path: Path,
    archive_path: Path,
    *,
    config_path: Path = DEFAULT_CONFIG_PATH,
    confirm: bool = False,
    scheduled: bool = False,
    fallback: bool = False,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Archive dry-run DB with recomputed labels and initialize a clean live DB preserving 72h guards."""
    mode_count = sum(bool(x) for x in (confirm, scheduled, fallback))
    if mode_count != 1:
        raise ValueError("Specify exactly one mode: confirm=True, scheduled=True, or fallback=True")

    now = now_utc or datetime.now(timezone.utc)
    today_utc = now.date()
    is_dryrun = _read_is_dryrun(db_path)

    if scheduled:
        if is_dryrun != "1":
            return {"did_reset": False, "reason": f"meta.is_dryrun is {is_dryrun!r} (not '1'); skipping scheduled reset"}
        if today_utc < SCHEDULED_MIN_DATE:
            return {"did_reset": False, "reason": f"UTC date {today_utc.isoformat()} is before {SCHEDULED_MIN_DATE.isoformat()}; skipping scheduled reset"}
    elif fallback:
        if is_dryrun != "1":
            return {"did_reset": False, "reason": f"meta.is_dryrun is {is_dryrun!r} (not '1'); skipping fallback reset"}
        if today_utc < FALLBACK_MIN_DATE:
            return {"did_reset": False, "reason": f"UTC date {today_utc.isoformat()} is before {FALLBACK_MIN_DATE.isoformat()}; skipping fallback reset"}
    else:
        if db_path.is_file() and is_dryrun != "1":
            raise ValueError(
                f"Refusing manual reset: meta.is_dryrun is {is_dryrun!r} (must be '1')"
            )

    if archive_path.exists():
        raise FileExistsError(
            f"Refusing to overwrite existing archive: {archive_path}"
        )

    cfg = load_config(config_path)
    preserved_last_req: dict[str, str] = {}
    source_postings = 0

    if db_path.is_file():
        src_conn = init_db(db_path)
        try:
            recomputed = recompute_stale_labels(src_conn)
            source_postings = src_conn.execute("SELECT COUNT(*) FROM postings").fetchone()[0]
            for row in src_conn.execute(
                "SELECT id, last_request_at FROM companies WHERE robots_exception = 1 AND last_request_at IS NOT NULL"
            ).fetchall():
                preserved_last_req[row["id"]] = row["last_request_at"]
        finally:
            src_conn.close()

        archive_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(db_path, archive_path)
        try:
            _verify_sqlite_archive(archive_path, source_postings)
        except Exception:
            if archive_path.exists():
                archive_path.unlink()
            raise
        db_path.unlink()
    else:
        recomputed = 0

    new_conn = init_db(db_path)
    try:
        with new_conn:
            new_conn.execute(
                "INSERT OR REPLACE INTO meta (key, value) VALUES ('is_dryrun', '0')"
            )
            for company in cfg.companies:
                upsert_company(new_conn, company)
                if company.robots_exception and company.id in preserved_last_req:
                    new_conn.execute(
                        "UPDATE companies SET last_request_at = ? WHERE id = ?",
                        (preserved_last_req[company.id], company.id),
                    )
    finally:
        new_conn.close()

    return {
        "did_reset": True,
        "reason": "ok",
        "archived_postings": source_postings,
        "archived_recomputed_labels": recomputed,
        "preserved_robots_guards": len(preserved_last_req),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Archive dry-run DB and reset for 1 January go-live.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--confirm", action="store_true", help="Manual confirmed reset (requires is_dryrun=1).")
    mode.add_argument("--scheduled", action="store_true", help="Scheduled reset (requires is_dryrun=1 and UTC >= 2026-12-31).")
    mode.add_argument("--fallback", action="store_true", help="Fallback reset (requires is_dryrun=1 and UTC >= 2027-01-01).")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE_PATH)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    args = parser.parse_args(argv)

    stats = reset_for_go_live(
        args.db,
        args.archive,
        config_path=args.config,
        confirm=args.confirm,
        scheduled=args.scheduled,
        fallback=args.fallback,
    )
    if not stats["did_reset"]:
        print(f"DID_RESET=false | {stats['reason']}")
        return 0
    print(
        f"DID_RESET=true | archived={args.archive} "
        f"(postings={stats['archived_postings']}, "
        f"recomputed_labels={stats['archived_recomputed_labels']}, "
        f"preserved_robots_guards={stats['preserved_robots_guards']})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
