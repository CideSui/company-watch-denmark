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


def test_local_workday_inbox_fresh_stale_and_72h_guard(tmp_path: Path) -> None:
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

    # 72h guard on run_local_workday
    state = tmp_path / "state.json"
    now = datetime(2027, 1, 4, 8, 0, tzinfo=timezone.utc)
    state.write_text(json.dumps({"last_fetch_at": now.strftime("%Y-%m-%dT%H:%M:%SZ")}), encoding="utf-8")
    skipped = run_local_workday(
        state_path=state,
        inbox_dir=inbox,
        push=False,
        now_utc=now + timedelta(hours=24),
    )
    assert skipped["skipped"] is True
