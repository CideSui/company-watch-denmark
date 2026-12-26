"""Run orchestrator for Company Watch Denmark (live and fixture-replay modes)."""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
from collections import defaultdict
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from collector.engine import SnapshotSummary, apply_company_read
from collector.local_workday import load_workday_inbox_result
from collector.readers import json_api, rss, sap_sitemap, sap_xml, schema_page, workday
from collector.readers.base import ReadResult
from collector.shared.config import CompanyConfig, load_config
from collector.shared.db import init_db
from collector.shared.http import FetchResult, PoliteFetcher

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = REPO_ROOT / "companies.yaml"
DEFAULT_DB_PATH = REPO_ROOT / "data" / "watch.sqlite"
DEFAULT_DETAIL_CAP = 40

DEC4_PRIMARY_FIXTURES: dict[str, str] = {
    "terma": "sap_xml_terma.xml",
    "ambu": "sap_sitemap_ambu.xml",
    "lego": "workday_list_lego.json",
    "ws-audiology": "rss_teamtailor_wsa.xml",
    "force-technology": "rss_talentsoft_force.xml",
    "skov": "rss_hrmanager_skov.xml",
    "soundboks": "json_recruitee_soundboks.json",
    "teton": "json_ashby_teton.json",
    "beumer": "json_smartrecruiters_beumer.json",
    "schneider-kolding": "json_jibe_schneider.json",
    "gatehouse": "schemaorg_page_gatehouse.html",
}

_EXT_BY_READER = {
    "sap_xml": "xml",
    "sap_sitemap": "xml",
    "workday": "json",
    "rss": "xml",
    "json_api": "json",
    "schema_page": "html",
}


def resolve_replay_primary_path(
    replay_dir: Path,
    company: CompanyConfig,
    snapshot_date: str,
    *,
    fallback_fixtures: bool = False,
) -> Path | None:
    """Resolve the saved fixture path for (company, snapshot_date) in replay mode."""
    ext = _EXT_BY_READER[company.reader]
    exact = replay_dir / f"{company.reader}_{company.id}_{snapshot_date}.{ext}"
    if exact.is_file():
        return exact

    if snapshot_date == "2026-12-04" and company.id in DEC4_PRIMARY_FIXTURES:
        dec4 = replay_dir / DEC4_PRIMARY_FIXTURES[company.id]
        if dec4.is_file():
            return dec4

    if fallback_fixtures:
        if company.id in DEC4_PRIMARY_FIXTURES:
            dec4 = replay_dir / DEC4_PRIMARY_FIXTURES[company.id]
            if dec4.is_file():
                return dec4
        dated_matches = sorted(replay_dir.glob(f"{company.reader}_{company.id}_*.{ext}"))
        if dated_matches:
            return dated_matches[-1]

    return None


