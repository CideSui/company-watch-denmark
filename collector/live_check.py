"""One-shot live verification across all 31 companies (C5) and pending Kamstrup (C6)."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from datetime import date
from pathlib import Path
from typing import Any

from collector.readers import json_api, rss, sap_sitemap, sap_xml, schema_page, workday
from collector.readers.base import FormatChangeError, ReadResult
from collector.shared.config import CompanyConfig, load_config
from collector.shared.http import PoliteFetcher

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = REPO_ROOT / "fixtures"
MAX_FIXTURE_BYTES = 45 * 1024 * 1024

COMPANIES_WITH_DEC4_FIXTURES: frozenset[str] = frozenset(
    {
        "terma",
        "ambu",
        "lego",
        "ws-audiology",
        "force-technology",
        "skov",
        "soundboks",
        "teton",
        "beumer",
        "schneider-kolding",
        "gatehouse",
    }
)


def _update_sha256sums(new_files: list[Path]) -> None:
    if not new_files:
        return
    sums_path = FIXTURES_DIR / "SHA256SUMS.txt"
    entries: dict[str, str] = {}
    if sums_path.exists():
        for line in sums_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                digest, name = line.strip().split(maxsplit=1)
                entries[name] = digest
    for path in new_files:
        entries[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    ordered = [f"{entries[name]}  {name}" for name in sorted(entries)]
    sums_path.write_text("\n".join(ordered) + "\n", encoding="utf-8")


def _run_company(
    company: CompanyConfig,
    fetcher: PoliteFetcher,
    *,
    detail_budget: int,
    sitemap_cache: dict[str, tuple[int | None, bytes]],
    bo_meta_path: Path | None,
) -> ReadResult:
    if (
        company.id == "bang-olufsen"
        and bo_meta_path is not None
        and bo_meta_path.is_file()
        and (FIXTURES_DIR / "sap_xml_bang-olufsen_2026-12-08.xml").is_file()
    ):
        meta = json.loads(bo_meta_path.read_text(encoding="utf-8"))
        raw_bytes = (FIXTURES_DIR / "sap_xml_bang-olufsen_2026-12-08.xml").read_bytes()
        try:
            raw_count, postings = sap_xml.parse_sap_xml(raw_bytes, company)
            return ReadResult(
                status="complete",
                postings=postings,
                requests=1,
                bytes=len(raw_bytes),
                seconds=float(meta.get("seconds", 0.0)),
                raw_count=raw_count,
                http_status=int(meta.get("http_status", 200)),
                primary_raw_body=raw_bytes,
                primary_raw_ext="xml",
            )
        except FormatChangeError as exc:
            return ReadResult(
                status="error",
                requests=1,
                bytes=len(raw_bytes),
                seconds=float(meta.get("seconds", 0.0)),
                http_status=int(meta.get("http_status", 200)),
                error=f"format_change: {exc}",
            )

    if company.reader == "sap_xml":
        return sap_xml.read(company, fetcher)
    if company.reader == "sap_sitemap":
        sitemap_url = f"https://{company.source['host']}/sitemap.xml"
        cached = sitemap_cache.get(sitemap_url)
        res = sap_sitemap.read(
            company,
            fetcher,
            max_detail_fetches=detail_budget,
            cached_primary=cached,
        )
        if cached is None and res.primary_raw_body is not None and res.http_status == 200:
            sitemap_cache[sitemap_url] = (res.http_status, res.primary_raw_body)
        return res
    if company.reader == "workday":
        return workday.read(company, fetcher, max_detail_fetches=detail_budget)
    if company.reader == "rss":
        return rss.read(company, fetcher)
    if company.reader == "json_api":
        return json_api.read(company, fetcher, max_detail_fetches=detail_budget)
    if company.reader == "schema_page":
        return schema_page.read(company, fetcher)
    raise ValueError(f"Unknown reader: {company.reader}")


def _check_kamstrup(pending: list[dict[str, Any]], fetcher: PoliteFetcher, today_str: str) -> tuple[dict[str, Any], Path | None]:
    kam = next((p for p in pending if p.get("id") == "kamstrup"), None)
    if not kam:
        return {"id": "kamstrup", "status": "missing_from_pending"}, None
    url = str(kam["url"])
    started = time.monotonic()
    res = fetcher.get(url, headers={"Accept": "application/json"})
    sec = time.monotonic() - started
    raw = res.body or b""
    jobs_count: int | None = None
    saved_path: Path | None = None

    if res.status == "ok" and raw:
        try:
            parsed = json.loads(raw.decode("utf-8"))
            if isinstance(parsed, list):
                jobs_count = len(parsed)
            elif isinstance(parsed, dict):
                for key in ("jobs", "positions", "items", "data", "offers"):
                    if isinstance(parsed.get(key), list):
                        jobs_count = len(parsed[key])
                        break
            ext = "json"
        except (UnicodeDecodeError, json.JSONDecodeError):
            ext = "html"
        if len(raw) <= MAX_FIXTURE_BYTES and jobs_count:
            saved_path = FIXTURES_DIR / f"pending_hr_on_kamstrup_{today_str}.{ext}"
            saved_path.write_bytes(raw)

    return (
        {
            "id": "kamstrup",
            "status": res.status,
            "http_status": res.http_status,
            "bytes": len(raw),
            "seconds": round(sec, 2),
            "jobs_count": jobs_count,
            "error": res.error,
            "saved_fixture": saved_path.name if saved_path else None,
        },
        saved_path,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Live check all 31 Company Watch sources.")
    parser.add_argument("--max-detail-fetches", type=int, default=2)
    parser.add_argument("--budget", type=int, default=100)
    parser.add_argument("--only", type=str, default="")
    parser.add_argument("--reuse-bo-meta", type=str, default="")
    parser.add_argument("--check-pending", action="store_true")
    parser.add_argument("--json-out", type=str, default="")
    args = parser.parse_args(argv)

    cfg = load_config(REPO_ROOT / "companies.yaml")
    only_ids = {x.strip() for x in args.only.split(",") if x.strip()}
    companies = [c for c in cfg.companies if not only_ids or c.id in only_ids]

    fetcher = PoliteFetcher()
    today_str = date.today().isoformat()
    bo_meta_path = Path(args.reuse_bo_meta) if args.reuse_bo_meta else None
    sitemap_cache: dict[str, tuple[int | None, bytes]] = {}

    total_requests = 0
    total_bytes = 0
    total_seconds = 0.0
    total_detail_eligible = 0
    saved_fixtures: list[Path] = []
    results_summary: list[dict[str, Any]] = []

    for idx, company in enumerate(companies):
        remaining_companies = len(companies) - idx
        remaining_budget = max(0, args.budget - total_requests)
        # Reserve 1 request per remaining company so all 31 are always reached
        optional_budget = max(0, remaining_budget - remaining_companies)
        detail_cap = min(args.max_detail_fetches, optional_budget)

        res = _run_company(
            company,
            fetcher,
            detail_budget=detail_cap,
            sitemap_cache=sitemap_cache,
            bo_meta_path=bo_meta_path,
        )

        total_requests += res.requests
        total_bytes += res.bytes
        total_seconds += res.seconds
        total_detail_eligible += res.detail_fetches_eligible

        saved_name: str | None = None
        if (
            company.id not in COMPANIES_WITH_DEC4_FIXTURES
            and res.status == "complete"
            and res.primary_raw_body
            and len(res.primary_raw_body) <= MAX_FIXTURE_BYTES
        ):
            ext = res.primary_raw_ext or "dat"
            dest = FIXTURES_DIR / f"{company.reader}_{company.id}_{today_str}.{ext}"
            if not dest.exists():
                dest.write_bytes(res.primary_raw_body)
            saved_fixtures.append(dest)
            saved_name = dest.name

        warn_count = len(res.warnings)
        print(
            f"{company.id} | {company.reader} | http={res.http_status} | {res.status} | "
            f"raw={res.raw_count} | dk={len(res.postings)} | req={res.requests} | "
            f"bytes={res.bytes} | sec={res.seconds:.2f} | "
            f"detail={res.detail_fetches_performed}/{res.detail_fetches_eligible} | "
            f"warnings={warn_count}"
            + (f" | err={res.error}" if res.error else "")
        )

        results_summary.append(
            {
                "id": company.id,
                "name": company.name,
                "reader": company.reader,
                "vendor": company.vendor,
                "http_status": res.http_status,
                "status": res.status,
                "raw_count": res.raw_count,
                "dk_count": len(res.postings),
                "requests": res.requests,
                "bytes": res.bytes,
                "seconds": round(res.seconds, 2),
                "detail_performed": res.detail_fetches_performed,
                "detail_eligible": res.detail_fetches_eligible,
                "warnings": res.warnings,
                "error": res.error,
                "saved_fixture": saved_name,
            }
        )

    pending_result: dict[str, Any] | None = None
    if args.check_pending:
        pending_result, pending_path = _check_kamstrup(cfg.pending, fetcher, today_str)
        if pending_path is not None:
            saved_fixtures.append(pending_path)
        print(
            f"PENDING kamstrup | hr_on | http={pending_result.get('http_status')} | "
            f"{pending_result.get('status')} | jobs={pending_result.get('jobs_count')} | "
            f"bytes={pending_result.get('bytes')} | sec={pending_result.get('seconds')}"
            + (f" | err={pending_result.get('error')}" if pending_result.get("error") else "")
        )

    _update_sha256sums(saved_fixtures)

    print(
        f"TOTALS | companies={len(companies)} | requests={total_requests} | "
        f"bytes={total_bytes} ({total_bytes / (1024 * 1024):.2f} MB) | "
        f"seconds={total_seconds:.2f} | detail_eligible_full_run={total_detail_eligible} | "
        f"new_fixtures={len(saved_fixtures)}"
    )

    if args.json_out:
        payload = {
            "date": today_str,
            "companies": results_summary,
            "pending": pending_result,
            "totals": {
                "companies": len(companies),
                "requests": total_requests,
                "bytes": total_bytes,
                "seconds": round(total_seconds, 2),
                "detail_eligible_full_run": total_detail_eligible,
                "new_fixtures": [p.name for p in saved_fixtures],
            },
        }
        Path(args.json_out).write_text(json.dumps(payload, indent=2), encoding="utf-8")

    return 0


if __name__ == "__main__":
    sys.exit(main())
