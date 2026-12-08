"""30-day repost deduplication (Data Contract v2 rule 5 + nordic-jobs-pipeline)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from collector.shared.title_norm import title_norm

REPOST_WINDOW_DAYS = 30


@dataclass(frozen=True)
class PriorPosting:
    """Minimal prior posting record needed to evaluate repost status."""

    uid: str
    company_id: str
    title_norm: str
    status: str
    closed_date: str | None = None
    repost_of: str | None = None
    first_seen: str | None = None
    last_seen: str | None = None


def make_repost_key(company_id: str, raw_title: str) -> str:
    """Build canonical repost key '<company_id>|<title_norm>' (location excluded)."""
    norm = title_norm(raw_title)
    if not company_id or not norm:
        return ""
    return f"{company_id}|{norm}"


def find_repost_of(
    candidates: Iterable[PriorPosting],
    *,
    company_id: str,
    raw_title: str,
    snapshot_date: str,
) -> str | None:
    """Return the uid of the counted posting this posting is a repost of, or None.

    Per Data Contract v2 rule 5: a new uid with the same company_id and title_norm
    as a counted posting (repost_of is None) that is currently open OR was closed
    strictly less than 30 days before snapshot_date is a repost.
    """
    norm = title_norm(raw_title)
    if not company_id or not norm:
        return None

    snap_day = date.fromisoformat(snapshot_date)
    matches: list[PriorPosting] = []

    for cand in candidates:
        if cand.repost_of is not None:
            continue
        if cand.company_id != company_id or cand.title_norm != norm:
            continue
        if cand.status == "open":
            matches.append(cand)
        elif cand.status == "closed" and cand.closed_date:
            days_closed = (snap_day - date.fromisoformat(cand.closed_date)).days
            if 0 <= days_closed < REPOST_WINDOW_DAYS:
                matches.append(cand)

    if not matches:
        return None

    matches.sort(
        key=lambda c: (
            1 if c.status == "open" else 0,
            c.last_seen or c.closed_date or "",
            c.first_seen or "",
            c.uid,
        ),
        reverse=True,
    )
    return matches[0].uid