class ReplayFetcher:
    """Offline PoliteFetcher drop-in that serves responses from saved fixture files."""

    def __init__(
        self,
        replay_dir: Path,
        company: CompanyConfig,
        snapshot_date: str,
        *,
        fallback_fixtures: bool = False,
    ) -> None:
        self.replay_dir = replay_dir
        self.company = company
        self.snapshot_date = snapshot_date
        self.fallback_fixtures = fallback_fixtures
        self._primary_served = False
        primary = self._primary_path()
        self.skip_facet_total_check = primary is not None and primary.name in {
            "workday_gn_2026-12-08.json",
            "workday_list_lego.json",
        }

    def _primary_path(self) -> Path | None:
        return resolve_replay_primary_path(
            self.replay_dir,
            self.company,
            self.snapshot_date,
            fallback_fixtures=self.fallback_fixtures,
        )

    def fetch(
        self,
        url: str,
        *,
        method: str = "GET",
        headers: Mapping[str, str] | None = None,
        json_body: Any = None,
        data: Any = None,
    ) -> FetchResult:
        primary = self._primary_path()

        # Known saved detail fixtures
        if "/1460162033" in url:
            p = self.replay_dir / "sap_page_ambu.html"
            if p.is_file():
                return FetchResult(status="ok", http_status=200, body=p.read_bytes(), url=url, attempts=1)
        if "0000040330" in url and "/wday/cxs/" in url:
            p = self.replay_dir / "workday_job_lego.json"
            if p.is_file():
                return FetchResult(status="ok", http_status=200, body=p.read_bytes(), url=url, attempts=1)
        if "gatehouse-satcom/job/senior-system-administrator" in url:
            p = self.replay_dir / "schemaorg_page_gatehouse.html"
            if p.is_file():
                return FetchResult(status="ok", http_status=200, body=p.read_bytes(), url=url, attempts=1)

        if not self._primary_served:
            self._primary_served = True
            if primary is not None and primary.is_file():
                return FetchResult(
                    status="ok",
                    http_status=200,
                    body=primary.read_bytes(),
                    url=url,
                    attempts=1,
                )
            return FetchResult(
                status="error",
                http_status=404,
                body=None,
                url=url,
                attempts=1,
                error=f"Replay fixture not found for {self.company.id} on {self.snapshot_date}",
            )

        # Subsequent Workday paging/facet calls in replay mode: stop cleanly
        if self.company.reader == "workday" and method.upper() == "POST":
            if primary is not None and primary.is_file():
                offset = int((json_body or {}).get("offset") or 0)
                if offset == 0:
                    return FetchResult(
                        status="ok",
                        http_status=200,
                        body=primary.read_bytes(),
                        url=url,
                        attempts=1,
                    )
            return FetchResult(
                status="ok",
                http_status=200,
                body=json.dumps({"total": 0, "jobPostings": []}).encode("utf-8"),
                url=url,
                attempts=1,
            )

        # Uncached detail page in replay mode -> 404 so posting is flagged text_pending=1
        return FetchResult(
            status="error",
            http_status=404,
            body=None,
            url=url,
            attempts=1,
            error="Detail fixture not in replay cache",
        )

    def get(self, url: str, *, headers: Mapping[str, str] | None = None) -> FetchResult:
        return self.fetch(url, method="GET", headers=headers)

    def post(
        self,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        json_body: Any = None,
        data: Any = None,
    ) -> FetchResult:
        return self.fetch(url, method="POST", headers=headers, json_body=json_body, data=data)


def _load_detail_queues(
    conn: sqlite3.Connection, max_detail_fetches: int
) -> tuple[dict[str, set[str]], dict[str, set[str]], int]:
    """Return (known_text_ids_by_company, reserved_pending_by_company, total_reserved)."""
    known_by_company: dict[str, set[str]] = defaultdict(set)
    for row in conn.execute(
        "SELECT company_id, source_job_id FROM postings WHERE text IS NOT NULL"
    ).fetchall():
        known_by_company[row["company_id"]].add(row["source_job_id"])

    reserved_by_company: dict[str, set[str]] = defaultdict(set)
    pending_rows = conn.execute(
        """
        SELECT company_id, source_job_id
        FROM postings
        WHERE status = 'open' AND text_pending = 1
        ORDER BY first_seen ASC, uid ASC
        LIMIT ?
        """,
        (max_detail_fetches,),
    ).fetchall()
    for row in pending_rows:
        reserved_by_company[row["company_id"]].add(row["source_job_id"])

    return known_by_company, reserved_by_company, len(pending_rows)


