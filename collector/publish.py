"""Static HTML site builder for Company Watch Denmark (Round 4)."""

from __future__ import annotations

import argparse
import html
import shutil
import sqlite3
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Mapping

from collector.publish_v5 import (
    compute_city_rows,
    load_stack_summary,
    render_cities_table,
    render_company_stack_line,
    render_sources_body,
    render_stack_body,
    top_nav_html,
)
from collector.shared.config import load_config

REPO_ROOT = Path(__file__).resolve().parent.parent
SITE_ASSETS_DIR = REPO_ROOT / "site" / "assets"
DEFAULT_CONFIG_PATH = REPO_ROOT / "companies.yaml"

ENTRY_LEVELS = frozenset({"student", "intern", "graduate", "junior"})
PRIORITY_FAMILIES = frozenset({"test", "software", "embedded"})
IT_CP_FAMILIES = frozenset({"software", "embedded", "hardware", "cyber-physical", "test", "other IT"})
FAMILY_RANK: dict[str, int] = {
    "test": 0,
    "software": 1,
    "embedded": 2,
    "cyber-physical": 3,
    "hardware": 4,
    "other IT": 5,
    "non-IT": 6,
}
MONTH_ABBRS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def priority_key(
    posting: Mapping[str, Any], *, include_importance: bool = True
) -> tuple[int, int, int, int, str, str]:
    """Return deterministic sort key implementing Data Contract v4 priority order.

    Groups:
      1: entry level + test, software, or embedded
      2: entry level + cyber-physical, hardware, or other IT
      3: mid level + test, software, or embedded
      4: entry and mid level, non-IT
      5: all other IT/CP
      6: senior and lead, non-IT
    Inside a group: important first (when include_importance=True), not danish='required',
    role family (test, software, embedded, cyber-physical, hardware, other IT), newest, uid.
    """
    level = str(posting.get("level") or "mid")
    family = str(posting.get("role_family") or "non-IT")
    danish = str(posting.get("danish") or "not stated")

    is_entry = level in ENTRY_LEVELS
    is_mid = level == "mid"
    is_top_family = family in PRIORITY_FAMILIES
    is_non_it = family == "non-IT"

    if is_entry and is_top_family:
        group = 1
    elif is_entry and not is_non_it:
        group = 2
    elif is_mid and is_top_family:
        group = 3
    elif (is_entry or is_mid) and is_non_it:
        group = 4
    elif not is_non_it:
        group = 5
    else:
        group = 6

    imp_rank = 0 if (not include_importance or posting.get("company_important")) else 1
    danish_rank = 1 if danish == "required" else 0
    fam_rank = FAMILY_RANK.get(family, 6)
    dt = str(posting.get("published_date") or posting.get("first_seen") or "")
    # Invert date characters so descending date sorts first in ascending tuple sort.
    inv_date = "".join(chr(255 - ord(c)) for c in dt.ljust(10, "0")[:10])
    uid = str(posting.get("uid") or "")
    return (group, imp_rank, danish_rank, fam_rank, inv_date, uid)


