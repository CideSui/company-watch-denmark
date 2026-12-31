"""Tests for collector.local_workday and --workday-inbox integration."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from collector.local_workday import (
    load_workday_inbox_result,
    run_local_workday,
    serialize_read_result,
)
from collector.readers.base import NormalizedPosting, ReadResult
from collector.run import run_collection


def test_local_workday_inbox_fresh_stale_and_40h_guard(tmp_path: Path, monkeypatch) -> None:
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    res = ReadResult(
        status="complete",
        http_status=200,
        requests=1,
        bytes=1234,
        postings=[
            NormalizedPosting(
                source_job_id="R999",
                title="Embedded Software Engineer",
                url="https://example.com/R999",
                city="Ballerup",
                country="Denmark",
                published_date=None,
                work_mode="no text",
                work_mode_source=None,
                text=None,
            )
        ],
    )
    (inbox / "gn_2027-01-04.json").write_text(
        json.dumps(serialize_read_result("gn", "2027-01-04", res)),
        encoding="utf-8",
    )

    # Fresh (<= 3 days) -> loaded cleanly
    loaded = load_workday_inbox_result(inbox, "gn", "2027-01-07")
    assert loaded.status == "complete"
    assert len(loaded.postings) == 1 and loaded.postings[0].source_job_id == "R999"

    # Stale (> 3 days) or missing -> blocked with no_local_fetch
    stale = load_workday_inbox_result(inbox, "gn", "2027-01-08")
    assert stale.status == "blocked" and stale.error == "no_local_fetch"

    missing = load_workday_inbox_result(inbox, "lego", "2027-01-07")
    assert missing.status == "blocked" and missing.error == "no_local_fetch"

    # Integration with run_collection(--workday-inbox): missing inbox sets failure_reason='no_local_fetch' and exit_code=0
    db_path = tmp_path / "watch.sqlite"
    summaries, code = run_collection(
        snapshot_date="2027-01-07",
        db_path=db_path,
        company_ids=["gn", "lego"],
        workday_inbox_dir=inbox,
    )
    assert code == 0
    by_id = {s.company_id: s for s in summaries}
    assert by_id["gn"].status == "complete" and by_id["gn"].open_count == 1
    assert by_id["lego"].status == "blocked" and by_id["lego"].failure_reason == "no_local_fetch"

    # 40h guard on run_local_workday: 24h and 39h skip, 41h fetches
    from collector import local_workday as lw

    state = tmp_path / "state.json"
    log_file = tmp_path / "local_workday.log"
    now = datetime(2027, 1, 4, 8, 0, tzinfo=timezone.utc)
    state.write_text(json.dumps({"last_fetch_at": now.strftime("%Y-%m-%dT%H:%M:%SZ")}), encoding="utf-8")

    skipped_24 = run_local_workday(
        state_path=state,
        inbox_dir=inbox,
        log_path=log_file,
        push=False,
        now_utc=now + timedelta(hours=24),
    )
    assert skipped_24["skipped"] is True
    assert log_file.is_file()
    assert "result=skipped" in log_file.read_text(encoding="utf-8")

    skipped_39 = run_local_workday(
        state_path=state,
        inbox_dir=inbox,
        log_path=log_file,
        push=False,
        now_utc=now + timedelta(hours=39),
    )
    assert skipped_39["skipped"] is True

    fetch_calls: list[str] = []

    def _fake_read(co, fetcher, max_detail_fetches=40):
        fetch_calls.append(co.id)
        return ReadResult(status="complete", http_status=200, requests=1, bytes=10, postings=[])

    monkeypatch.setattr(lw.workday, "read", _fake_read)
    fetched_41 = run_local_workday(
        state_path=state,
        inbox_dir=inbox,
        log_path=log_file,
        push=False,
        now_utc=now + timedelta(hours=41),
        fetcher=object(),
    )
    assert fetched_41["skipped"] is False
    assert len(fetch_calls) > 0


def test_local_workday_prune_log_cap_and_pending_push_retry(tmp_path: Path, monkeypatch) -> None:
    from collector import local_workday as lw

    inbox = tmp_path / "inbox"
    inbox.mkdir()
    for d in ("2027-01-01", "2027-01-04", "2027-01-07", "2027-01-10"):
        (inbox / f"gn_{d}.json").write_text("{}", encoding="utf-8")
    removed = lw.prune_inbox_dir(inbox, keep_per_company=2)
    assert removed == 2
    assert sorted(p.name for p in inbox.glob("*.json")) == ["gn_2027-01-07.json", "gn_2027-01-10.json"]

    # Log file keeps last 200 lines
    log_file = tmp_path / "local_workday.log"
    base = datetime(2027, 1, 1, 0, 0, tzinfo=timezone.utc)
    for i in range(215):
        lw._append_log_line(log_file, now=base + timedelta(minutes=i), result="ok", companies_summary=f"i={i}")
    lines = log_file.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 200
    assert "i=214" in lines[-1]
    assert "i=14" not in lines[0]

    # Pending push retry succeeds inside 40h window
    state = tmp_path / "state.json"
    state.write_text(
        json.dumps(
            {
                "last_fetch_at": base.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "snapshot_date": "2027-01-01",
                "pending_push": True,
            }
        ),
        encoding="utf-8",
    )
    pushed: list[Path] = []
    monkeypatch.setattr(lw, "push_inbox_branch", lambda p: pushed.append(p))
    res = lw.run_local_workday(
        state_path=state,
        inbox_dir=inbox,
        log_path=log_file,
        push=True,
        now_utc=base + timedelta(hours=10),
    )
    assert res["skipped"] is True
    assert res["pushed_pending"] is True
    assert len(pushed) == 1
    assert json.loads(state.read_text(encoding="utf-8"))["pending_push"] is False