def _read_company(
    company: CompanyConfig,
    fetcher: Any,
    *,
    detail_cap: int,
    known_text_ids: set[str],
    priority_detail_ids: set[str],
    sitemap_cache: dict[str, tuple[int | None, bytes]],
) -> ReadResult:
    if company.reader == "sap_xml":
        return sap_xml.read(company, fetcher)
    if company.reader == "sap_sitemap":
        sitemap_url = f"https://{company.source['host']}/sitemap.xml"
        cached = sitemap_cache.get(sitemap_url)
        res = sap_sitemap.read(
            company,
            fetcher,
            max_detail_fetches=detail_cap,
            cached_primary=cached,
            known_text_ids=known_text_ids,
            priority_detail_ids=priority_detail_ids,
        )
        if cached is None and res.primary_raw_body is not None and res.http_status == 200:
            sitemap_cache[sitemap_url] = (res.http_status, res.primary_raw_body)
        return res
    if company.reader == "workday":
        return workday.read(
            company,
            fetcher,
            max_detail_fetches=detail_cap,
            known_text_ids=known_text_ids,
            priority_detail_ids=priority_detail_ids,
        )
    if company.reader == "rss":
        return rss.read(company, fetcher)
    if company.reader == "json_api":
        return json_api.read(
            company,
            fetcher,
            max_detail_fetches=detail_cap,
            known_text_ids=known_text_ids,
            priority_detail_ids=priority_detail_ids,
        )
    if company.reader == "schema_page":
        return schema_page.read(company, fetcher)
    raise ValueError(f"Unknown reader: {company.reader}")


def is_collection_due(
    db_path: Path,
    *,
    now_utc: datetime | None = None,
    min_hours: float = 70.0,
) -> tuple[bool, str]:
    """Return (is_due, reason). Counts from the last run that fetched with complete/incomplete (E4)."""
    if not db_path.is_file():
        return True, "Database does not exist yet"
    now = now_utc or datetime.now(timezone.utc)
    conn = init_db(db_path)
    try:
        row = conn.execute(
            """
            SELECT snapshot_date, MAX(started_at) AS last_ts
            FROM snapshots
            WHERE requests_count > 0 AND status IN ('complete', 'incomplete')
            """
        ).fetchone()
    finally:
        conn.close()
    if row is None or not row["last_ts"]:
        return True, "No prior non-error snapshot with requests"
    try:
        last_dt = datetime.fromisoformat(str(row["last_ts"]).replace("Z", "+00:00"))
    except ValueError:
        return True, f"Unparseable last timestamp {row['last_ts']!r}"
    age_hours = (now - last_dt).total_seconds() / 3600.0
    if age_hours < min_hours:
        return False, f"Last non-error run was {age_hours:.1f}h ago (< {min_hours:.0f}h)"
    return True, f"Last non-error run was {age_hours:.1f}h ago (>= {min_hours:.0f}h)"


def can_force_run(
    db_path: Path,
    *,
    now_utc: datetime | None = None,
    min_hours: float = 24.0,
) -> tuple[bool, str]:
    """Return (allowed, reason). Refuses forced runs < 24h after the previous run started."""
    if not db_path.is_file():
        return True, "Database does not exist yet"
    now = now_utc or datetime.now(timezone.utc)
    conn = init_db(db_path)
    try:
        row = conn.execute(
            "SELECT MAX(started_at) AS last_ts FROM snapshots"
        ).fetchone()
    finally:
        conn.close()
    if row is None or not row["last_ts"]:
        return True, "No prior run recorded"
    try:
        last_dt = datetime.fromisoformat(str(row["last_ts"]).replace("Z", "+00:00"))
    except ValueError:
        return True, f"Unparseable last timestamp {row['last_ts']!r}"
    age_hours = (now - last_dt).total_seconds() / 3600.0
    if age_hours < min_hours:
        return (
            False,
            f"Forced run refused: previous run started {age_hours:.1f}h ago (< {min_hours:.0f}h)",
        )
    return True, f"Previous run started {age_hours:.1f}h ago (>= {min_hours:.0f}h)"


def _robots_guard_allows(
    conn: sqlite3.Connection,
    company: CompanyConfig,
    *,
    now_utc: datetime,
) -> bool:
    """Return False if a robots_exception company was fetched < 72h ago (E1)."""
    if not company.robots_exception:
        return True
    row = conn.execute(
        "SELECT last_request_at FROM companies WHERE id = ?",
        (company.id,),
    ).fetchone()
    if row is None or not row["last_request_at"]:
        return True
    try:
        last_dt = datetime.fromisoformat(str(row["last_request_at"]).replace("Z", "+00:00"))
    except ValueError:
        return True
    return (now_utc - last_dt) >= timedelta(hours=72)