def _e(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _fmt_date_short(iso_date: str | None) -> str:
    if not iso_date:
        return "—"
    try:
        d = date.fromisoformat(iso_date[:10])
        return f"{d.day} {MONTH_ABBRS[d.month - 1]} {d.year}"
    except ValueError:
        return iso_date


def _fmt_day_month(iso_date: str | None) -> str:
    if not iso_date:
        return ""
    try:
        d = date.fromisoformat(iso_date[:10])
        return f"{d.day} {MONTH_ABBRS[d.month - 1]}"
    except ValueError:
        return iso_date


def _lang_switch_html() -> str:
    return (
        '<div class="lang-switch" role="group" aria-label="Danish language filter">'
        '<button type="button" class="lang-btn active" data-mode="all" aria-pressed="true">All</button>'
        '<button type="button" class="lang-btn" data-mode="hide_da" aria-pressed="false">Hide Danish required</button>'
        "</div>"
        '<select class="degree-filter" aria-label="Degree filter">'
        '<option value="all">All degrees</option>'
        '<option value="cs">CS / CS + Eng</option>'
        '<option value="eng">Engineering / CS + Eng</option>'
        '<option value="computer science + engineering">CS + Eng only</option>'
        '<option value="other">Other degree</option>'
        '<option value="not mentioned">Not mentioned</option>'
        "</select>"
    )


def _degree_badge_html(degree: str | None) -> str:
    if degree == "computer science":
        return '<span class="badge">CS</span>'
    if degree == "engineering":
        return '<span class="badge">Eng</span>'
    if degree == "computer science + engineering":
        return '<span class="badge">CS + Eng</span>'
    if degree == "other":
        return '<span class="badge">Other deg</span>'
    return ""


def _label_badges_html(row: Mapping[str, Any]) -> str:
    badges: list[str] = []
    if row.get("stale_note"):
        badges.append(f'<span class="badge badge-warn">{_e(row["stale_note"])}</span>')
    if row.get("also_tracked_uid"):
        badges.append('<span class="badge">Also tracked</span>')
    if row.get("security_clearance") == "yes":
        badges.append('<span class="badge badge-warn">Clearance</span>')
    if row.get("danish") == "required":
        badges.append('<span class="badge badge-red">Danish required</span>')
    elif row.get("danish") == "plus":
        badges.append('<span class="badge">Danish plus</span>')
    elif row.get("danish") == "not required":
        badges.append('<span class="badge">No Danish req</span>')
    deg_badge = _degree_badge_html(row.get("degree"))
    if deg_badge:
        badges.append(deg_badge)
    return "".join(badges) if badges else "—"


def _posting_row_html(
    rank: int,
    row: Mapping[str, Any],
    *,
    show_company: bool,
    company_link_prefix: str = "companies/",
    date_field: str = "published",
) -> str:
    city_display = row.get("city_norm") or row.get("city") or ""
    city_html = f'<span class="city">{_e(city_display)}</span>' if city_display else ""
    deadline_str = _fmt_day_month(row.get("apply_deadline"))
    deadline_html = (
        f'<span class="deadline-tag">apply by {_e(deadline_str)}</span>' if deadline_str else ""
    )
    pub_dt = row.get("published_date")
    seen_dt = row.get("first_seen")
    if date_field == "published" and pub_dt:
        date_html = _e(_fmt_date_short(pub_dt))
    elif seen_dt:
        date_html = f'<span class="seen-tag">seen</span> {_e(_fmt_date_short(seen_dt))}'
    else:
        date_html = "—"

    if show_company:
        if row.get("employer_name"):
            comp_cell = f'<td class="col-company">{_e(row["employer_name"])}</td>'
        else:
            cls = ' class="imp"' if row.get("company_important") else ""
            comp_cell = (
                f'<td class="col-company"><a{cls} href="{_e(company_link_prefix + row["company_id"] + ".html")}">'
                f'{_e(row["company_name"])}</a></td>'
            )
    else:
        comp_cell = '<td class="col-company"></td>'

    badges_html = _label_badges_html(row)
    labels_inner = "" if badges_html == "—" else badges_html
    return (
        f'<tr class="posting-row" data-danish="{_e(row.get("danish") or "not stated")}" '
        f'data-degree="{_e(row.get("degree") or "not mentioned")}">'
        f'<td class="num col-rank">{rank}</td>'
        f'<td class="col-role"><a href="{_e(row["url"])}" target="_blank" rel="noopener">{_e(row["title"])}</a>{deadline_html}{city_html}</td>'
        f"{comp_cell}"
        f'<td class="col-city-mobile">{_e(city_display)}</td>'
        f'<td class="col-family">{_e(row["role_family"])}</td>'
        f'<td class="col-level"><strong>{_e(row["level"])}</strong></td>'
        f'<td class="col-mode">{_e(row["work_mode"])}</td>'
        f'<td class="num col-date">{date_html}</td>'
        f'<td class="col-labels">{labels_inner or "—"}</td>'
        f"</tr>"
    )


def _wrap_html(
    *,
    title: str,
    body_html: str,
    css_href: str,
    js_href: str | None = None,
) -> str:
    js_tag = f'<script src="{_e(js_href)}" defer></script>' if js_href else ""
    return (
        "<!doctype html>\n"
        '<html lang="en">\n<head>\n'
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{_e(title)}</title>\n"
        f'<link rel="stylesheet" href="{_e(css_href)}">\n'
        f"{js_tag}\n"
        "</head>\n<body>\n"
        f'<main class="wrap">\n{body_html}\n</main>\n'
        "</body>\n</html>\n"
    )


def _render_posting_table(
    rows: list[dict[str, Any]],
    *,
    show_company: bool,
    empty_msg: str,
    date_header: str = "PUBLISHED",
    date_field: str = "published",
    company_link_prefix: str = "companies/",
) -> str:
    if not rows:
        return f'<div class="card"><p class="empty-msg">{_e(empty_msg)}</p></div>'
    comp_th = '<th class="col-company">COMPANY</th>' if show_company else '<th class="col-company" style="display:none"></th>'
    trs = "".join(
        _posting_row_html(
            idx,
            r,
            show_company=show_company,
            company_link_prefix=company_link_prefix,
            date_field=date_field,
        )
        for idx, r in enumerate(rows, 1)
    )
    return (
        '<div class="card"><div class="table-wrap"><table class="posting-table"><thead><tr>'
        f'<th class="num">#</th><th>ROLE</th>{comp_th}<th class="col-city-mobile">CITY</th>'
        f'<th>FAMILY</th><th>LEVEL</th><th>WORK MODE</th><th class="num">{_e(date_header)}</th><th>LABELS</th>'
        f"</tr></thead><tbody>{trs}</tbody></table></div></div>"
    )


def publish_site(
    db_path: str | Path,
    out_dir: str | Path,
    *,
    config_path: str | Path = DEFAULT_CONFIG_PATH,
) -> dict[str, Any]:
    """Generate the static HTML site from the SQLite database into out_dir."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "companies").mkdir(parents=True, exist_ok=True)
    (out / "assets").mkdir(parents=True, exist_ok=True)

    for asset_name in ("style.css", "lang.js"):
        src = SITE_ASSETS_DIR / asset_name
        if src.is_file():
            shutil.copyfile(src, out / "assets" / asset_name)

    cfg = load_config(config_path)
    careers_map = {c.id: (c.careers_url or c.evidence_url or "") for c in cfg.companies}

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        latest_snap_row = conn.execute(
            "SELECT MAX(snapshot_date) AS max_dt FROM snapshots"
        ).fetchone()
        updated_iso = (
            latest_snap_row["max_dt"]
            if latest_snap_row and latest_snap_row["max_dt"]
            else date.today().isoformat()
        )
        dryrun_row = conn.execute(
            "SELECT value FROM meta WHERE key = 'is_dryrun'"
        ).fetchone()
        is_dryrun = (
            dryrun_row["value"] == "1"
            if dryrun_row is not None
            else (updated_iso < "2027-01-01")
        )
        dryrun_banner_html = (
            '<div class="dryrun-banner">Test data &mdash; collection starts 1 January 2027</div>'
            if is_dryrun
            else ""
        )
        updated_day = date.fromisoformat(updated_iso)
        next_iso = (updated_day + timedelta(days=3)).isoformat()
        week_cutoff = (updated_day - timedelta(days=7)).isoformat()
        four_wk_cutoff = (updated_day - timedelta(days=28)).isoformat()

        companies = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM companies WHERE source_kind = 'company' ORDER BY important DESC, name ASC"
            ).fetchall()
        ]
        comp_by_id = {c["id"]: c for c in companies}

        open_rows_raw = conn.execute(
            """
            SELECT p.*, l.role_family, l.level, l.danish, l.security_clearance, l.degree, l.is_unsolicited,
                   c.name AS company_name, c.important AS company_important
            FROM postings p
            JOIN labels l ON l.uid = p.uid
            JOIN companies c ON c.id = p.company_id
            WHERE p.status = 'open' AND l.is_unsolicited = 0 AND c.source_kind = 'company'
            """
        ).fetchall()
        open_rows = [dict(r) for r in open_rows_raw]
        open_rows_sorted = sorted(open_rows, key=priority_key)

        portal_rows_raw = conn.execute(
            """
            SELECT p.*, l.role_family, l.level, l.danish, l.security_clearance, l.degree, l.is_unsolicited,
                   c.name AS company_name, c.important AS company_important
            FROM postings p
            JOIN labels l ON l.uid = p.uid
            JOIN companies c ON c.id = p.company_id
            WHERE p.status = 'open' AND l.is_unsolicited = 0 AND c.source_kind = 'portal'
            """
        ).fetchall()
        portal_rows_sorted = sorted(
            [dict(r) for r in portal_rows_raw],
            key=lambda r: priority_key(r, include_importance=False),
        )

        entry_rows = [r for r in open_rows_sorted if r["level"] in ENTRY_LEVELS]
        new_week_rows = [
            r
            for r in open_rows_sorted
            if r["is_initial"] == 0 and r["first_seen"] >= week_cutoff
        ]

        recently_closed_raw = conn.execute(
            """
            SELECT p.uid, p.company_id, p.title, p.url, p.city, p.first_seen, p.closed_date,
                   l.role_family, l.level, l.danish,
                   c.name AS company_name, c.important AS company_important
            FROM postings p
            JOIN labels l ON l.uid = p.uid
            JOIN companies c ON c.id = p.company_id
            WHERE p.status = 'closed' AND l.is_unsolicited = 0 AND c.source_kind = 'company'
              AND l.role_family != 'non-IT'
              AND p.closed_date IS NOT NULL AND p.closed_date >= ?
            ORDER BY p.closed_date DESC, p.uid ASC
            """,
            (week_cutoff,),
        ).fetchall()
        recently_closed = [dict(r) for r in recently_closed_raw]

        # Per-company snapshot & event stats
        last_snap_by_co: dict[str, dict[str, Any]] = {}
        for r in conn.execute(
            """
            SELECT s.*
            FROM snapshots s
            JOIN (
                SELECT company_id, MAX(id) AS max_id FROM snapshots GROUP BY company_id
            ) m ON m.max_id = s.id
            """
        ).fetchall():
            last_snap_by_co[r["company_id"]] = dict(r)

        last_good_by_co: dict[str, str] = {
            r["company_id"]: r["last_good"]
            for r in conn.execute(
                "SELECT company_id, MAX(snapshot_date) AS last_good FROM snapshots WHERE status = 'complete' GROUP BY company_id"
            ).fetchall()
        }

        ev_4wk = conn.execute(
            """
            SELECT company_id, event_type, COUNT(*) AS n
            FROM events
            WHERE event_date >= ? AND event_type IN ('opened', 'closed')
            GROUP BY company_id, event_type
            """,
            (four_wk_cutoff,),
        ).fetchall()
        opened_4wk: dict[str, int] = defaultdict(int)
        closed_4wk: dict[str, int] = defaultdict(int)
        for r in ev_4wk:
            if r["event_type"] == "opened":
                opened_4wk[r["company_id"]] = int(r["n"])
            elif r["event_type"] == "closed":
                closed_4wk[r["company_id"]] = int(r["n"])

        last_new_by_co: dict[str, str] = {
            r["company_id"]: r["last_dt"]
            for r in conn.execute(
                """
                SELECT company_id, MAX(event_date) AS last_dt
                FROM events
                WHERE event_type = 'opened'
                GROUP BY company_id
                """
            ).fetchall()
        }

        # Seasonality (IT/CP entry roles opened per month, from 2027-01 onward)
        season_counts: Counter[int] = Counter()
        has_2027_feb_plus = False
        for r in conn.execute(
            """
            SELECT e.event_date
            FROM events e
            JOIN labels l ON l.uid = e.uid
            WHERE e.event_type IN ('opened', 'initial')
              AND l.is_unsolicited = 0
              AND l.role_family != 'non-IT'
              AND l.level IN ('student', 'intern', 'graduate', 'junior')
              AND e.event_date >= '2027-01-01'
            """
        ).fetchall():
            dt_str = r["event_date"]
            if dt_str >= "2027-02-01":
                has_2027_feb_plus = True
            try:
                m = int(dt_str[5:7])
                season_counts[m] += 1
            except (ValueError, IndexError):
                pass

        # Monthly breakdown per company (starting 2027-01)
        co_monthly: dict[str, dict[str, dict[str, int]]] = defaultdict(
            lambda: defaultdict(lambda: {"opened_it": 0, "opened_entry": 0, "closed": 0})
        )
        for r in conn.execute(
            """
            SELECT e.company_id, e.event_type, substr(e.event_date, 1, 7) AS ym,
                   l.role_family, l.level
            FROM events e
            JOIN labels l ON l.uid = e.uid
            WHERE l.is_unsolicited = 0
              AND e.event_date >= '2027-01-01'
              AND e.event_type IN ('opened', 'closed')
            """
        ).fetchall():
            ym = r["ym"]
            bucket = co_monthly[r["company_id"]][ym]
            if r["event_type"] == "opened" and r["role_family"] != "non-IT":
                bucket["opened_it"] += 1
                if r["level"] in ENTRY_LEVELS:
                    bucket["opened_entry"] += 1
            elif r["event_type"] == "closed":
                bucket["closed"] += 1

        stack_summary = load_stack_summary(conn)
    finally:
        conn.close()

    city_rows = compute_city_rows(open_rows_sorted)

    # Source health summary & stale-data notes per posting (Round 7 B4)
    stale_note_by_co: dict[str, str] = {}
    down_count = 0
    for c in companies:
        last_s = last_snap_by_co.get(c["id"])
        is_failed_last = last_s is not None and last_s["status"] != "complete"
        if c["health_status"] == "red" or is_failed_last:
            down_count += 1
        if is_failed_last:
            lg = last_good_by_co.get(c["id"])
            stale_note_by_co[c["id"]] = (
                f"data from {_fmt_date_short(lg)}" if lg else "no complete data"
            )
    for r in open_rows_sorted:
        if r["company_id"] in stale_note_by_co:
            r["stale_note"] = stale_note_by_co[r["company_id"]]
    ok_count = len(companies) - down_count
    pill_cls = "pill-ok" if down_count == 0 else "pill-down"

    # Build index.html
    company_rows_html: list[str] = []
    open_by_co: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in open_rows_sorted:
        open_by_co[r["company_id"]].append(r)

    for c in companies:
        cid = c["id"]
        co_open = open_by_co.get(cid, [])
        open_it = sum(1 for r in co_open if r["role_family"] != "non-IT")
        entry_open = sum(1 for r in co_open if r["level"] in ENTRY_LEVELS)
        last_new = _fmt_date_short(last_new_by_co.get(cid))
        last_s = last_snap_by_co.get(cid)
        if c["health_status"] == "red":
            status_html = '<span class="badge badge-red">red</span>'
        elif last_s is not None and last_s["status"] != "complete":
            lg = last_good_by_co.get(cid)
            status_html = (
                f'<span class="badge badge-warn">data from {_e(_fmt_date_short(lg))}</span>'
                if lg
                else '<span class="badge badge-warn">no complete data</span>'
            )
        else:
            status_html = '<span class="badge">OK</span>'
        name_cls = ' class="imp"' if c["important"] else ""
        company_rows_html.append(
            f"<tr>"
            f'<td><a{name_cls} href="companies/{_e(cid)}.html">{_e(c["name"])}</a></td>'
            f'<td class="num">{open_it}</td>'
            f'<td class="num">{entry_open}</td>'
            f'<td class="num">{opened_4wk.get(cid, 0)}</td>'
            f'<td class="num">{closed_4wk.get(cid, 0)}</td>'
            f'<td class="num">{_e(last_new)}</td>'
            f"<td>{status_html}</td>"
            f"</tr>"
        )

    bars_html = "".join(
        f'<div class="bar-col"><div class="bar-fill">{season_counts.get(m, 0)}</div>'
        f"<span>{MONTH_ABBRS[m - 1]}</span></div>"
        for m in range(1, 13)
    )
    season_note = (
        "Entry roles (IT &amp; CP) opened per month."
        if has_2027_feb_plus
        else "Fills from February 2027; a full year from January 2028."
    )

    closed_rows_html = []
    for r in recently_closed:
        try:
            days_open = (
                date.fromisoformat(r["closed_date"]) - date.fromisoformat(r["first_seen"])
            ).days
        except ValueError:
            days_open = 0
        comp_cls = ' class="imp"' if r["company_important"] else ""
        closed_rows_html.append(
            f'<tr data-danish="{_e(r.get("danish") or "not stated")}">'
            f'<td><a href="{_e(r["url"])}" target="_blank" rel="noopener">{_e(r["title"])}</a></td>'
            f'<td><a{comp_cls} href="companies/{_e(r["company_id"])}.html">{_e(r["company_name"])}</a></td>'
            f'<td>{_e(r["level"])}</td>'
            f'<td class="num">was open {max(days_open, 0)} days</td>'
            f'<td class="num">{_e(_fmt_date_short(r["closed_date"]))}</td>'
            f"</tr>"
        )
    closed_section = (
        f'<div class="card"><div class="table-wrap"><table><thead><tr>'
        f'<th>ROLE</th><th>COMPANY</th><th>LEVEL</th><th class="num">WAS OPEN</th><th class="num">CLOSED</th>'
        f'</tr></thead><tbody>{"".join(closed_rows_html)}</tbody></table></div></div>'
        if closed_rows_html
        else '<div class="card"><p class="empty-msg">No IT &amp; CP roles closed in the last 7 days.</p></div>'
    )

    main_body = f"""
{dryrun_banner_html}
<header>
  <h1>Company Watch Denmark</h1>
  <p class="subtitle">Who is hiring at {len(companies)} Danish tech employers, read from their own career pages.</p>
  <div class="meta-bar">
    <span>Updated {_e(_fmt_date_short(updated_iso))} &middot; next {_e(_fmt_date_short(next_iso))}</span>
    <span class="pill {pill_cls}">{ok_count} sources OK &middot; {down_count} down</span>
    {top_nav_html(active="index")}
    {_lang_switch_html()}
  </div>
</header>

<section>
  <div class="sec-head">
    <h2>Entry roles</h2>
    <span class="sec-note">Student, intern, graduate and junior roles open now &middot; Test, Software and Embedded first</span>
  </div>
  {_render_posting_table(entry_rows, show_company=True, empty_msg="No open entry roles right now.")}
</section>

<section>
  <div class="sec-head">
    <h2>New this week</h2>
    <span class="sec-note">Roles opened in the last 7 days, all levels, in priority order</span>
  </div>
  {_render_posting_table(new_week_rows, show_company=True, empty_msg="No new roles opened in the last 7 days.")}
  <p class="legend">Priority: 1 entry Test/Software/Embedded &middot; 2 entry Cyber-physical/Hardware/Other IT &middot; 3 mid Test/Software/Embedded &middot; 4 entry and mid non-IT &middot; 5 all other IT/CP &middot; 6 senior and lead non-IT. Within a group: important first, no Danish requirement, family order, then newest.</p>
</section>

<section>
  <div class="sec-head">
    <h2>Companies</h2>
    <span class="sec-note">Underlined = important &middot; click a name for its page</span>
  </div>
  <div class="card"><div class="table-wrap"><table>
    <thead><tr>
      <th>COMPANY</th><th class="num">OPEN IT/CP</th><th class="num">ENTRY OPEN</th>
      <th class="num">OPENED 4 WK</th><th class="num">CLOSED 4 WK</th>
      <th class="num">LAST NEW ROLE</th><th>STATUS</th>
    </tr></thead>
    <tbody>{"".join(company_rows_html)}</tbody>
  </table></div></div>
</section>

<section>
  <div class="sec-head">
    <h2>Cities</h2>
    <span class="sec-note">Top 10 cities by open IT/CP roles &middot; <a href="cities.html">all cities</a></span>
  </div>
  {render_cities_table(city_rows, limit=10)}
</section>

<section>
  <div class="sec-head">
    <h2>Seasonality</h2>
    <span class="sec-note">Entry roles (IT &amp; CP) opened per month</span>
  </div>
  <div class="card season-box">
    <div class="bars">{bars_html}</div>
    <p class="legend">{season_note}</p>
  </div>
</section>

<section>
  <div class="sec-head">
    <h2>Recently closed</h2>
    <span class="sec-note">IT/CP roles that disappeared in the last 7 days</span>
  </div>
  {closed_section}
</section>

<footer>
  <a href="about.html">About and methodology</a>
  <span>Own career pages only &middot; checked every 3 days &middot; no estimates</span>
</footer>
"""
    (out / "index.html").write_text(
        _wrap_html(
            title="Company Watch Denmark",
            body_html=main_body,
            css_href="assets/style.css",
            js_href="assets/lang.js",
        ),
        encoding="utf-8",
    )

    # Build company pages
    months_2027 = [f"2027-{m:02d}" for m in range(1, 7)]
    for c in companies:
        cid = c["id"]
        co_open = open_by_co.get(cid, [])
        co_it = [r for r in co_open if r["role_family"] != "non-IT"]
        co_it_entry = [r for r in co_it if r["level"] in ENTRY_LEVELS]
        co_last_new = _fmt_date_short(last_new_by_co.get(cid))
        clearance_yes = sum(1 for r in co_open if r.get("security_clearance") == "yes")
        show_clearance_banner = bool(co_open) and (clearance_yes * 2 > len(co_open))

        careers_href = careers_map.get(cid) or c.get("evidence_url") or ""
        careers_link = (
            f'<a href="{_e(careers_href)}" target="_blank" rel="noopener">{_e(c["name"])} careers page &#8599;</a>'
            if careers_href
            else ""
        )
        name_cls = ' class="imp"' if c["important"] else ""
        banner_html = (
            f'<div class="banner-warn">Most {_e(c["name"])} roles require a Danish security clearance.</div>'
            if show_clearance_banner
            else ""
        )

        all_details = (
            f'<details><summary>Show all ({len(co_open)} open roles, non-IT included)</summary>'
            f'{_render_posting_table(co_open, show_company=False, empty_msg="No open roles.", date_header="FIRST SEEN", date_field="first_seen", company_link_prefix="")}'
            f"</details>"
        )

        # By-month table (2027-01..2027-06, or any observed 2027+ months)
        observed_yms = sorted(ym for ym in co_monthly.get(cid, {}) if ym >= "2027-01")
        display_yms = observed_yms if observed_yms else months_2027
        ym_headers = "".join(f'<th class="num">{_e(ym)}</th>' for ym in display_yms)
        row_it = "".join(
            f'<td class="num">{co_monthly[cid][ym]["opened_it"] if cid in co_monthly and ym in co_monthly[cid] else 0}</td>'
            for ym in display_yms
        )
        row_entry = "".join(
            f'<td class="num">{co_monthly[cid][ym]["opened_entry"] if cid in co_monthly and ym in co_monthly[cid] else 0}</td>'
            for ym in display_yms
        )
        row_closed = "".join(
            f'<td class="num">{co_monthly[cid][ym]["closed"] if cid in co_monthly and ym in co_monthly[cid] else 0}</td>'
            for ym in display_yms
        )

        co_body = f"""
{dryrun_banner_html}
<header>
  <a href="../index.html">&larr; All companies</a>
  <div class="company-top">
    <h1{name_cls}>{_e(c["name"])}</h1>
    {careers_link}
  </div>
  <div class="meta-bar">
    {top_nav_html(prefix="../")}
    {_lang_switch_html()}
  </div>
</header>

<div class="cards-4">
  <div class="stat-card"><div class="stat-val">{len(co_open)}</div><div class="stat-lbl">open in Denmark</div></div>
  <div class="stat-card"><div class="stat-val">{len(co_it)}</div><div class="stat-lbl">IT &amp; CP roles</div></div>
  <div class="stat-card"><div class="stat-val">{len(co_it_entry)}</div><div class="stat-lbl">IT &amp; CP entry roles</div></div>
  <div class="stat-card"><div class="stat-val">{_e(co_last_new)}</div><div class="stat-lbl">last new role</div></div>
</div>

{banner_html}
{render_company_stack_line(cid, stack_summary)}

<section>
  <div class="sec-head">
    <h2>Open IT &amp; CP roles</h2>
  </div>
  {_render_posting_table(co_it, show_company=False, empty_msg="No open IT & CP roles right now.", date_header="FIRST SEEN", date_field="first_seen", company_link_prefix="")}
  {all_details}
</section>

<section>
  <div class="sec-head">
    <h2>By month</h2>
    <span class="sec-note">Plain table, no chart library &middot; starts January 2027</span>
  </div>
  <div class="card"><div class="table-wrap"><table>
    <thead><tr><th></th>{ym_headers}</tr></thead>
    <tbody>
      <tr><td>Opened (IT &amp; CP)</td>{row_it}</tr>
      <tr><td>of which entry</td>{row_entry}</tr>
      <tr><td>Closed</td>{row_closed}</tr>
    </tbody>
  </table></div></div>
</section>

<footer>
  <a href="../index.html">&larr; Back to main page</a>
  <a href="../about.html">About and methodology</a>
</footer>
"""
        (out / "companies" / f"{cid}.html").write_text(
            _wrap_html(
                title=f"{c['name']} — Company Watch Denmark",
                body_html=co_body,
                css_href="../assets/style.css",
                js_href="../assets/lang.js",
            ),
            encoding="utf-8",
        )

    # Build cities.html (Round 7 Part F)
    cities_body = f"""
{dryrun_banner_html}
<header>
  <h1>Cities</h1>
  <p class="subtitle">Open roles in Denmark by city &middot; portal postings excluded.</p>
  <div class="meta-bar">
    <span>Updated {_e(_fmt_date_short(updated_iso))}</span>
    {top_nav_html(active="cities")}
  </div>
</header>

<section>
  <div class="sec-head"><h2>All cities</h2><span class="sec-note">Sorted by open IT/CP roles</span></div>
  {render_cities_table(city_rows, limit=None)}
</section>

<footer>
  <a href="index.html">&larr; Back to main page</a>
  <span>Own career pages only &middot; checked every 3 days</span>
</footer>
"""
    (out / "cities.html").write_text(
        _wrap_html(title="Cities — Company Watch Denmark", body_html=cities_body, css_href="assets/style.css"),
        encoding="utf-8",
    )

    # Build stack.html (Round 7 Part E)
    (out / "stack.html").write_text(
        _wrap_html(
            title="Tech stack — Company Watch Denmark",
            body_html=render_stack_body(
                stack_summary,
                dryrun_banner_html=dryrun_banner_html,
                updated_iso=updated_iso,
            ),
            css_href="assets/style.css",
        ),
        encoding="utf-8",
    )

    # Build sources.html (Round 7 Part G)
    (out / "sources.html").write_text(
        _wrap_html(
            title="Sources — Company Watch Denmark",
            body_html=render_sources_body(
                companies,
                cfg,
                last_snap_by_co,
                last_good_by_co,
                careers_map,
                dryrun_banner_html=dryrun_banner_html,
                updated_iso=updated_iso,
            ),
            css_href="assets/style.css",
        ),
        encoding="utf-8",
    )

    # Build about.html
    about_body = f"""
<header>
  <h1>About Company Watch Denmark</h1>
  <p class="subtitle">Methodology and definitions</p>
  <div class="meta-bar">
    {top_nav_html(active="about")}
  </div>
</header>

<section class="card season-box">
  <h2>What is collected</h2>
  <p>We read the public career pages and ATS feeds of {len(companies)} Danish tech employers every 3 days, keeping roles located in Denmark.</p>

  <h2>What &ldquo;opened&rdquo; and &ldquo;closed&rdquo; mean</h2>
  <p>A role is marked <strong>opened</strong> on the first check where a new job ID appears after initial tracking starts (initial baseline postings never appear in &ldquo;New this week&rdquo;). Dates are accurate to about 3 days.</p>
  <p>A role counts as <strong>closed</strong> after <strong>2 consecutive missed complete checks</strong>, with its closed date recorded as the first missed check.</p>

  <h2>What the labels mean</h2>
  <p>Roles are classified by <strong>family</strong> (<code>software</code>, <code>embedded</code>, <code>hardware</code>, <code>cyber-physical</code>, <code>test</code>, <code>other IT</code>, <code>non-IT</code>), <strong>level</strong> (<code>student</code>, <code>intern</code>, <code>graduate</code>, <code>junior</code>, <code>mid</code>, <code>senior</code>, <code>lead</code>), <strong>Danish requirement</strong> (<code>required</code>, <code>plus</code>, <code>not required</code>, <code>not stated</code>, <code>no text</code>), <strong>work mode</strong>, and <strong>security clearance</strong> using deterministic rules.</p>

  <h2>Source health</h2>
  <p>If a company&rsquo;s status shows <strong>red</strong>, its career page or feed failed 3 checks in a row. That means the source could not be read &mdash; not that the company stopped hiring.</p>
</section>

<footer>
  <a href="index.html">&larr; Back to main page</a>
  <span>Own career pages only &middot; checked every 3 days &middot; no estimates</span>
</footer>
"""
    (out / "about.html").write_text(
        _wrap_html(
            title="About — Company Watch Denmark",
            body_html=about_body,
            css_href="assets/style.css",
        ),
        encoding="utf-8",
    )

    # Build robotics.html (Odense Robotics cluster portal, sorted without importance step)
    portal_new_week = [
        r for r in portal_rows_sorted if r["is_initial"] == 0 and r["first_seen"] >= week_cutoff
    ]
    portal_entry = [r for r in portal_rows_sorted if r["level"] in ENTRY_LEVELS]
    portal_it = [r for r in portal_rows_sorted if r["role_family"] != "non-IT"]
    robotics_body = f"""
{dryrun_banner_html}
<header>
  <a href="index.html">&larr; All companies</a>
  <h1>Robotics cluster</h1>
  <p class="subtitle">Postings from robotic-careers.com (Odense Robotics) &middot; never counted in company figures.</p>
  <div class="meta-bar">
    <span>Updated {_e(_fmt_date_short(updated_iso))}</span>
    {top_nav_html(active="robotics")}
    {_lang_switch_html()}
  </div>
</header>

<section>
  <div class="sec-head">
    <h2>New this week</h2>
    <span class="sec-note">Portal roles opened in the last 7 days</span>
  </div>
  {_render_posting_table(portal_new_week, show_company=True, empty_msg="No new portal roles in the last 7 days.")}
</section>

<section>
  <div class="sec-head">
    <h2>Entry roles</h2>
    <span class="sec-note">Student, intern, graduate and junior roles</span>
  </div>
  {_render_posting_table(portal_entry, show_company=True, empty_msg="No open entry roles on the portal right now.")}
</section>

<section>
  <div class="sec-head">
    <h2>IT &amp; CP roles</h2>
    <span class="sec-note">All open IT and cyber-physical roles on the portal</span>
  </div>
  {_render_posting_table(portal_it, show_company=True, empty_msg="No open IT & CP roles on the portal right now.")}
</section>

<footer>
  <a href="index.html">&larr; Back to main page</a>
  <a href="about.html">About and methodology</a>
</footer>
"""
    (out / "robotics.html").write_text(
        _wrap_html(
            title="Robotics cluster — Company Watch Denmark",
            body_html=robotics_body,
            css_href="assets/style.css",
            js_href="assets/lang.js",
        ),
        encoding="utf-8",
    )

    main_bytes = (
        (out / "index.html").stat().st_size
        + (out / "assets" / "style.css").stat().st_size
        + (out / "assets" / "lang.js").stat().st_size
    )
    return {
        "companies_count": len(companies),
        "open_count": len(open_rows_sorted),
        "entry_count": len(entry_rows),
        "main_bundle_bytes": main_bytes,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build static HTML site from SQLite DB.")
    parser.add_argument("--db", required=True, help="Path to SQLite database")
    parser.add_argument("--out", required=True, help="Output directory (e.g. site/dist)")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help="Path to companies.yaml")
    parser.add_argument(
        "--recompute",
        action="store_true",
        help="Recompute stale labels (e.g. degree) and posting_stack on stored texts before publishing.",
    )
    args = parser.parse_args(argv)
    if args.recompute:
        from collector.engine import recompute_stale_labels
        from collector.shared.db import init_db
        from collector.stack import recompute_posting_stack

        conn = init_db(args.db)
        try:
            n_lbl = recompute_stale_labels(conn)
            n_stk = recompute_posting_stack(conn, force=True)
            print(f"Recomputed labels={n_lbl}, posting_stack_postings={n_stk}")
        finally:
            conn.close()
    stats = publish_site(args.db, args.out, config_path=args.config)
    print(
        f"Published {stats['companies_count']} companies ({stats['open_count']} open, "
        f"{stats['entry_count']} entry); main+css+js={stats['main_bundle_bytes']} bytes"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
