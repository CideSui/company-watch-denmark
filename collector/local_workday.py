"""Local Workday collector for Windows Task Scheduler -> workday-inbox branch (Round 6 A2, Round 7 B2/B3)."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import tempfile
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from collector.readers import workday
from collector.readers.base import NormalizedPosting, ReadResult
from collector.shared.config import load_config
from collector.shared.http import PoliteFetcher

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = REPO_ROOT / "companies.yaml"
DEFAULT_STATE_PATH = REPO_ROOT / "data" / "workday_local_state.json"
DEFAULT_INBOX_DIR = REPO_ROOT / "data" / "workday_inbox"
_FILE_DATE_RE = re.compile(r"^(.+)_(\d{4}-\d{2}-\d{2})\.json$")
MAX_LOG_LINES = 200
MAX_FILES_PER_COMPANY = 2
LOCAL_FETCH_GUARD_HOURS = 40


def default_log_path() -> Path:
    """Return a log file path outside the Git repository."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "company-watch-denmark" / "local_workday.log"
    return Path.home() / ".company-watch-denmark" / "local_workday.log"


def _append_log_line(
    log_path: Path,
    *,
    now: datetime,
    result: str,
    companies_summary: str,
    error: str = "",
) -> None:
    """Append one compact status line and keep only the last MAX_LOG_LINES lines."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    ts = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    err_clean = error.replace("\n", " ").strip()
    line = f"{ts} | result={result} | companies={companies_summary}" + (f" | error={err_clean}" if err_clean else "")
    existing: list[str] = []
    if log_path.is_file():
        try:
            existing = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            existing = []
    lines = (existing + [line])[-MAX_LOG_LINES:]
    log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def prune_inbox_dir(inbox_dir: Path, *, keep_per_company: int = MAX_FILES_PER_COMPANY) -> int:
    """Keep only the newest keep_per_company JSON files per company in inbox_dir."""
    if not inbox_dir.is_dir():
        return 0
    by_company: dict[str, list[tuple[str, Path]]] = {}
    for p in inbox_dir.glob("*.json"):
        m = _FILE_DATE_RE.match(p.name)
        if not m:
            continue
        cid, dt_str = m.group(1), m.group(2)
        by_company.setdefault(cid, []).append((dt_str, p))

    removed = 0
    for cid, items in by_company.items():
        items.sort(key=lambda x: x[0], reverse=True)
        for _, old_path in items[keep_per_company:]:
            old_path.unlink(missing_ok=True)
            removed += 1
    return removed


def _read_state(state_path: Path) -> dict[str, Any]:
    if not state_path.is_file():
        return {}
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError, ValueError):
        return {}


def _read_last_fetch(state_path: Path) -> datetime | None:
    data = _read_state(state_path)
    ts = data.get("last_fetch_at")
    if not ts:
        return None
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return None


def _write_state(
    state_path: Path,
    *,
    last_fetch_at: datetime | None,
    snapshot_date: str | None,
    pending_push: bool,
) -> None:
    state_path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {"pending_push": pending_push}
    if last_fetch_at is not None:
        payload["last_fetch_at"] = last_fetch_at.strftime("%Y-%m-%dT%H:%M:%SZ")
    if snapshot_date is not None:
        payload["snapshot_date"] = snapshot_date
    state_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def serialize_read_result(company_id: str, snapshot_date: str, res: ReadResult) -> dict[str, Any]:
    """Serialize a ReadResult (without large raw body blobs) for workday-inbox."""
    return {
        "company_id": company_id,
        "snapshot_date": snapshot_date,
        "status": res.status,
        "http_status": res.http_status,
        "error": res.error,
        "requests": res.requests,
        "bytes": res.bytes,
        "seconds": round(res.seconds, 3),
        "raw_count": res.raw_count,
        "warnings": list(res.warnings),
        "detail_fetches_eligible": res.detail_fetches_eligible,
        "detail_fetches_performed": res.detail_fetches_performed,
        "postings": [asdict(p) for p in res.postings],
    }


def deserialize_read_result(payload: dict[str, Any]) -> ReadResult:
    """Reconstruct a ReadResult from a serialized workday-inbox JSON file."""
    postings = [NormalizedPosting(**item) for item in payload.get("postings", [])]
    return ReadResult(
        status=payload["status"],
        postings=postings,
        requests=int(payload.get("requests") or 0),
        bytes=int(payload.get("bytes") or 0),
        seconds=float(payload.get("seconds") or 0.0),
        warnings=list(payload.get("warnings") or []),
        raw_count=int(payload.get("raw_count") or len(postings)),
        http_status=payload.get("http_status"),
        error=payload.get("error"),
        detail_fetches_eligible=int(payload.get("detail_fetches_eligible") or 0),
        detail_fetches_performed=int(payload.get("detail_fetches_performed") or 0),
    )


def load_workday_inbox_result(
    inbox_dir: Path,
    company_id: str,
    snapshot_date: str,
    *,
    max_age_days: int = 3,
) -> ReadResult:
    """Return the newest inbox ReadResult <= max_age_days old, else blocked(no_local_fetch)."""
    if not inbox_dir.is_dir():
        return ReadResult(status="blocked", error="no_local_fetch")

    target_day = date.fromisoformat(snapshot_date)
    best_path: Path | None = None
    best_day: date | None = None

    for path in inbox_dir.glob(f"{company_id}_*.json"):
        m = _FILE_DATE_RE.match(path.name)
        if not m or m.group(1) != company_id:
            continue
        try:
            f_day = date.fromisoformat(m.group(2))
        except ValueError:
            continue
        age = (target_day - f_day).days
        if 0 <= age <= max_age_days and (best_day is None or f_day > best_day):
            best_day = f_day
            best_path = path

    if best_path is None:
        return ReadResult(status="blocked", error="no_local_fetch")

    payload = json.loads(best_path.read_text(encoding="utf-8"))
    return deserialize_read_result(payload)


def push_inbox_branch(inbox_dir: Path, repo_root: Path = REPO_ROOT) -> None:
    """Prune to newest 2 files per company and force-push as single-commit orphan branch 'workday-inbox'."""
    prune_inbox_dir(inbox_dir, keep_per_company=MAX_FILES_PER_COMPANY)
    origin_url = subprocess.check_output(
        ["git", "-C", str(repo_root), "remote", "get-url", "origin"],
        text=True,
    ).strip()
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        for p in inbox_dir.glob("*.json"):
            (tmp_path / p.name).write_bytes(p.read_bytes())
        subprocess.run(["git", "-C", str(tmp_path), "init", "-b", "workday-inbox"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(tmp_path), "add", "."], check=True, capture_output=True)
        subprocess.run(
            ["git", "-C", str(tmp_path), "commit", "-m", f"Workday inbox {date.today().isoformat()}"],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "-C", str(tmp_path), "push", "--force", origin_url, "workday-inbox"],
            check=True,
        )


def run_local_workday(
    *,
    snapshot_date: str | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    state_path: Path = DEFAULT_STATE_PATH,
    inbox_dir: Path = DEFAULT_INBOX_DIR,
    log_path: Path | None = None,
    max_detail_fetches: int = 40,
    force: bool = False,
    push: bool = True,
    now_utc: datetime | None = None,
    fetcher: Any | None = None,
) -> dict[str, Any]:
    """Fetch Workday companies locally if >= 40h since last run and optionally push workday-inbox."""
    now = now_utc or datetime.now(timezone.utc)
    snap_date = snapshot_date or now.date().isoformat()
    active_log = log_path or default_log_path()

    try:
        state = _read_state(state_path)
        pending_push = bool(state.get("pending_push"))
        last_dt = _read_last_fetch(state_path)
        last_snap = state.get("snapshot_date")

        if not force and last_dt is not None and (now - last_dt) < timedelta(hours=LOCAL_FETCH_GUARD_HOURS):
            age_h = (now - last_dt).total_seconds() / 3600.0
            if push and pending_push and inbox_dir.is_dir():
                try:
                    push_inbox_branch(inbox_dir)
                except Exception as exc:
                    _append_log_line(
                        active_log,
                        now=now,
                        result="error",
                        companies_summary="pending_push_retry",
                        error=str(exc),
                    )
                    raise
                _write_state(state_path, last_fetch_at=last_dt, snapshot_date=last_snap, pending_push=False)
                _append_log_line(
                    active_log,
                    now=now,
                    result="pushed_pending",
                    companies_summary=f"age_h={age_h:.1f}",
                )
                print(f"Pushed pending workday-inbox files (last fetch {age_h:.1f}h ago).")
                return {"skipped": True, "pushed_pending": True, "age_hours": round(age_h, 1)}

            _append_log_line(
                active_log,
                now=now,
                result="skipped",
                companies_summary=f"age_h={age_h:.1f}",
            )
            print(f"Skipping local Workday fetch: last fetch was {age_h:.1f}h ago (< {LOCAL_FETCH_GUARD_HOURS}h).")
            return {"skipped": True, "age_hours": round(age_h, 1)}

        cfg = load_config(config_path)
        wd_companies = [c for c in cfg.companies if c.group == "A" and c.reader == "workday"]
        inbox_dir.mkdir(parents=True, exist_ok=True)
        active_fetcher = fetcher or PoliteFetcher()

        remaining_cap = max_detail_fetches
        results_summary: list[dict[str, Any]] = []

        for co in wd_companies:
            res = workday.read(co, active_fetcher, max_detail_fetches=remaining_cap)
            remaining_cap = max(0, remaining_cap - res.detail_fetches_performed)
            out_file = inbox_dir / f"{co.id}_{snap_date}.json"
            out_file.write_text(
                json.dumps(serialize_read_result(co.id, snap_date, res), ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            results_summary.append(
                {"company_id": co.id, "status": res.status, "postings": len(res.postings), "http": res.http_status}
            )
            print(f"{co.id} | {res.status} | http={res.http_status} | postings={len(res.postings)} | req={res.requests}")

        prune_inbox_dir(inbox_dir, keep_per_company=MAX_FILES_PER_COMPANY)
        summary_str = ",".join(f"{r['company_id']}:{r['status']}({r['postings']})" for r in results_summary)

        if push:
            _write_state(state_path, last_fetch_at=now, snapshot_date=snap_date, pending_push=True)
            try:
                push_inbox_branch(inbox_dir)
            except Exception as exc:
                _append_log_line(
                    active_log,
                    now=now,
                    result="push_failed",
                    companies_summary=summary_str,
                    error=str(exc),
                )
                raise
            _write_state(state_path, last_fetch_at=now, snapshot_date=snap_date, pending_push=False)
            print("Pushed workday-inbox branch to origin.")
        else:
            _write_state(state_path, last_fetch_at=now, snapshot_date=snap_date, pending_push=False)

        _append_log_line(
            active_log,
            now=now,
            result="ok",
            companies_summary=summary_str,
        )
        return {"skipped": False, "snapshot_date": snap_date, "companies": results_summary}
    except Exception as exc:
        # Ensure unexpected exceptions are also logged without duplicating already-logged push errors.
        if not isinstance(exc, subprocess.CalledProcessError):
            _append_log_line(
                active_log,
                now=now,
                result="error",
                companies_summary="none",
                error=str(exc),
            )
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fetch Workday companies locally for workday-inbox.")
    parser.add_argument("--date", default="", help="Snapshot date YYYY-MM-DD (default: today UTC).")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--state", type=Path, default=DEFAULT_STATE_PATH)
    parser.add_argument("--inbox-dir", type=Path, default=DEFAULT_INBOX_DIR)
    parser.add_argument("--log-file", type=Path, default=None, help="Override log path outside Git.")
    parser.add_argument("--force", action="store_true", help="Ignore 40h guard.")
    parser.add_argument("--no-push", action="store_true", help="Write files without pushing to origin.")
    args = parser.parse_args(argv)

    run_local_workday(
        snapshot_date=args.date or None,
        config_path=args.config,
        state_path=args.state,
        inbox_dir=args.inbox_dir,
        log_path=args.log_file,
        force=args.force,
        push=not args.no_push,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