def run_collection(
    *,
    snapshot_date: str,
    db_path: Path = DEFAULT_DB_PATH,
    config_path: Path = DEFAULT_CONFIG_PATH,
    replay_dir: Path | None = None,
    company_ids: list[str] | None = None,
    max_detail_fetches: int = DEFAULT_DETAIL_CAP,
    fallback_fixtures: bool = False,
    now_utc: datetime | None = None,
    workday_inbox_dir: Path | None = None,
) -> tuple[list[SnapshotSummary], int]:
    """Run one collection pass across active group-A companies and return (summaries, exit_code)."""
    cfg = load_config(config_path)
    selected = [c for c in cfg.companies if c.group == "A"]
    if company_ids:
        wanted = set(company_ids)
        selected = [c for c in selected if c.id in wanted]

    run_id = f"{snapshot_date}-{int(time.time() * 1000)}"
    now = now_utc or datetime.now(timezone.utc)
    conn = init_db(db_path)
    live_fetcher = None if replay_dir is not None else PoliteFetcher()
    sitemap_cache: dict[str, tuple[int | None, bytes]] = {}
    skipped_guard: list[str] = []

    try:
        known_by_company, reserved_by_company, total_reserved = _load_detail_queues(
            conn, max_detail_fetches
        )
        remaining_unreserved = max(0, max_detail_fetches - total_reserved)
        summaries: list[SnapshotSummary] = []

        for company in selected:
            if replay_dir is None and not _robots_guard_allows(conn, company, now_utc=now):
                skipped_guard.append(company.id)
                print(
                    f"{company.id} | {company.reader} | SKIPPED (72h robots_exception guard)"
                )
                continue
            reserved_ids = reserved_by_company.get(company.id, set())
            company_cap = len(reserved_ids) + remaining_unreserved

            if replay_dir is None and company.reader == "workday" and workday_inbox_dir is not None:
                read_result = load_workday_inbox_result(workday_inbox_dir, company.id, snapshot_date)
            else:
                fetcher = (
                    ReplayFetcher(
                        replay_dir,
                        company,
                        snapshot_date,
                        fallback_fixtures=fallback_fixtures,
                    )
                    if replay_dir is not None
                    else live_fetcher
                )
                read_result = _read_company(
                    company,
                    fetcher,
                    detail_cap=company_cap,
                    known_text_ids=known_by_company.get(company.id, set()),
                    priority_detail_ids=reserved_ids,
                    sitemap_cache=sitemap_cache,
                )

            # Reclaim unused reserved slots and deduct unreserved detail calls used
            if read_result.detail_fetches_performed > len(reserved_ids):
                used_unreserved = read_result.detail_fetches_performed - len(reserved_ids)
                remaining_unreserved = max(0, remaining_unreserved - used_unreserved)
            else:
                unused_reserved = len(reserved_ids) - read_result.detail_fetches_performed
                remaining_unreserved += unused_reserved

            summary = apply_company_read(
                conn,
                company,
                read_result,
                snapshot_date=snapshot_date,
                run_id=run_id,
            )
            summaries.append(summary)
    finally:
        conn.close()

    # Order summary: failed / non-complete and red companies first
    ordered = sorted(
        summaries,
        key=lambda s: (
            0 if (s.status != "complete" or s.health_status == "red") else 1,
            s.company_id,
        ),
    )
    for s in ordered:
        flag = " [RED]" if s.health_status == "red" else ""
        reason = f" ({s.failure_reason})" if s.failure_reason else ""
        print(
            f"{s.company_id} | {s.reader} | http={s.http_status} | {s.status}{reason}{flag} | "
            f"found={s.postings_found} | open={s.open_count} | "
            f"+{s.opened_count}/-{s.closed_count}/re={s.reopened_count}/rep={s.repost_count} | "
            f"req={s.requests_count} | bytes={s.bytes_downloaded} | sec={s.elapsed_seconds:.2f}"
        )

    errors = sum(1 for s in summaries if s.status == "error")
    incomplete = sum(1 for s in summaries if s.status == "incomplete")
    blocked = sum(1 for s in summaries if s.status == "blocked")
    red = sum(1 for s in summaries if s.health_status == "red")
    summary_line = (
        f"RUN SUMMARY | date={snapshot_date} | companies={len(summaries)} | "
        f"complete={len(summaries) - errors - incomplete - blocked} | "
        f"incomplete={incomplete} | blocked={blocked} | error={errors} | red={red}"
    )
    print(summary_line)

    step_summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if step_summary_path:
        md_lines = [
            f"### Run `{snapshot_date}`",
            "",
            f"- **Companies:** {len(summaries)} (skipped by 72h guard: {len(skipped_guard)})",
            f"- **Complete:** {len(summaries) - errors - incomplete - blocked} | **Incomplete:** {incomplete} | **Blocked:** {blocked} | **Error:** {errors} | **Red:** {red}",
            "",
            "| Company | Reader | HTTP | Status | Found | Open | + / - / re / rep | Req | Bytes |",
            "| --- | --- | ---: | --- | ---: | ---: | --- | ---: | ---: |",
        ]
        for s in ordered:
            st = f"{s.status}" + (f" ({s.failure_reason})" if s.failure_reason else "")
            if s.health_status == "red":
                st += " [RED]"
            md_lines.append(
                f"| `{s.company_id}` | `{s.reader}` | {s.http_status or '—'} | {st} | "
                f"{s.postings_found} | {s.open_count} | +{s.opened_count}/-{s.closed_count}/{s.reopened_count}/{s.repost_count} | "
                f"{s.requests_count} | {s.bytes_downloaded} |"
            )
        with open(step_summary_path, "a", encoding="utf-8") as fh:
            fh.write("\n".join(md_lines) + "\n")

    exit_code = 1 if errors > 0 else 0
    return summaries, exit_code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Company Watch Denmark snapshot collection.")
    parser.add_argument("--date", default="", help="Snapshot date (YYYY-MM-DD).")
    parser.add_argument("--replay", type=Path, default=None, help="Replay from saved fixture directory.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH, help="SQLite database path.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH, help="companies.yaml path.")
    parser.add_argument("--companies", type=str, default="", help="Comma-separated company IDs.")
    parser.add_argument("--max-detail-fetches", type=int, default=DEFAULT_DETAIL_CAP)
    parser.add_argument("--fallback-fixtures", action="store_true")
    parser.add_argument("--workday-inbox", type=Path, default=None, help="Directory of local Workday inbox JSONs.")
    parser.add_argument("--check-due", action="store_true", help="Check whether 3-day schedule is due.")
    parser.add_argument("--check-force", action="store_true", help="Check whether a forced run is allowed (24h guard).")
    args = parser.parse_args(argv)

    if args.check_due:
        due, reason = is_collection_due(args.db)
        print(f"DUE={'true' if due else 'false'} | {reason}")
        return 0
    if args.check_force:
        allowed, reason = can_force_run(args.db)
        print(f"ALLOW_FORCE={'true' if allowed else 'false'} | {reason}")
        return 0 if allowed else 1
    if not args.date:
        parser.error("--date is required unless --check-due is specified")

    ids = [x.strip() for x in args.companies.split(",") if x.strip()] or None
    _, exit_code = run_collection(
        snapshot_date=args.date,
        db_path=args.db,
        config_path=args.config,
        replay_dir=args.replay,
        company_ids=ids,
        max_detail_fetches=args.max_detail_fetches,
        fallback_fixtures=args.fallback_fixtures,
        workday_inbox_dir=args.workday_inbox,
    )
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
