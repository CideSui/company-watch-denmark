"""Snapshot, event, and failure-handling engine (Data Contract v2)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone

from collector.labels import LABELS_VERSION, is_unsolicited, label_posting
from collector.stack import update_posting_stack
from collector.readers.base import NormalizedPosting, ReadResult
from collector.readers.common import (
    extract_apply_deadline,
    extract_employment_type,
    is_foreign_based_in_title,
    normalize_city_and_region,
    sanitize_source_extra,
)
from collector.shared.config import CompanyConfig
from collector.shared.db import make_uid
from collector.shared.repost import REPOST_WINDOW_DAYS, PriorPosting, find_repost_of
from collector.shared.title_norm import title_norm


@dataclass(frozen=True)
class SnapshotSummary:
    """Per-company outcome returned by apply_company_read."""

    company_id: str
    reader: str
    snapshot_id: int
    snapshot_date: str
    status: str
    failure_reason: str | None
    http_status: int | None
    postings_found: int
    open_count: int
    opened_count: int
    closed_count: int
    reopened_count: int
    repost_count: int
    requests_count: int
    bytes_downloaded: int
    elapsed_seconds: float
    health_status: str
    consecutive_failures: int
    confirmed_prior_snapshot_id: int | None = None


def is_unsolicited_title(title: str) -> bool:
    """Delegate to collector.labels.is_unsolicited (kept for backward compatibility)."""
    return is_unsolicited(title)


def _upsert_labels(
    conn: sqlite3.Connection,
    uid: str,
    *,
    title: str,
    text: str | None,
    feed_work_mode: str | None,
    feed_work_mode_source: str | None,
    seniority_hint: str | None,
    updated_at: str,
) -> None:
    computed = label_posting(
        title,
        text,
        feed_work_mode=feed_work_mode,
        feed_work_mode_source=feed_work_mode_source,
        seniority_hint=seniority_hint,
    )
    conn.execute(
        """
        UPDATE postings
        SET ad_language = ?, work_mode = ?, work_mode_source = ?, labels_version = ?
        WHERE uid = ?
        """,
        (
            computed.ad_language,
            computed.work_mode,
            computed.work_mode_source,
            LABELS_VERSION,
            uid,
        ),
    )
    conn.execute(
        """
        INSERT INTO labels (
            uid, role_family, level, danish, security_clearance, degree,
            is_unsolicited, labels_version, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(uid) DO UPDATE SET
            role_family = excluded.role_family,
            level = excluded.level,
            danish = excluded.danish,
            security_clearance = excluded.security_clearance,
            degree = excluded.degree,
            is_unsolicited = excluded.is_unsolicited,
            labels_version = excluded.labels_version,
            updated_at = excluded.updated_at
        """,
        (
            uid,
            computed.role_family,
            computed.level,
            computed.danish,
            computed.security_clearance,
            computed.degree,
            1 if computed.is_unsolicited else 0,
            LABELS_VERSION,
            updated_at,
        ),
    )
    update_posting_stack(conn, uid, computed.role_family, text)


def recompute_stale_labels(conn: sqlite3.Connection, timestamp: str | None = None) -> int:
    """Recompute labels for any posting missing labels or on an older labels_version."""
    ts = timestamp or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = conn.execute(
        """
        SELECT p.uid, p.title, p.text, p.work_mode, p.work_mode_source
        FROM postings p
        LEFT JOIN labels l ON l.uid = p.uid
        WHERE p.labels_version IS NOT ? OR l.uid IS NULL
        """,
        (LABELS_VERSION,),
    ).fetchall()
    with conn:
        for row in rows:
            _upsert_labels(
                conn,
                row["uid"],
                title=row["title"],
                text=row["text"],
                feed_work_mode=row["work_mode"],
                feed_work_mode_source=row["work_mode_source"],
                seniority_hint=None,
                updated_at=ts,
            )
    return len(rows)


def upsert_company(conn: sqlite3.Connection, company: CompanyConfig) -> None:
    """Insert or update static company metadata without altering tracking/health fields."""
    conn.execute(
        """
        INSERT INTO companies (
            id, name, company_group, important, reader, vendor,
            source_json, brand_filter, robots_exception, evidence_url, source_kind
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            name = excluded.name,
            company_group = excluded.company_group,
            important = excluded.important,
            reader = excluded.reader,
            vendor = excluded.vendor,
            source_json = excluded.source_json,
            brand_filter = excluded.brand_filter,
            robots_exception = excluded.robots_exception,
            evidence_url = excluded.evidence_url,
            source_kind = excluded.source_kind
        """,
        (
            company.id,
            company.name,
            company.group,
            1 if company.important else 0,
            company.reader,
            company.vendor,
            json.dumps(company.source, sort_keys=True),
            company.brand_filter,
            1 if company.robots_exception else 0,
            company.evidence_url,
            company.source_kind,
        ),
    )


def _find_also_tracked_uid(
    conn: sqlite3.Connection,
    employer_name: str | None,
    norm_title: str,
    url: str,
) -> str | None:
    """Match a portal posting against existing open company postings by URL or employer + title_norm."""
    row = conn.execute(
        """
        SELECT p.uid
        FROM postings p
        JOIN companies c ON c.id = p.company_id
        WHERE c.source_kind = 'company' AND p.status = 'open' AND p.url = ?
        LIMIT 1
        """,
        (url,),
    ).fetchone()
    if row is not None:
        return row["uid"]
    if employer_name and norm_title:
        emp_low = employer_name.strip().lower()
        candidates = conn.execute(
            """
            SELECT p.uid, c.name
            FROM postings p
            JOIN companies c ON c.id = p.company_id
            WHERE c.source_kind = 'company' AND p.status = 'open' AND p.title_norm = ?
            """,
            (norm_title,),
        ).fetchall()
        for cand in candidates:
            c_low = cand["name"].strip().lower()
            if emp_low == c_low or emp_low in c_low or c_low in emp_low:
                return cand["uid"]
    return None


def _serialize_postings(postings: list[NormalizedPosting]) -> str:
    return json.dumps([asdict(p) for p in postings], ensure_ascii=False)


def _deserialize_postings(raw_json: str) -> list[NormalizedPosting]:
    items = json.loads(raw_json)
    return [NormalizedPosting(**item) for item in items]


def _dedupe_postings(postings: list[NormalizedPosting]) -> list[NormalizedPosting]:
    seen: set[str] = set()
    unique: list[NormalizedPosting] = []
    for p in postings:
        if is_foreign_based_in_title(p.title):
            continue
        if p.source_job_id not in seen:
            seen.add(p.source_job_id)
            unique.append(p)
    return unique


def _record_posting_text_version(
    conn: sqlite3.Connection,
    uid: str,
    text: str | None,
    captured_on: str,
) -> None:
    """Insert a new posting_texts row on first text capture or when text_hash changes."""
    if not text or not text.strip():
        return
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    latest = conn.execute(
        "SELECT version, text_hash FROM posting_texts WHERE uid = ? ORDER BY version DESC LIMIT 1",
        (uid,),
    ).fetchone()
    if latest is not None and latest["text_hash"] == digest:
        return
    next_version = (int(latest["version"]) + 1) if latest is not None else 1
    conn.execute(
        """
        INSERT INTO posting_texts (uid, version, captured_on, text_hash, text)
        VALUES (?, ?, ?, ?, ?)
        """,
        (uid, next_version, captured_on, digest, text),
    )


def _compute_v3_fields(
    p: NormalizedPosting, text: str | None
) -> tuple[str, str, str, str | None, str | None, str]:
    """Return (city_norm, region, cities_json, source_extra_json, apply_deadline, employment_type)."""
    city_norm, region, cities_list = normalize_city_and_region(
        p.city,
        title=p.title,
        text=text,
        extra_cities=p.cities,
    )
    cleaned_extra = sanitize_source_extra(p.source_extra)
    extra_json = json.dumps(cleaned_extra, ensure_ascii=False, sort_keys=True) if cleaned_extra else None
    deadline = p.apply_deadline or extract_apply_deadline(text)
    emp_type = (
        p.employment_type
        if p.employment_type != "unknown"
        else extract_employment_type(p.title, text)
    )
    return (
        city_norm,
        region,
        json.dumps(cities_list, ensure_ascii=False),
        extra_json,
        deadline,
        emp_type,
    )


def _recompute_company_health(conn: sqlite3.Connection, company_id: str) -> tuple[str, int]:
    rows = conn.execute(
        "SELECT status FROM snapshots WHERE company_id = ? ORDER BY id DESC",
        (company_id,),
    ).fetchall()
    streak = 0
    for row in rows:
        if row["status"] == "complete":
            break
        streak += 1
    health = "red" if streak >= 3 else "ok"
    conn.execute(
        "UPDATE companies SET health_status = ?, consecutive_failures = ? WHERE id = ?",
        (health, streak, company_id),
    )
    return health, streak


def _count_open_regular(conn: sqlite3.Connection, company_id: str) -> int:
    rows = conn.execute(
        "SELECT title FROM postings WHERE company_id = ? AND status = 'open'",
        (company_id,),
    ).fetchall()
    return sum(1 for r in rows if not is_unsolicited_title(r["title"]))


def _classify_failure_reason(read_result: ReadResult) -> str:
    err = read_result.error or ""
    if read_result.status == "incomplete" and err:
        return err
    if read_result.status == "blocked":
        if err == "no_local_fetch":
            return "no_local_fetch"
        if "bot_check" in err:
            return "bot_check"
        if read_result.http_status in (403, 429):
            return f"http_{read_result.http_status}"
        return "blocked"
    if err.startswith("format_change:"):
        return "format_change"
    if read_result.http_status:
        return f"http_{read_result.http_status}"
    return "network_error"


def _apply_complete_snapshot_postings(
    conn: sqlite3.Connection,
    company: CompanyConfig,
    postings: list[NormalizedPosting],
    *,
    snapshot_id: int,
    snapshot_date: str,
    updated_at: str,
) -> dict[str, int]:
    prior_complete = conn.execute(
        """
        SELECT id, snapshot_date
        FROM snapshots
        WHERE company_id = ? AND status = 'complete' AND id < ?
        ORDER BY id DESC
        LIMIT 1
        """,
        (company.id, snapshot_id),
    ).fetchone()

    is_first_complete = prior_complete is None
    prev_complete_date = prior_complete["snapshot_date"] if prior_complete is not None else None

    if is_first_complete:
        conn.execute(
            """
            UPDATE companies
            SET tracking_started = COALESCE(tracking_started, ?)
            WHERE id = ?
            """,
            (snapshot_date, company.id),
        )

    existing_rows = conn.execute(
        "SELECT * FROM postings WHERE company_id = ?",
        (company.id,),
    ).fetchall()
    existing = {row["uid"]: row for row in existing_rows}
    existing_label_uids = {
        r["uid"]
        for r in conn.execute(
            "SELECT l.uid FROM labels l JOIN postings p ON p.uid = l.uid WHERE p.company_id = ?",
            (company.id,),
        ).fetchall()
    }

    repost_candidates: list[PriorPosting] = [
        PriorPosting(
            uid=row["uid"],
            company_id=row["company_id"],
            title_norm=row["title_norm"],
            status=row["status"],
            closed_date=row["closed_date"],
            repost_of=row["repost_of"],
            first_seen=row["first_seen"],
            last_seen=row["last_seen"],
        )
        for row in existing_rows
        if row["repost_of"] is None and not is_unsolicited_title(row["title"])
    ]

    seen_uids: set[str] = set()
    opened_count = 0
    closed_count = 0
    reopened_count = 0
    repost_count = 0
    snap_day = date.fromisoformat(snapshot_date)

    for p in postings:
        uid = make_uid(company.id, p.source_job_id)
        seen_uids.add(uid)
        unsolicited = is_unsolicited(p.title, p.text)
        norm_title = title_norm(p.title)

        if uid in existing:
            row = existing[uid]
            new_text = p.text if p.text is not None else row["text"]
            new_text_pending = (
                0 if new_text is not None else (1 if p.text_pending else int(row["text_pending"]))
            )
            if p.text is not None or p.work_mode_source == "feed":
                new_work_mode = p.work_mode
                new_work_mode_source = p.work_mode_source
            else:
                new_work_mode = row["work_mode"]
                new_work_mode_source = row["work_mode_source"]
            new_pub_date = p.published_date or row["published_date"]

            needs_relabel = (
                uid not in existing_label_uids
                or row["labels_version"] != LABELS_VERSION
                or (row["text"] is None and new_text is not None)
                or (int(row["text_pending"]) == 1 and new_text_pending == 0)
                or row["title"] != p.title
            )
            c_norm, reg, c_json, extra_json, deadline, emp_type = _compute_v3_fields(p, new_text)
            deadline = deadline or row["apply_deadline"]
            if emp_type == "unknown":
                emp_type = row["employment_type"]
            if extra_json is None:
                extra_json = row["source_extra"]
            emp_name = p.employer_name or row["employer_name"]
            also_uid = (
                _find_also_tracked_uid(conn, emp_name, norm_title, p.url)
                if company.source_kind == "portal"
                else None
            )

            if row["status"] == "open":
                conn.execute(
                    """
                    UPDATE postings
                    SET title = ?, title_norm = ?, url = ?, city = ?,
                        city_norm = ?, region = ?, cities = ?,
                        source_extra = ?, apply_deadline = ?, employment_type = ?,
                        employer_name = ?, also_tracked_uid = ?,
                        last_seen = ?, missing_streak = 0,
                        text = ?, text_pending = ?,
                        work_mode = ?, work_mode_source = ?, published_date = ?
                    WHERE uid = ?
                    """,
                    (
                        p.title,
                        norm_title,
                        p.url,
                        p.city,
                        c_norm,
                        reg,
                        c_json,
                        extra_json,
                        deadline,
                        emp_type,
                        emp_name,
                        also_uid,
                        snapshot_date,
                        new_text,
                        new_text_pending,
                        new_work_mode,
                        new_work_mode_source,
                        new_pub_date,
                        uid,
                    ),
                )
            else:
                if unsolicited:
                    conn.execute(
                        """
                        UPDATE postings
                        SET status = 'open', closed_date = NULL, missing_streak = 0,
                            last_seen = ?, title = ?, title_norm = ?, url = ?, city = ?,
                            city_norm = ?, region = ?, cities = ?,
                            source_extra = ?, apply_deadline = ?, employment_type = ?,
                            text = ?, text_pending = ?, work_mode = ?, work_mode_source = ?
                        WHERE uid = ?
                        """,
                        (
                            snapshot_date,
                            p.title,
                            norm_title,
                            p.url,
                            p.city,
                            c_norm,
                            reg,
                            c_json,
                            extra_json,
                            deadline,
                            emp_type,
                            new_text,
                            new_text_pending,
                            new_work_mode,
                            new_work_mode_source,
                            uid,
                        ),
                    )
                else:
                    days_closed = (
                        (snap_day - date.fromisoformat(row["closed_date"])).days
                        if row["closed_date"]
                        else 0
                    )
                    if days_closed <= REPOST_WINDOW_DAYS:
                        conn.execute(
                            """
                            UPDATE postings
                            SET status = 'open', closed_date = NULL, missing_streak = 0,
                                last_seen = ?, title = ?, title_norm = ?, url = ?, city = ?,
                                city_norm = ?, region = ?, cities = ?,
                                source_extra = ?, apply_deadline = ?, employment_type = ?,
                                text = ?, text_pending = ?, work_mode = ?, work_mode_source = ?
                            WHERE uid = ?
                            """,
                            (
                                snapshot_date,
                                p.title,
                                norm_title,
                                p.url,
                                p.city,
                                c_norm,
                                reg,
                                c_json,
                                extra_json,
                                deadline,
                                emp_type,
                                new_text,
                                new_text_pending,
                                new_work_mode,
                                new_work_mode_source,
                                uid,
                            ),
                        )
                        conn.execute(
                            """
                            INSERT INTO events (uid, company_id, snapshot_id, event_type, event_date)
                            VALUES (?, ?, ?, 'reopened', ?)
                            """,
                            (uid, company.id, snapshot_id, snapshot_date),
                        )
                        reopened_count += 1
                    else:
                        conn.execute(
                            """
                            UPDATE postings
                            SET status = 'open', closed_date = NULL, missing_streak = 0,
                                first_seen = ?, last_seen = ?, is_initial = 0, repost_of = NULL,
                                title = ?, title_norm = ?, url = ?, city = ?,
                                city_norm = ?, region = ?, cities = ?,
                                source_extra = ?, apply_deadline = ?, employment_type = ?,
                                text = ?, text_pending = ?, work_mode = ?, work_mode_source = ?,
                                published_date = ?
                            WHERE uid = ?
                            """,
                            (
                                snapshot_date,
                                snapshot_date,
                                p.title,
                                norm_title,
                                p.url,
                                p.city,
                                c_norm,
                                reg,
                                c_json,
                                extra_json,
                                deadline,
                                emp_type,
                                new_text,
                                new_text_pending,
                                new_work_mode,
                                new_work_mode_source,
                                p.published_date,
                                uid,
                            ),
                        )
                        conn.execute(
                            """
                            INSERT INTO events (uid, company_id, snapshot_id, event_type, event_date)
                            VALUES (?, ?, ?, 'opened', ?)
                            """,
                            (uid, company.id, snapshot_id, snapshot_date),
                        )
                        opened_count += 1
            _record_posting_text_version(conn, uid, new_text, snapshot_date)
            if needs_relabel:
                _upsert_labels(
                    conn,
                    uid,
                    title=p.title,
                    text=new_text,
                    feed_work_mode=new_work_mode,
                    feed_work_mode_source=new_work_mode_source,
                    seniority_hint=p.seniority_hint,
                    updated_at=updated_at,
                )
        else:
            text_pending_val = 1 if (p.text is None and p.text_pending) else 0
            c_norm, reg, c_json, extra_json, deadline, emp_type = _compute_v3_fields(p, p.text)
            also_uid = (
                _find_also_tracked_uid(conn, p.employer_name, norm_title, p.url)
                if company.source_kind == "portal"
                else None
            )
            if unsolicited:
                conn.execute(
                    """
                    INSERT INTO postings (
                        uid, company_id, source_job_id, title, title_norm, url, city,
                        city_norm, region, cities, source_extra, apply_deadline, employment_type,
                        work_mode, work_mode_source, published_date,
                        first_seen, last_seen, missing_streak, status, is_initial,
                        repost_of, text, text_pending
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 'open', ?, NULL, ?, ?)
                    """,
                    (
                        uid,
                        company.id,
                        p.source_job_id,
                        p.title,
                        norm_title,
                        p.url,
                        p.city,
                        c_norm,
                        reg,
                        c_json,
                        extra_json,
                        deadline,
                        emp_type,
                        p.work_mode,
                        p.work_mode_source,
                        p.published_date,
                        snapshot_date,
                        snapshot_date,
                        1 if is_first_complete else 0,
                        p.text,
                        text_pending_val,
                    ),
                )
            elif is_first_complete:
                conn.execute(
                    """
                    INSERT INTO postings (
                        uid, company_id, source_job_id, title, title_norm, url, city,
                        city_norm, region, cities, source_extra, apply_deadline, employment_type,
                        work_mode, work_mode_source, published_date,
                        first_seen, last_seen, missing_streak, status, is_initial,
                        repost_of, text, text_pending
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 'open', 1, NULL, ?, ?)
                    """,
                    (
                        uid,
                        company.id,
                        p.source_job_id,
                        p.title,
                        norm_title,
                        p.url,
                        p.city,
                        c_norm,
                        reg,
                        c_json,
                        extra_json,
                        deadline,
                        emp_type,
                        p.work_mode,
                        p.work_mode_source,
                        p.published_date,
                        snapshot_date,
                        snapshot_date,
                        p.text,
                        text_pending_val,
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO events (uid, company_id, snapshot_id, event_type, event_date)
                    VALUES (?, ?, ?, 'initial', ?)
                    """,
                    (uid, company.id, snapshot_id, snapshot_date),
                )
                repost_candidates.append(
                    PriorPosting(
                        uid=uid,
                        company_id=company.id,
                        title_norm=norm_title,
                        status="open",
                        first_seen=snapshot_date,
                        last_seen=snapshot_date,
                    )
                )
            else:
                orig_uid = find_repost_of(
                    repost_candidates,
                    company_id=company.id,
                    raw_title=p.title,
                    snapshot_date=snapshot_date,
                )
                if orig_uid is not None:
                    conn.execute(
                        """
                        INSERT INTO postings (
                            uid, company_id, source_job_id, title, title_norm, url, city,
                            city_norm, region, cities, source_extra, apply_deadline, employment_type,
                            work_mode, work_mode_source, published_date,
                            first_seen, last_seen, missing_streak, status, is_initial,
                            repost_of, text, text_pending
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 'open', 0, ?, ?, ?)
                        """,
                        (
                            uid,
                            company.id,
                            p.source_job_id,
                            p.title,
                            norm_title,
                            p.url,
                            p.city,
                            c_norm,
                            reg,
                            c_json,
                            extra_json,
                            deadline,
                            emp_type,
                            p.work_mode,
                            p.work_mode_source,
                            p.published_date,
                            snapshot_date,
                            snapshot_date,
                            orig_uid,
                            p.text,
                            text_pending_val,
                        ),
                    )
                    conn.execute(
                        """
                        INSERT INTO events (
                            uid, company_id, snapshot_id, event_type, event_date, related_uid
                        )
                        VALUES (?, ?, ?, 'repost', ?, ?)
                        """,
                        (uid, company.id, snapshot_id, snapshot_date, orig_uid),
                    )
                    repost_count += 1
                else:
                    conn.execute(
                        """
                        INSERT INTO postings (
                            uid, company_id, source_job_id, title, title_norm, url, city,
                            city_norm, region, cities, source_extra, apply_deadline, employment_type,
                            work_mode, work_mode_source, published_date,
                            first_seen, last_seen, missing_streak, status, is_initial,
                            repost_of, text, text_pending
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 'open', 0, NULL, ?, ?)
                        """,
                        (
                            uid,
                            company.id,
                            p.source_job_id,
                            p.title,
                            norm_title,
                            p.url,
                            p.city,
                            c_norm,
                            reg,
                            c_json,
                            extra_json,
                            deadline,
                            emp_type,
                            p.work_mode,
                            p.work_mode_source,
                            p.published_date,
                            snapshot_date,
                            snapshot_date,
                            p.text,
                            text_pending_val,
                        ),
                    )
                    conn.execute(
                        """
                        INSERT INTO events (uid, company_id, snapshot_id, event_type, event_date)
                        VALUES (?, ?, ?, 'opened', ?)
                        """,
                        (uid, company.id, snapshot_id, snapshot_date),
                    )
                    opened_count += 1
                    repost_candidates.append(
                        PriorPosting(
                            uid=uid,
                            company_id=company.id,
                            title_norm=norm_title,
                            status="open",
                            first_seen=snapshot_date,
                            last_seen=snapshot_date,
                        )
                    )
            _record_posting_text_version(conn, uid, p.text, snapshot_date)
            if company.source_kind == "portal":
                conn.execute(
                    "UPDATE postings SET employer_name = ?, also_tracked_uid = ? WHERE uid = ?",
                    (p.employer_name, also_uid, uid),
                )
            _upsert_labels(
                conn,
                uid,
                title=p.title,
                text=p.text,
                feed_work_mode=p.work_mode,
                feed_work_mode_source=p.work_mode_source,
                seniority_hint=p.seniority_hint,
                updated_at=updated_at,
            )

    for uid, row in existing.items():
        if row["status"] != "open" or uid in seen_uids:
            continue
        if is_unsolicited_title(row["title"]):
            continue
        new_streak = int(row["missing_streak"]) + 1
        if new_streak >= 2:
            close_dt = prev_complete_date or snapshot_date
            conn.execute(
                """
                UPDATE postings
                SET status = 'closed', closed_date = ?, missing_streak = ?
                WHERE uid = ?
                """,
                (close_dt, new_streak, uid),
            )
            conn.execute(
                """
                INSERT INTO events (uid, company_id, snapshot_id, event_type, event_date)
                VALUES (?, ?, ?, 'closed', ?)
                """,
                (uid, company.id, snapshot_id, close_dt),
            )
            closed_count += 1
        else:
            conn.execute(
                "UPDATE postings SET missing_streak = ? WHERE uid = ?",
                (new_streak, uid),
            )

    open_count = _count_open_regular(conn, company.id)
    return {
        "open_count": open_count,
        "opened_count": opened_count,
        "closed_count": closed_count,
        "reopened_count": reopened_count,
        "repost_count": repost_count,
    }


def apply_company_read(
    conn: sqlite3.Connection,
    company: CompanyConfig,
    read_result: ReadResult,
    *,
    snapshot_date: str,
    run_id: str,
    timestamp: str | None = None,
) -> SnapshotSummary:
    """Persist one company's ReadResult atomically and emit contract events."""
    ts = timestamp or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    deduped = _dedupe_postings(read_result.postings)

    with conn:
        upsert_company(conn, company)
        if read_result.requests > 0:
            conn.execute(
                "UPDATE companies SET last_request_at = ? WHERE id = ?",
                (ts, company.id),
            )
        if snapshot_date < "2027-01-01":
            conn.execute(
                "INSERT OR IGNORE INTO meta (key, value) VALUES ('is_dryrun', '1')"
            )

        prev_snap = conn.execute(
            "SELECT * FROM snapshots WHERE company_id = ? ORDER BY id DESC LIMIT 1",
            (company.id,),
        ).fetchone()
        open_before = _count_open_regular(conn, company.id)

        if read_result.status in ("blocked", "error", "incomplete"):
            if prev_snap is not None and prev_snap["pending_postings_json"] is not None:
                conn.execute(
                    "UPDATE snapshots SET pending_postings_json = NULL WHERE id = ?",
                    (prev_snap["id"],),
                )
            reason = _classify_failure_reason(read_result)
            cur = conn.execute(
                """
                INSERT INTO snapshots (
                    run_id, company_id, snapshot_date, started_at, finished_at, reader,
                    status, failure_reason, http_status, requests_count, bytes_downloaded,
                    elapsed_seconds, postings_found, open_count, opened_count, closed_count,
                    reopened_count, repost_count, message, pending_postings_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, 0, ?, NULL)
                """,
                (
                    run_id,
                    company.id,
                    snapshot_date,
                    ts,
                    ts,
                    company.reader,
                    read_result.status,
                    reason,
                    read_result.http_status,
                    read_result.requests,
                    read_result.bytes,
                    read_result.seconds,
                    len(deduped),
                    open_before,
                    read_result.error,
                ),
            )
            snap_id = int(cur.lastrowid)
            health, streak = _recompute_company_health(conn, company.id)
            return SnapshotSummary(
                company_id=company.id,
                reader=company.reader,
                snapshot_id=snap_id,
                snapshot_date=snapshot_date,
                status=read_result.status,
                failure_reason=reason,
                http_status=read_result.http_status,
                postings_found=len(deduped),
                open_count=open_before,
                opened_count=0,
                closed_count=0,
                reopened_count=0,
                repost_count=0,
                requests_count=read_result.requests,
                bytes_downloaded=read_result.bytes,
                elapsed_seconds=read_result.seconds,
                health_status=health,
                consecutive_failures=streak,
            )

        open_regular_rows = conn.execute(
            "SELECT uid, title FROM postings WHERE company_id = ? AND status = 'open'",
            (company.id,),
        ).fetchall()
        open_regular_uids = {
            r["uid"] for r in open_regular_rows if not is_unsolicited_title(r["title"])
        }
        incoming_regular_uids = {
            make_uid(company.id, p.source_job_id)
            for p in deduped
            if not is_unsolicited_title(p.title)
        }
        o_count = len(open_regular_uids)
        f_count = len(incoming_regular_uids)
        missing_count = len(open_regular_uids - incoming_regular_uids)

        is_sudden_zero = o_count > 0 and f_count == 0
        is_big_drop = (
            o_count > 0 and f_count > 0 and (missing_count * 2 > o_count and missing_count >= 4)
        )

        confirmed_prior_id: int | None = None
        has_pending_prior = (
            prev_snap is not None
            and prev_snap["status"] == "incomplete"
            and prev_snap["failure_reason"] in ("sudden_zero", "big_drop")
            and prev_snap["pending_postings_json"] is not None
        )

        if has_pending_prior:
            prior_reason = prev_snap["failure_reason"]
            confirmed = (
                is_sudden_zero if prior_reason == "sudden_zero" else (is_big_drop or is_sudden_zero)
            )
            if confirmed:
                confirmed_prior_id = int(prev_snap["id"])
                prior_postings = _deserialize_postings(prev_snap["pending_postings_json"])
                conn.execute(
                    """
                    UPDATE snapshots
                    SET status = 'complete', failure_reason = NULL, pending_postings_json = NULL
                    WHERE id = ?
                    """,
                    (confirmed_prior_id,),
                )
                prior_counts = _apply_complete_snapshot_postings(
                    conn,
                    company,
                    prior_postings,
                    snapshot_id=confirmed_prior_id,
                    snapshot_date=prev_snap["snapshot_date"],
                    updated_at=ts,
                )
                conn.execute(
                    """
                    UPDATE snapshots
                    SET open_count = ?, opened_count = ?, closed_count = ?,
                        reopened_count = ?, repost_count = ?
                    WHERE id = ?
                    """,
                    (
                        prior_counts["open_count"],
                        prior_counts["opened_count"],
                        prior_counts["closed_count"],
                        prior_counts["reopened_count"],
                        prior_counts["repost_count"],
                        confirmed_prior_id,
                    ),
                )
                updated_rows = conn.execute(
                    "SELECT uid, title FROM postings WHERE company_id = ? AND status = 'open'",
                    (company.id,),
                ).fetchall()
                open_regular_uids = {
                    r["uid"] for r in updated_rows if not is_unsolicited_title(r["title"])
                }
                o_count = len(open_regular_uids)
                missing_count = len(open_regular_uids - incoming_regular_uids)
                is_sudden_zero = o_count > 0 and f_count == 0
                is_big_drop = (
                    o_count > 0
                    and f_count > 0
                    and (missing_count * 2 > o_count and missing_count >= 4)
                )
            else:
                conn.execute(
                    "UPDATE snapshots SET pending_postings_json = NULL WHERE id = ?",
                    (prev_snap["id"],),
                )

        if confirmed_prior_id is None and (is_sudden_zero or is_big_drop):
            reason = "sudden_zero" if is_sudden_zero else "big_drop"
            cur = conn.execute(
                """
                INSERT INTO snapshots (
                    run_id, company_id, snapshot_date, started_at, finished_at, reader,
                    status, failure_reason, http_status, requests_count, bytes_downloaded,
                    elapsed_seconds, postings_found, open_count, opened_count, closed_count,
                    reopened_count, repost_count, message, pending_postings_json
                )
                VALUES (?, ?, ?, ?, ?, ?, 'incomplete', ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, 0, ?, ?)
                """,
                (
                    run_id,
                    company.id,
                    snapshot_date,
                    ts,
                    ts,
                    company.reader,
                    reason,
                    read_result.http_status,
                    read_result.requests,
                    read_result.bytes,
                    read_result.seconds,
                    len(deduped),
                    o_count,
                    f"Unconfirmed {reason}: found={f_count}, open={o_count}",
                    _serialize_postings(deduped),
                ),
            )
            snap_id = int(cur.lastrowid)
            health, streak = _recompute_company_health(conn, company.id)
            return SnapshotSummary(
                company_id=company.id,
                reader=company.reader,
                snapshot_id=snap_id,
                snapshot_date=snapshot_date,
                status="incomplete",
                failure_reason=reason,
                http_status=read_result.http_status,
                postings_found=len(deduped),
                open_count=o_count,
                opened_count=0,
                closed_count=0,
                reopened_count=0,
                repost_count=0,
                requests_count=read_result.requests,
                bytes_downloaded=read_result.bytes,
                elapsed_seconds=read_result.seconds,
                health_status=health,
                consecutive_failures=streak,
                confirmed_prior_snapshot_id=confirmed_prior_id,
            )

        cur = conn.execute(
            """
            INSERT INTO snapshots (
                run_id, company_id, snapshot_date, started_at, finished_at, reader,
                status, failure_reason, http_status, requests_count, bytes_downloaded,
                elapsed_seconds, postings_found, open_count, opened_count, closed_count,
                reopened_count, repost_count, message, pending_postings_json
            )
            VALUES (?, ?, ?, ?, ?, ?, 'complete', NULL, ?, ?, ?, ?, ?, 0, 0, 0, 0, 0, NULL, NULL)
            """,
            (
                run_id,
                company.id,
                snapshot_date,
                ts,
                ts,
                company.reader,
                read_result.http_status,
                read_result.requests,
                read_result.bytes,
                read_result.seconds,
                len(deduped),
            ),
        )
        snap_id = int(cur.lastrowid)
        counts = _apply_complete_snapshot_postings(
            conn,
            company,
            deduped,
            snapshot_id=snap_id,
            snapshot_date=snapshot_date,
            updated_at=ts,
        )
        conn.execute(
            """
            UPDATE snapshots
            SET open_count = ?, opened_count = ?, closed_count = ?,
                reopened_count = ?, repost_count = ?
            WHERE id = ?
            """,
            (
                counts["open_count"],
                counts["opened_count"],
                counts["closed_count"],
                counts["reopened_count"],
                counts["repost_count"],
                snap_id,
            ),
        )
        health, streak = _recompute_company_health(conn, company.id)
        return SnapshotSummary(
            company_id=company.id,
            reader=company.reader,
            snapshot_id=snap_id,
            snapshot_date=snapshot_date,
            status="complete",
            failure_reason=None,
            http_status=read_result.http_status,
            postings_found=len(deduped),
            open_count=counts["open_count"],
            opened_count=counts["opened_count"],
            closed_count=counts["closed_count"],
            reopened_count=counts["reopened_count"],
            repost_count=counts["repost_count"],
            requests_count=read_result.requests,
            bytes_downloaded=read_result.bytes,
            elapsed_seconds=read_result.seconds,
            health_status=health,
            consecutive_failures=streak,
            confirmed_prior_snapshot_id=confirmed_prior_id,
        )
