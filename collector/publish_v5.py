"""Round 7 (Data Contract v5) HTML page helpers: Stack, Cities, Sources, and shared navigation."""

from __future__ import annotations

import html
import json
import sqlite3
from collections import Counter, defaultdict
from datetime import date
from typing import Any, Mapping

from collector.readers.common import DANISH_CITY_TO_REGION
from collector.shared.config import ConfigLoadResult
from collector.stack import load_stack_dictionary, recompute_posting_stack

# Owner's public Tech Tide dashboard URL.
TECH_TIDE_URL: str | None = "https://cidesui.github.io/nordic-jobs-site/index.html"

ENTRY_LEVELS = frozenset({"student", "intern", "graduate", "junior"})
IT_CP_FAMILY_ORDER: tuple[str, ...] = (
    "software",
    "embedded",
    "hardware",
    "cyber-physical",
    "test",
    "other IT",
)
SYSTEM_LABELS: dict[str, str] = {
    "successfactors_classic": "SAP SuccessFactors",
    "successfactors_csb": "SAP SuccessFactors",
    "workday": "Workday",
    "teamtailor": "Teamtailor",
    "talentsoft": "TalentSoft",
    "hr_manager": "HR-Manager",
    "recruitee": "Recruitee",
    "ashby": "Ashby",
    "smartrecruiters": "SmartRecruiters",
    "jibe": "Jibe",
    "novonordisk_aem": "Novo Nordisk Careers",
    "lever": "Lever",
    "hitalento": "Schema.org",
    "robotic_careers_html": "Odense Robotics portal",
}
MONTH_ABBRS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _e(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _fmt_date(iso_date: str | None) -> str:
    if not iso_date:
        return "—"
    try:
        d = date.fromisoformat(iso_date[:10])
        return f"{d.day} {MONTH_ABBRS[d.month - 1]} {d.year}"
    except ValueError:
        return iso_date


def top_nav_html(*, prefix: str = "", active: str = "") -> str:
    """Render shared navigation links (plus optional Tech Tide top-right link)."""
    items = [
        ("index", "Home", f"{prefix}index.html"),
        ("cities", "Cities", f"{prefix}cities.html"),
        ("stack", "Stack", f"{prefix}stack.html"),
        ("sources", "Sources", f"{prefix}sources.html"),
        ("robotics", "Robotics cluster", f"{prefix}robotics.html"),
        ("about", "About", f"{prefix}about.html"),
    ]
    links = [
        f'<a href="{_e(href)}"{" class=\"nav-active\"" if key == active else ""}>{_e(label)}</a>'
        for key, label, href in items
    ]
    tt_link = (
        f'<a class="nav-techtide" href="{_e(TECH_TIDE_URL)}" target="_blank" rel="noopener">Tech Tide &#8599;</a>'
        if TECH_TIDE_URL
        else ""
    )
    return f'<nav class="top-nav" aria-label="Site navigation">{"".join(links)}{tt_link}</nav>'


def compute_city_rows(open_company_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Aggregate open non-unsolicited company postings (no portal) per city.

    Multi-city postings count once in each city listed in `cities`.
    """
    buckets: dict[str, dict[str, Any]] = {}

    for r in open_company_rows:
        cities_raw = r.get("cities")
        parsed_cities: list[str] = []
        if isinstance(cities_raw, str) and cities_raw.strip():
            try:
                cand = json.loads(cities_raw)
                if isinstance(cand, list):
                    parsed_cities = [str(x).strip() for x in cand if str(x).strip()]
            except json.JSONDecodeError:
                parsed_cities = []
        if not parsed_cities:
            c_norm = (r.get("city_norm") or "").strip()
            parsed_cities = [c_norm] if c_norm else ["City not stated"]

        is_it = r.get("role_family") != "non-IT"
        is_entry_it = is_it and (r.get("level") in ENTRY_LEVELS)
        primary_city = (r.get("city_norm") or "").strip()
        fallback_region = (r.get("region") or "unknown").strip() or "unknown"
        cid = str(r.get("company_id") or "")

        for city in dict.fromkeys(parsed_cities):
            if city == "City not stated":
                city_region = "—"
            elif city in DANISH_CITY_TO_REGION:
                city_region = DANISH_CITY_TO_REGION[city]
            elif city == primary_city:
                city_region = fallback_region
            else:
                city_region = "unknown"
            b = buckets.get(city)
            if b is None:
                b = {
                    "city": city,
                    "region": city_region,
                    "it_open": 0,
                    "entry_it": 0,
                    "all_open": 0,
                    "companies": set(),
                }
                buckets[city] = b
            elif b["region"] in ("unknown", "—") and city_region not in ("unknown", "—") and city != "City not stated":
                b["region"] = city_region
            b["all_open"] += 1
            if is_it:
                b["it_open"] += 1
            if is_entry_it:
                b["entry_it"] += 1
            if cid:
                b["companies"].add(cid)

    rows: list[dict[str, Any]] = []
    for b in buckets.values():
        rows.append(
            {
                "city": b["city"],
                "region": b["region"],
                "it_open": b["it_open"],
                "entry_it": b["entry_it"],
                "all_open": b["all_open"],
                "companies": len(b["companies"]),
            }
        )
    # Sort real cities by IT/CP open desc, all open desc, name asc; keep "City not stated" last.
    rows.sort(
        key=lambda x: (
            1 if x["city"] == "City not stated" else 0,
            -x["it_open"],
            -x["all_open"],
            x["city"].lower(),
        )
    )
    return rows


def render_cities_table(rows: list[dict[str, Any]], *, limit: int | None = None, empty_msg: str = "No open postings yet.") -> str:
    """Render Cities table HTML with multi-city note underneath."""
    display = rows if limit is None else [r for r in rows if r["city"] != "City not stated"][:limit]
    if not display:
        return f'<div class="card"><p class="empty-msg">{_e(empty_msg)}</p></div>'
    trs = "".join(
        "<tr>"
        f"<td>{_e(r['city'])}</td>"
        f"<td>{_e(r['region'])}</td>"
        f'<td class="num">{r["it_open"]}</td>'
        f'<td class="num">{r["entry_it"]}</td>'
        f'<td class="num">{r["all_open"]}</td>'
        f'<td class="num">{r["companies"]}</td>'
        "</tr>"
        for r in display
    )
    return (
        '<div class="card"><div class="table-wrap"><table>'
        "<thead><tr>"
        '<th>CITY</th><th>REGION</th><th class="num">IT/CP OPEN</th>'
        '<th class="num">ENTRY IT/CP</th><th class="num">ALL OPEN</th><th class="num">COMPANIES</th>'
        f"</tr></thead><tbody>{trs}</tbody></table></div></div>"
        '<p class="legend">A posting listing several cities counts once in each city. '
        "Portal postings are not included.</p>"
    )


def load_stack_summary(conn: sqlite3.Connection) -> dict[str, Any]:
    """Read posting_stack aggregations for stack.html and company pages."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS posting_stack (
            uid TEXT NOT NULL REFERENCES postings(uid) ON DELETE CASCADE,
            term TEXT NOT NULL,
            dictionary_version TEXT NOT NULL,
            PRIMARY KEY (uid, term)
        )
        """
    )
    recompute_posting_stack(conn, force=False)

    dict_terms = load_stack_dictionary()
    kind_by_term = {t.term: t.kind for t in dict_terms}

    it_with_text_rows = conn.execute(
        """
        SELECT p.uid, p.company_id, p.first_seen, l.role_family
        FROM postings p
        JOIN labels l ON l.uid = p.uid
        JOIN companies c ON c.id = p.company_id
        WHERE c.source_kind = 'company'
          AND l.is_unsolicited = 0
          AND l.role_family != 'non-IT'
          AND p.text IS NOT NULL AND TRIM(p.text) != ''
        """
    ).fetchall()
    total_it_text = len(it_with_text_rows)
    uid_info = {
        r["uid"]: (r["company_id"], r["role_family"], (r["first_seen"] or "")[:7])
        for r in it_with_text_rows
    }

    family_totals: Counter[str] = Counter(r["role_family"] for r in it_with_text_rows)
    company_totals: Counter[str] = Counter(r["company_id"] for r in it_with_text_rows)
    months_seen: set[str] = {
        (r["first_seen"] or "")[:7] for r in it_with_text_rows if r["first_seen"] and len(r["first_seen"]) >= 7
    }

    tool_counts: Counter[str] = Counter()
    general_counts: Counter[str] = Counter()
    standard_counts: Counter[str] = Counter()
    family_tool_counts: dict[str, Counter[str]] = defaultdict(Counter)
    company_tool_counts: dict[str, Counter[str]] = defaultdict(Counter)
    month_tool_counts: dict[str, Counter[str]] = defaultdict(Counter)

    for r in conn.execute("SELECT uid, term FROM posting_stack").fetchall():
        info = uid_info.get(r["uid"])
        if info is None:
            continue
        cid, fam, ym = info
        term = r["term"]
        kind = kind_by_term.get(term, "tool")
        if kind == "tool":
            tool_counts[term] += 1
            family_tool_counts[fam][term] += 1
            company_tool_counts[cid][term] += 1
            if ym:
                month_tool_counts[ym][term] += 1
        elif kind == "general":
            general_counts[term] += 1
        elif kind == "standard":
            standard_counts[term] += 1

    return {
        "total_it_text": total_it_text,
        "tool_counts": tool_counts,
        "general_counts": general_counts,
        "standard_counts": standard_counts,
        "family_totals": family_totals,
        "family_tool_counts": family_tool_counts,
        "company_totals": company_totals,
        "company_tool_counts": company_tool_counts,
        "months_seen": sorted(months_seen),
        "month_tool_counts": month_tool_counts,
    }


def render_stack_body(
    summary: dict[str, Any],
    *,
    dryrun_banner_html: str,
    updated_iso: str,
) -> str:
    total = int(summary["total_it_text"])
    top_tools = summary["tool_counts"].most_common(20)

    def _pct(n: int, denom: int) -> str:
        return f"{100.0 * n / denom:.0f}%" if denom > 0 else "—"

    if total == 0:
        tools_html = '<div class="card"><p class="empty-msg">No IT &amp; CP postings with text are available yet.</p></div>'
    else:
        trs = "".join(
            f'<tr><td>{_e(term)}</td><td class="num">{cnt}</td><td class="num">{_pct(cnt, total)}</td></tr>'
            for term, cnt in top_tools
        )
        tools_html = (
            '<div class="card"><div class="table-wrap"><table>'
            '<thead><tr><th>TOOL</th><th class="num">POSTINGS</th><th class="num">SHARE</th></tr></thead>'
            f"<tbody>{trs}</tbody></table></div></div>"
        )

    fam_blocks: list[str] = []
    for fam in IT_CP_FAMILY_ORDER:
        fam_total = int(summary["family_totals"].get(fam, 0))
        fam_top = summary["family_tool_counts"].get(fam, Counter()).most_common(10)
        if not fam_top:
            continue
        if fam_total < 10:
            rows_h = "".join(f'<tr><td>{_e(t)}</td><td class="num">{c}</td></tr>' for t, c in fam_top)
            note = f"Only {fam_total} postings with text (counts only, no percentages)."
            tbl = (
                '<div class="card"><div class="table-wrap"><table>'
                '<thead><tr><th>TOOL</th><th class="num">POSTINGS</th></tr></thead>'
                f"<tbody>{rows_h}</tbody></table></div></div>"
            )
        else:
            rows_h = "".join(
                f'<tr><td>{_e(t)}</td><td class="num">{c}</td><td class="num">{_pct(c, fam_total)}</td></tr>'
                for t, c in fam_top
            )
            note = f"{fam_total} postings with text"
            tbl = (
                '<div class="card"><div class="table-wrap"><table>'
                '<thead><tr><th>TOOL</th><th class="num">POSTINGS</th><th class="num">SHARE</th></tr></thead>'
                f"<tbody>{rows_h}</tbody></table></div></div>"
            )
        fam_blocks.append(f'<div class="sec-head"><h3>{_e(fam)}</h3><span class="sec-note">{_e(note)}</span></div>{tbl}')

    def _simple_list_card(counter: Counter[str], label: str) -> str:
        items = counter.most_common(20)
        if not items:
            return f'<div class="card"><p class="empty-msg">No {_e(label.lower())} mentioned yet.</p></div>'
        rows_h = "".join(f'<tr><td>{_e(t)}</td><td class="num">{c}</td></tr>' for t, c in items)
        return (
            '<div class="card"><div class="table-wrap"><table>'
            f'<thead><tr><th>{_e(label.upper())}</th><th class="num">POSTINGS</th></tr></thead>'
            f"<tbody>{rows_h}</tbody></table></div></div>"
        )

    full_months = [m for m in summary["months_seen"] if m >= "2027-01"]
    if len(full_months) < 2:
        trend_html = (
            '<div class="card"><p class="empty-msg">'
            "Month-by-month trends appear once at least two full months of live data exist."
            "</p></div>"
        )
    else:
        top10 = [t for t, _ in summary["tool_counts"].most_common(10)]
        mh = "".join(f'<th class="num">{_e(m)}</th>' for m in full_months)
        mrows = "".join(
            f'<tr><td>{_e(t)}</td>'
            + "".join(
                f'<td class="num">{summary["month_tool_counts"].get(m, Counter()).get(t, 0)}</td>'
                for m in full_months
            )
            + "</tr>"
            for t in top10
        )
        trend_html = (
            '<div class="card"><div class="table-wrap"><table>'
            f"<thead><tr><th>TOOL</th>{mh}</tr></thead><tbody>{mrows}</tbody></table></div></div>"
        )

    return f"""
{dryrun_banner_html}
<header>
  <h1>Tech stack</h1>
  <p class="subtitle">Technologies named in {total} IT &amp; CP postings with text (postings without text are excluded from percentages).</p>
  <div class="meta-bar">
    <span>Updated {_e(_fmt_date(updated_iso))}</span>
    {top_nav_html(active="stack")}
  </div>
</header>

<section>
  <div class="sec-head"><h2>Top 20 tools</h2><span class="sec-note">Share of {total} IT &amp; CP postings with text</span></div>
  {tools_html}
</section>

<section>
  <div class="sec-head"><h2>Top tools by role family</h2><span class="sec-note">Up to 10 tools per family</span></div>
  {"".join(fam_blocks) if fam_blocks else '<div class="card"><p class="empty-msg">No role-family tool data yet.</p></div>'}
</section>

<section>
  <div class="sec-head"><h2>General terms</h2><span class="sec-note">Listed separately from specific tools</span></div>
  {_simple_list_card(summary["general_counts"], "General term")}
</section>

<section>
  <div class="sec-head"><h2>Standards</h2><span class="sec-note">Listed separately from specific tools</span></div>
  {_simple_list_card(summary["standard_counts"], "Standard")}
</section>

<section>
  <div class="sec-head"><h2>Month by month</h2><span class="sec-note">Top 10 tools by first-seen month</span></div>
  {trend_html}
</section>

<footer>
  <a href="index.html">&larr; Back to main page</a>
  <span>Dictionary: stack-v2</span>
</footer>
"""


def render_company_stack_line(company_id: str, summary: dict[str, Any]) -> str:
    """Return 'Most named technologies' line when company has >= 5 IT/CP postings with text."""
    cnt = int(summary["company_totals"].get(company_id, 0))
    if cnt < 5:
        return ""
    top8 = summary["company_tool_counts"].get(company_id, Counter()).most_common(8)
    if not top8:
        return ""
    terms = ", ".join(_e(t) for t, _ in top8)
    return f'<p class="legend"><strong>Most named technologies:</strong> {terms} ({cnt} IT &amp; CP postings with text)</p>'


def render_sources_body(
    companies: list[dict[str, Any]],
    cfg: ConfigLoadResult,
    last_snap_by_co: Mapping[str, dict[str, Any]],
    last_good_by_co: Mapping[str, str],
    careers_map: Mapping[str, str],
    *,
    dryrun_banner_html: str,
    updated_iso: str,
) -> str:
    """Render public Sources page with NO internal notes, robots details, or group_c reasons."""
    rows_html: list[str] = []
    for c in companies:
        cid = c["id"]
        href = careers_map.get(cid) or ""
        name_html = (
            f'<a href="{_e(href)}" target="_blank" rel="noopener">{_e(c["name"])}</a>'
            if href
            else _e(c["name"])
        )
        system = SYSTEM_LABELS.get(c["vendor"], c["vendor"])
        lg = _fmt_date(last_good_by_co.get(cid))
        last_s = last_snap_by_co.get(cid)
        if c["health_status"] == "red":
            status = '<span class="badge badge-red">Unavailable</span>'
        elif last_s is not None and last_s["status"] != "complete":
            status = '<span class="badge badge-warn">Delayed</span>'
        else:
            status = '<span class="badge">OK</span>'
        rows_html.append(
            f'<tr><td>{name_html}</td><td>{_e(system)}</td><td class="num">{_e(lg)}</td><td>{status}</td></tr>'
        )

    # Not collected yet: names ONLY (never reasons or internal notes)
    not_collected_names: list[str] = []
    seen_names: set[str] = set()
    for item in list(cfg.group_c) + list(cfg.candidates):
        nm = str(item.get("name") or "").strip()
        if nm and nm.lower() not in seen_names:
            seen_names.add(nm.lower())
            not_collected_names.append(nm)
    not_collected_names.sort(key=str.lower)
    nc_html = (
        f'<ul class="plain-list">{"".join(f"<li>{_e(n)}</li>" for n in not_collected_names)}</ul>'
        if not_collected_names
        else '<p class="empty-msg">None.</p>'
    )

    portal_lg = _fmt_date(last_good_by_co.get("portal-robotic-careers"))
    return f"""
{dryrun_banner_html}
<header>
  <h1>Sources</h1>
  <p class="subtitle">Public career pages read every 3 days for Denmark-based roles.</p>
  <div class="meta-bar">
    <span>Updated {_e(_fmt_date(updated_iso))}</span>
    {top_nav_html(active="sources")}
  </div>
</header>

<section>
  <div class="sec-head"><h2>Collected companies ({len(companies)})</h2></div>
  <div class="card"><div class="table-wrap"><table>
    <thead><tr><th>COMPANY</th><th>JOB SYSTEM</th><th class="num">LAST GOOD DATA</th><th>STATUS</th></tr></thead>
    <tbody>{"".join(rows_html)}</tbody>
  </table></div></div>
</section>

<section>
  <div class="sec-head"><h2>Odense Robotics cluster portal</h2></div>
  <div class="card season-box">
    <p><a href="https://robotic-careers.com/jobs/" target="_blank" rel="noopener">robotic-careers.com</a> is read separately and shown on the <a href="robotics.html">Robotics cluster</a> page. Its postings are never counted in company totals. Last good data: {_e(portal_lg)}.</p>
  </div>
</section>

<section>
  <div class="sec-head"><h2>Not collected yet</h2></div>
  <div class="card season-box">{nc_html}</div>
</section>

<footer>
  <a href="index.html">&larr; Back to main page</a>
  <span>Public career pages only &middot; checked every 3 days</span>
</footer>
"""
