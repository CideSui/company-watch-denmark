"""Tests for collector.publish (priority_key, static site generation, and B6 acceptance)."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

from collector.publish import priority_key, publish_site
from collector.run import run_collection

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = REPO_ROOT / "fixtures"


def test_priority_key_every_group_boundary_and_tiebreakers() -> None:
    # Data Contract v4: 6 priority groups + inside-group tie-breakers
    # (important > not Danish required > family order > newest > uid)
    samples = [
        {"uid": "u6", "level": "senior", "role_family": "non-IT", "danish": "not stated", "published_date": "2027-01-10", "company_important": 1},
        {"uid": "u5", "level": "senior", "role_family": "test", "danish": "not stated", "published_date": "2027-01-10", "company_important": 1},
        {"uid": "u4", "level": "mid", "role_family": "non-IT", "danish": "not stated", "published_date": "2027-01-10", "company_important": 1},
        {"uid": "u3", "level": "mid", "role_family": "software", "danish": "not stated", "published_date": "2027-01-10", "company_important": 0},
        {"uid": "u2", "level": "student", "role_family": "hardware", "danish": "not stated", "published_date": "2027-01-10", "company_important": 1},
        {"uid": "u1_nonimp_emb", "level": "junior", "role_family": "embedded", "danish": "not stated", "published_date": "2027-01-15", "company_important": 0},
        {"uid": "u1_nonimp_sw_da", "level": "intern", "role_family": "software", "danish": "required", "published_date": "2027-01-15", "company_important": 0},
        {"uid": "u1_nonimp_test_da", "level": "intern", "role_family": "test", "danish": "required", "published_date": "2027-01-10", "company_important": 0},
        {"uid": "u1_imp_da", "level": "graduate", "role_family": "embedded", "danish": "required", "published_date": "2027-01-05", "company_important": 1},
        {"uid": "u1_imp_no_da", "level": "graduate", "role_family": "software", "danish": "plus", "published_date": "2027-01-05", "company_important": 1},
    ]
    ordered_uids = [p["uid"] for p in sorted(samples, key=priority_key)]
    assert ordered_uids == [
        "u1_imp_no_da",      # group 1, important + not Danish req
        "u1_imp_da",         # group 1, important beats not-Danish-required of non-important
        "u1_nonimp_emb",     # group 1, non-important + not Danish req (beats Danish req)
        "u1_nonimp_test_da", # group 1, non-important + Danish req + test beats software
        "u1_nonimp_sw_da",   # group 1, non-important + Danish req + software
        "u2",                # group 2: entry cyber-physical/hardware/other IT
        "u3",                # group 3: mid test/software/embedded
        "u4",                # group 4: entry/mid non-IT
        "u5",                # group 5: all other IT/CP
        "u6",                # group 6: senior/lead non-IT
    ]


def build_synthetic_replay_db(db_path: Path) -> None:
    """Build a test DB from 4 Dec + 8 Dec replay plus clearly marked synthetic events."""
    # 1. Baseline 4 Dec (via fallback fixtures) and 8 Dec replay
    _, code1 = run_collection(
        snapshot_date="2026-12-04",
        db_path=db_path,
        replay_dir=FIXTURES_DIR,
        fallback_fixtures=True,
    )
    assert code1 == 0
    _, code2 = run_collection(
        snapshot_date="2026-12-08",
        db_path=db_path,
        replay_dir=FIXTURES_DIR,
        fallback_fixtures=True,
    )
    assert code2 == 0

    # 2. Clearly marked SYNTHETIC fixtures filling closed, new-this-week, seasonality, and red-company
    conn = sqlite3.connect(str(db_path))
    with conn:
        # Synthetic red company (mir: 3 consecutive blocked snapshots on 5–7 Dec so max date stays 2026-12-08)
        for idx, dt in enumerate(("2026-12-05", "2026-12-06", "2026-12-07"), start=1):
            conn.execute(
                """
                INSERT INTO snapshots (
                    run_id, company_id, snapshot_date, started_at, finished_at, reader,
                    status, failure_reason, http_status
                ) VALUES (?, 'mir', ?, ?, ?, 'sap_sitemap', 'blocked', 'http_403', 403)
                """,
                (f"syn-red-{idx}", dt, f"{dt}T08:00:00Z", f"{dt}T08:00:01Z"),
            )
        conn.execute(
            "UPDATE companies SET health_status = 'red', consecutive_failures = 3 WHERE id = 'mir'"
        )

        # Synthetic "New this week" posting (2026-12-07, non-initial)
        syn_new_uid = "terma:SYN-NEW-1"
        conn.execute(
            """
            INSERT INTO postings (
                uid, company_id, source_job_id, title, title_norm, url, city,
                ad_language, work_mode, work_mode_source, published_date,
                first_seen, last_seen, missing_streak, status, is_initial, text, text_pending, labels_version
            ) VALUES (
                ?, 'terma', 'SYN-NEW-1', '[SYNTHETIC] Graduate Embedded Test Engineer',
                'graduate embedded test engineer',
                'https://career5.successfactors.eu/career?company=termaas&career_ns=job_listing&career_job_req_id=999901',
                'Lystrup', 'en', 'hybrid', 'text', '2026-12-07',
                '2026-12-07', '2026-12-08', 0, 'open', 0,
                'Synthetic test posting requiring security clearance.', 0, 'labels-v1.1.0'
            )
            """,
            (syn_new_uid,),
        )
        conn.execute(
            """
            INSERT INTO labels (
                uid, role_family, level, danish, security_clearance, is_unsolicited, labels_version, updated_at
            ) VALUES (?, 'test', 'graduate', 'not stated', 'yes', 0, 'labels-v1.1.0', '2026-12-08T00:00:00Z')
            """,
            (syn_new_uid,),
        )
        conn.execute(
            "INSERT INTO events (uid, company_id, event_type, event_date, note) VALUES (?, 'terma', 'opened', '2026-12-07', 'SYNTHETIC')",
            (syn_new_uid,),
        )

        # Synthetic "Recently closed" IT/CP posting (opened 2026-11-25, closed 2026-12-06)
        syn_closed_uid = "systematic:SYN-CLOSED-1"
        conn.execute(
            """
            INSERT INTO postings (
                uid, company_id, source_job_id, title, title_norm, url, city,
                ad_language, work_mode, published_date,
                first_seen, last_seen, missing_streak, closed_date, status, is_initial, text_pending, labels_version
            ) VALUES (
                ?, 'systematic', 'SYN-CLOSED-1', '[SYNTHETIC] Junior Software Engineer',
                'junior software engineer',
                'https://jobs.systematic.com/job/Aarhus-Junior-Software/999902/',
                'Aarhus', 'no text', 'no text', '2026-11-25',
                '2026-11-25', '2026-12-04', 2, '2026-12-06', 'closed', 0, 0, 'labels-v1.1.0'
            )
            """,
            (syn_closed_uid,),
        )
        conn.execute(
            """
            INSERT INTO labels (
                uid, role_family, level, danish, security_clearance, is_unsolicited, labels_version, updated_at
            ) VALUES (?, 'software', 'junior', 'no text', 'no text', 0, 'labels-v1.1.0', '2026-12-08T00:00:00Z')
            """,
            (syn_closed_uid,),
        )
        conn.execute(
            "INSERT INTO events (uid, company_id, event_type, event_date, note) VALUES (?, 'systematic', 'closed', '2026-12-06', 'SYNTHETIC')",
            (syn_closed_uid,),
        )
    conn.close()


def test_publish_site_acceptance_weight_links_and_sections(tmp_path: Path) -> None:
    db_path = tmp_path / "demo.sqlite"
    out_dir = tmp_path / "dist"
    build_synthetic_replay_db(db_path)

    stats = publish_site(db_path, out_dir)
    assert stats["companies_count"] == 35
    assert stats["main_bundle_bytes"] < 300 * 1024, (
        f"Main page + CSS + JS exceeded 300 KB: {stats['main_bundle_bytes']} bytes"
    )

    index_html = (out_dir / "index.html").read_text(encoding="utf-8")
    about_html = (out_dir / "about.html").read_text(encoding="utf-8")
    robotics_html = (out_dir / "robotics.html").read_text(encoding="utf-8")
    terma_html = (out_dir / "companies" / "terma.html").read_text(encoding="utf-8")
    gn_html = (out_dir / "companies" / "gn.html").read_text(encoding="utf-8")

    assert (out_dir / "assets" / "style.css").is_file()
    assert (out_dir / "assets" / "lang.js").is_file()
    assert not (out_dir / "companies" / "portal-robotic-careers.html").exists()
    assert "Robotics cluster" in index_html
    assert "BlinkTroll Robotics" in robotics_html
    assert "BlinkTroll Robotics" not in index_html
    assert "[SYNTHETIC] Graduate Embedded Test Engineer" in index_html
    assert "[SYNTHETIC] Junior Software Engineer" in index_html
    assert "34 sources OK" in index_html and "1 down" in index_html
    assert "Fills from February 2027; a full year from January 2028." in index_html

    # Clearance banner shown for Terma (>50% yes) and NOT for GN (0% yes)
    assert "Most Terma roles require a Danish security clearance." in terma_html
    assert "require a Danish security clearance" not in gn_html
    assert "Terma careers page" in terma_html
    assert "<details>" in terma_html
    assert "Test data" in index_html
    assert "8 Dec 2026" in index_html
    assert '<span class="seen-tag">seen</span>' in index_html

    # Unsolicited postings must never appear on main page or company IT/CP list
    assert "Uopfordret" not in index_html

    # All internal links must be relative (no leading '/')
    cities_html = (out_dir / "cities.html").read_text(encoding="utf-8")
    stack_html = (out_dir / "stack.html").read_text(encoding="utf-8")
    sources_html = (out_dir / "sources.html").read_text(encoding="utf-8")
    for html_text in (index_html, about_html, robotics_html, terma_html, cities_html, stack_html, sources_html):
        hrefs = re.findall(r'(?:href|src)="([^"]+)"', html_text)
        assert all(not h.startswith("/") for h in hrefs), f"Absolute-path link found: {hrefs}"

    # Part F & E & G sanity checks
    assert "Top 10 cities" in index_html
    assert "A posting listing several cities counts once in each city." in cities_html
    assert "Top 20 tools" in stack_html
    assert "General terms" in stack_html
    assert "Standards" in stack_html
    assert "Not collected yet" in sources_html
    assert "Odense Robotics cluster portal" in sources_html

    # G4: Tech Tide link on every page with navigation
    tech_tide_url = "https://cidesui.github.io/nordic-jobs-site/index.html"
    for page_name, html_text in (
        ("index.html", index_html),
        ("cities.html", cities_html),
        ("stack.html", stack_html),
        ("sources.html", sources_html),
        ("robotics.html", robotics_html),
        ("about.html", about_html),
        ("companies/terma.html", terma_html),
    ):
        assert tech_tide_url in html_text, f"Missing Tech Tide link on {page_name}"
        assert "Tech Tide" in html_text, f"Missing Tech Tide label on {page_name}"

    # G3: Forbidden internal details must never appear on any public page
    forbidden = (
        "robots_exception",
        "robots.txt",
        "private PC",
        "local_workday",
        "workday-inbox",
        "Disallow: /",
        "HTTP 429",
        "HTTP 403",
        "no new robots",
        "Claude research",
    )
    for html_file in out_dir.rglob("*.html"):
        text = html_file.read_text(encoding="utf-8")
        for needle in forbidden:
            assert needle not in text, f"Forbidden string {needle!r} leaked into {html_file}"


def test_cities_uses_each_city_own_region() -> None:
    from collector.publish_v5 import compute_city_rows

    rows = compute_city_rows(
        [
            {
                "company_id": "terma",
                "city_norm": "Lystrup",
                "region": "Midtjylland",
                "cities": '["Lystrup", "Søborg"]',
                "role_family": "software",
                "level": "mid",
            }
        ]
    )
    by_city = {r["city"]: r["region"] for r in rows}
    assert by_city["Lystrup"] == "Midtjylland"
    assert by_city["Søborg"] == "Hovedstaden"
