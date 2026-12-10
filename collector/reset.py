"""Reset the dry-run SQLite database for 1 January go-live (Round 5 C3, D6, E1)."""

from __future__ import annotations

import argparse
import shutil
import sqlite3
from pathlib import Path

from collector.engine import recompute_stale_labels, upsert_company
from collector.shared.config import load_config
from collector.shared.db import init_db

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = REPO_ROOT / "data" / "watch.sqlite"
DEFAULT_ARCHIVE_PATH = REPO_ROOT / "data" / "watch.dryrun-2026.sqlite"
DEFAULT_CONFIG_PATH = REPO_ROOT / "companies.yaml"


def reset_for_go_live(
    db_path: Path,
    archive_path: Path,
    *,
    config_path: Path = DEFAULT_CONFIG_PATH,
    confirm: bool = False,
) -> dict[str, int]:
    """Archive dry-run DB with recomputed labels and initialize a clean live DB preserving 72h guards."""
    if not confirm:
        raise ValueError("Refusing to reset database without --confirm")

    cfg = load_config(config_path)
    preserved_last_req: dict[str, str] = {}

    if db_path.is_file():
        src_conn = init_db(db_path)
        try:
            recomputed = recompute_stale_labels(src_conn)
            for row in src_conn.execute(
                "SELECT id, last_request_at FROM companies WHERE robots_exception = 1 AND last_request_at IS NOT NULL"
            ).fetchall():
                preserved_last_req[row["id"]] = row["last_request_at"]
        finally:
            src_conn.close()

        archive_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(db_path, archive_path)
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
        "archived_recomputed_labels": recomputed,
        "preserved_robots_guards": len(preserved_last_req),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Archive dry-run DB and reset for 1 January go-live.")
    parser.add_argument("--confirm", action="store_true", help="Required flag to confirm reset.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE_PATH)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    args = parser.parse_args(argv)

    if not args.confirm:
        parser.error("--confirm is required")

    stats = reset_for_go_live(
        args.db,
        args.archive,
        config_path=args.config,
        confirm=True,
    )
    print(
        f"Reset complete: archived={args.archive} "
        f"(recomputed_labels={stats['archived_recomputed_labels']}, "
        f"preserved_robots_guards={stats['preserved_robots_guards']})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
