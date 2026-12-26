"""Offline fixture acceptance tests (C1 & C2) for all 6 readers."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import pytest

from collector.readers import json_api, rss, sap_sitemap, sap_xml, schema_page, workday
from collector.readers.base import FormatChangeError
from collector.shared.config import CompanyConfig, load_config
from collector.shared.http import PoliteFetcher
from collector.shared.sample import load_labels_sample

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = REPO_ROOT / "fixtures"
SAMPLE_CSV = REPO_ROOT / "tests" / "labels_sample.csv"


def _company_by_id(company_id: str) -> CompanyConfig:
    cfg = load_config(REPO_ROOT / "companies.yaml")
    for c in cfg.companies:
        if c.id == company_id:
            return c
    raise KeyError(company_id)


@dataclass
class _FakeResp:
    status_code: int
    content: bytes
    headers: dict[str, str] | None = None

    def __post_init__(self) -> None:
        if self.headers is None:
            self.headers = {}


class _MapSession:
    def __init__(self, routes: dict[str, _FakeResp | list[_FakeResp]]) -> None:
        self.routes = routes
        self.calls: list[tuple[str, str]] = []

    def request(self, method: str, url: str, **kwargs):
        self.calls.append((method, url))
        val = self.routes[url]
        if isinstance(val, list):
            return val.pop(0)
        return val


def test_sap_xml_terma_fixture() -> None:
    terma = _company_by_id("terma")
    raw, postings = sap_xml.parse_sap_xml((FIXTURES_DIR / "sap_xml_terma.xml").read_bytes(), terma)
    assert raw == 102
    assert len(postings) == 75
    first = postings[0]
    assert "career_ns=job_listing" in first.url
    assert f"career_job_req_id={first.source_job_id}" in first.url
    if first.published_date:
        assert len(first.published_date) == 10 and first.published_date[4] == "-"


def test_sap_sitemap_ambu_and_page_and_brand_filter() -> None:
    raw, candidates = sap_sitemap.parse_sap_sitemap_urls(
        (FIXTURES_DIR / "sap_sitemap_ambu.xml").read_bytes()
    )
    assert raw == 157
    assert len(candidates) == 51
    assert all(c["city"] == "Ballerup" for c in candidates)

    ambu_text = sap_sitemap.parse_sap_job_page(
        (FIXTURES_DIR / "sap_page_ambu.html").read_text(encoding="utf-8")
    )
    assert "Embedded Software Developer (Embedded Linux)" in ambu_text

    # brand_filter splitting on shared Teradyne host
    synthetic = b"""<?xml version="1.0" encoding="UTF-8"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://jobs.teradyne.com/Universal-Robots/job/Odense-Software-Engineer/1001/</loc></url>
      <url><loc>https://jobs.teradyne.com/MiR/job/Odense-Robotics-Engineer/1002/</loc></url>
    </urlset>"""
    ur_raw, ur_cand = sap_sitemap.parse_sap_sitemap_urls(synthetic, brand_filter="/Universal-Robots/")
    mir_raw, mir_cand = sap_sitemap.parse_sap_sitemap_urls(synthetic, brand_filter="/MiR/")
    assert ur_raw == 1 and [c["source_job_id"] for c in ur_cand] == ["1001"]
    assert mir_raw == 1 and [c["source_job_id"] for c in mir_cand] == ["1002"]


def test_workday_lego_list_detail_paging_and_multisite() -> None:
    total, _facets, items = workday.parse_workday_list(
        (FIXTURES_DIR / "workday_list_lego.json").read_bytes(),
        host="lego.wd103.myworkdayjobs.com",
        site="LEGO_External",
    )
    assert total == 342
    assert len(items) == 20
    dk_items = [it for it in items if it["is_denmark"]]
    # 7 items in Billund (including 1 dual-location role with locationsText='United Kingdom')
    assert len(dk_items) == 7

    detail = workday.parse_workday_detail((FIXTURES_DIR / "workday_job_lego.json").read_bytes())
    assert detail["title"] == "Software Engineer (C++/BLE/Native)"
    assert detail["source_job_id"] == "0000040330"
    assert detail["city"] == "Billund Project House"
    assert detail["country"] == "Denmark"
    assert detail["text"] and "Bluetooth" in detail["text"]

    # Paging stops at total and deduplicates by externalPath across pages and sites
    gn = _company_by_id("gn")
    page_a = json.dumps(
        {
            "total": 2,
            "jobPostings": [
                {
                    "title": "Software Engineer",
                    "externalPath": "/job/Ballerup/Software-Engineer_R1",
                    "bulletFields": ["Ballerup", "R1"],
                }
            ],
        }
    ).encode()
    page_b = json.dumps(
        {
            "total": 2,
            "jobPostings": [
                {
                    "title": "Software Engineer",
                    "externalPath": "/job/Ballerup/Software-Engineer_R1",
                    "bulletFields": ["Ballerup", "R1"],
                },
                {
                    "title": "Marketing Coordinator",
                    "externalPath": "/job/Ballerup/Marketing_R2",
                    "bulletFields": ["Ballerup", "R2"],
                },
            ],
        }
    ).encode()
    session = _MapSession(
        {
            "https://gn.wd3.myworkdayjobs.com/wday/cxs/gn/GN-Careers/jobs": [
                _FakeResp(200, page_a),
                _FakeResp(200, page_b),
            ],
            "https://gn.wd3.myworkdayjobs.com/wday/cxs/gn/ReSoundCareers/jobs": [
                _FakeResp(200, page_b),
            ],
            "https://gn.wd3.myworkdayjobs.com/wday/cxs/gn/GN-Careers/job/Ballerup/Software-Engineer_R1": _FakeResp(
                200, (FIXTURES_DIR / "workday_job_lego.json").read_bytes()
            ),
        }
    )
    fetcher = PoliteFetcher(contact="test@example.invalid", session=session, min_interval=0.0)
    res = workday.read(gn, fetcher, max_detail_fetches=2)
    assert res.status == "complete"
    assert [p.source_job_id for p in res.postings] == ["R1", "R2"]
    assert res.detail_fetches_performed == 1

    # Saved live fixtures: Microchip ("Denmark - Herlev") and Maersk ("Denmark, Tinglev, 6360")
    _, _, mc_items = workday.parse_workday_list(
        (FIXTURES_DIR / "workday_microchip-herlev_2026-12-08.json").read_bytes(),
        host="microchiphr.wd5.myworkdayjobs.com",
        site="External",
    )
    assert sum(1 for it in mc_items if it["is_denmark"]) == 2
    assert mc_items[0]["city"] == "Herlev"

    _, _, mci_items = workday.parse_workday_list(
        (FIXTURES_DIR / "workday_maersk-container-industry_2026-12-08.json").read_bytes(),
        host="maersk.wd3.myworkdayjobs.com",
        site="MCI_Careers",
    )
    assert sum(1 for it in mci_items if it["is_denmark"]) == 8


def test_rss_fixtures_counts_and_skov_japan_drop() -> None:
    wsa = _company_by_id("ws-audiology")
    wsa_raw, wsa_dk, _ = rss.parse_rss((FIXTURES_DIR / "rss_teamtailor_wsa.xml").read_bytes(), wsa)
    assert wsa_raw == 62
    assert len(wsa_dk) == 17

    force = _company_by_id("force-technology")
    force_raw, force_dk, _ = rss.parse_rss(
        (FIXTURES_DIR / "rss_talentsoft_force.xml").read_bytes(), force
    )
    assert force_raw == 3
    assert len(force_dk) == 3

    skov = _company_by_id("skov")
    skov_raw, skov_dk, skov_warn = rss.parse_rss(
        (FIXTURES_DIR / "rss_hrmanager_skov.xml").read_bytes(), skov
    )
    assert skov_raw == 8
    assert len(skov_dk) == 6
    assert all(p.city for p in skov_dk)  # single_site_city fallback (Glyngøre) fills empty HR-Manager locations


def test_json_api_fixtures_counts_and_c3_detail_gate() -> None:
    soundboks = _company_by_id("soundboks")
    sb_raw, sb_dk = json_api.parse_json_api(
        (FIXTURES_DIR / "json_recruitee_soundboks.json").read_bytes(), soundboks
    )
    assert sb_raw == 4 and len(sb_dk) == 4

    teton = _company_by_id("teton")
    tt_raw, tt_dk = json_api.parse_json_api(
        (FIXTURES_DIR / "json_ashby_teton.json").read_bytes(), teton
    )
    assert tt_raw == 39 and len(tt_dk) == 18

    beumer = _company_by_id("beumer")
    bm_raw, bm_dk = json_api.parse_json_api(
        (FIXTURES_DIR / "json_smartrecruiters_beumer.json").read_bytes(), beumer
    )
    assert bm_raw == 14 and len(bm_dk) == 14

    schneider = _company_by_id("schneider-kolding")
    se_raw, se_dk = json_api.parse_json_api(
        (FIXTURES_DIR / "json_jibe_schneider.json").read_bytes(), schneider
    )
    assert se_raw == 18 and len(se_dk) == 13
    assert all(p.url == f"https://careers.se.com/jobs/{p.source_job_id}" for p in se_dk)


def test_workday_gn_2026_12_08_filters_out_foreign_postings() -> None:
    from collector.shared.http import FetchResult

    gn = _company_by_id("gn")
    raw_bytes = (FIXTURES_DIR / "workday_gn_2026-12-08.json").read_bytes()

    class _GNReplayFetcher:
        skip_facet_total_check = True

        def post(self, url: str, **kwargs) -> FetchResult:
            return FetchResult(status="ok", http_status=200, body=raw_bytes, url=url, attempts=1)

        def get(self, url: str, **kwargs) -> FetchResult:
            return FetchResult(status="error", http_status=404, body=None, url=url, attempts=1)

    res = workday.read(gn, _GNReplayFetcher(), max_detail_fetches=0)
    assert res.status == "complete"
    cities = {p.city for p in res.postings}
    assert cities == {"Ballerup", "Præstø"}
    assert len(res.postings) == 6
    assert all("North-America" not in p.url for p in res.postings)


def test_novonordisk_aem_fixture() -> None:
    nn = _company_by_id("novo-nordisk")
    raw_bytes = (FIXTURES_DIR / "json_api_novo-nordisk_2026-12-09.json").read_bytes()
    total, postings = json_api.parse_json_api(raw_bytes, nn)
    assert total == 86
    assert len(postings) == 86
    assert postings[0].source_job_id == "349559.en_GB"
    assert postings[0].title == "Senior PV Technology Professional"
    assert postings[0].city == "Søborg"
    assert postings[0].url == "https://www.novonordisk.com/careers/find-a-job/job-ad.349559.en_GB.html"


def test_lego_facet_fixture_and_safety_check_on_ignored_filter() -> None:
    import json
    from collector.shared.http import FetchResult

    lego = _company_by_id("lego")
    good_bytes = (FIXTURES_DIR / "workday_lego_2026-12-10.json").read_bytes()

    class _GoodLegoFetcher:
        def post(self, url: str, **kwargs) -> FetchResult:
            return FetchResult(status="ok", http_status=200, body=good_bytes, url=url, attempts=1)

        def get(self, url: str, **kwargs) -> FetchResult:
            return FetchResult(status="error", http_status=404, body=None, url=url, attempts=1)

    res_ok = workday.read(lego, _GoodLegoFetcher(), max_detail_fetches=0)
    assert res_ok.status == "complete"
    assert len(res_ok.postings) == 19

    # A3 safety check: if server ignores the Denmark facet (total > facet count), status must be error
    bad_payload = json.loads(good_bytes.decode("utf-8"))
    bad_payload["total"] = 342
    bad_bytes = json.dumps(bad_payload).encode("utf-8")

    class _BadLegoFetcher:
        def post(self, url: str, **kwargs) -> FetchResult:
            return FetchResult(status="ok", http_status=200, body=bad_bytes, url=url, attempts=1)

        def get(self, url: str, **kwargs) -> FetchResult:
            return FetchResult(status="error", http_status=404, body=None, url=url, attempts=1)

    res_err = workday.read(lego, _BadLegoFetcher(), max_detail_fetches=0)
    assert res_err.status == "error"
    assert res_err.postings == []
    assert "Denmark facet ignored" in (res_err.error or "")


def test_novonordisk_c3_detail_fetch_under_cap() -> None:
    from collector.shared.http import FetchResult

    nn = _company_by_id("novo-nordisk")
    list_bytes = (FIXTURES_DIR / "json_api_novo-nordisk_2026-12-09.json").read_bytes()
    ad_html = b"<html><body><main><h1>Software Engineer</h1><p>Hybrid work. Apply by 15 Jan 2027.</p></main></body></html>"

    class _NNFetcher:
        def get(self, url: str, **kwargs) -> FetchResult:
            if "careersearch" in url:
                return FetchResult(status="ok", http_status=200, body=list_bytes, url=url, attempts=1)
            return FetchResult(status="ok", http_status=200, body=ad_html, url=url, attempts=1)

    res = json_api.read(nn, _NNFetcher(), max_detail_fetches=2)
    assert res.status == "complete"
    assert res.detail_fetches_performed == 2
    assert any(p.text and "Hybrid work" in p.text for p in res.postings)
    assert any(p.text_pending for p in res.postings)


def test_portal_robotic_careers_html_fixture() -> None:
    import re

    raw_html = (
        FIXTURES_DIR / "schema_page_portal-robotic-careers_jobs_2026-12-10.html"
    ).read_text(encoding="utf-8")
    expected_on_page = len(re.findall(r'<li\s+class="nkt-job', raw_html))
    postings = schema_page.parse_robotic_careers_html(raw_html)
    assert len(postings) == expected_on_page == 76
    assert any(p.employer_name == "BlinkTroll Robotics" and p.source_job_id == "365215" for p in postings)


def test_schema_page_gatehouse_fixture() -> None:
    postings = schema_page.parse_schema_job_page(
        (FIXTURES_DIR / "schemaorg_page_gatehouse.html").read_text(encoding="utf-8"),
        page_url="https://career.hitalento.com/gatehouse-satcom/job/senior-system-administrator/",
    )
    assert len(postings) == 1
    p = postings[0]
    assert p.source_job_id == "senior-system-administrator"
    assert p.city == "Nørresundby"
    assert p.published_date is None
    assert p.text and "Gatehouse Satcom" in p.text


def test_sample_152_danish_rows_found_and_japan_rows_dropped() -> None:
    rows = load_labels_sample(SAMPLE_CSV)
    assert len(rows) == 154

    _, terma_dk = sap_xml.parse_sap_xml(
        (FIXTURES_DIR / "sap_xml_terma.xml").read_bytes(), _company_by_id("terma")
    )
    _, wsa_dk, _ = rss.parse_rss(
        (FIXTURES_DIR / "rss_teamtailor_wsa.xml").read_bytes(), _company_by_id("ws-audiology")
    )
    _, force_dk, _ = rss.parse_rss(
        (FIXTURES_DIR / "rss_talentsoft_force.xml").read_bytes(), _company_by_id("force-technology")
    )
    _, skov_dk, _ = rss.parse_rss(
        (FIXTURES_DIR / "rss_hrmanager_skov.xml").read_bytes(), _company_by_id("skov")
    )
    _, sb_dk = json_api.parse_json_api(
        (FIXTURES_DIR / "json_recruitee_soundboks.json").read_bytes(), _company_by_id("soundboks")
    )
    _, tt_dk = json_api.parse_json_api(
        (FIXTURES_DIR / "json_ashby_teton.json").read_bytes(), _company_by_id("teton")
    )
    _, bm_dk = json_api.parse_json_api(
        (FIXTURES_DIR / "json_smartrecruiters_beumer.json").read_bytes(), _company_by_id("beumer")
    )
    _, se_dk = json_api.parse_json_api(
        (FIXTURES_DIR / "json_jibe_schneider.json").read_bytes(), _company_by_id("schneider-kolding")
    )
    _, _, lego_items = workday.parse_workday_list(
        (FIXTURES_DIR / "workday_list_lego.json").read_bytes(),
        host="lego.wd103.myworkdayjobs.com",
        site="LEGO_External",
    )

    keys_by_fixture: dict[str, set[str]] = {
        "sap_xml_terma.xml": {p.source_job_id for p in terma_dk},
        "rss_teamtailor_wsa.xml": {p.url for p in wsa_dk},
        "rss_talentsoft_force.xml": {p.url for p in force_dk},
        "rss_hrmanager_skov.xml": {p.url for p in skov_dk},
        "json_recruitee_soundboks.json": {p.url for p in sb_dk},
        "json_ashby_teton.json": {p.url for p in tt_dk},
        "json_smartrecruiters_beumer.json": {p.source_job_id for p in bm_dk},
        "json_jibe_schneider.json": {p.external_path or "" for p in se_dk},
        "workday_list_lego.json": {it["external_path"] for it in lego_items if it["is_denmark"]},
    }

    for row in rows:
        if row["id"] in {"S105", "S125"}:
            assert row["fixture_key"] not in keys_by_fixture["rss_hrmanager_skov.xml"]
        else:
            assert row["fixture_key"] in keys_by_fixture[row["fixture_file"]], (
                f"Sample row {row['id']} missing from {row['fixture_file']} reader output"
            )


def test_readers_fail_loudly_on_format_changes() -> None:
    with pytest.raises(FormatChangeError, match="ReqId"):
        sap_xml.parse_sap_xml(b"<Jobs><Job><JobTitle>Dev</JobTitle></Job></Jobs>", _company_by_id("terma"))

    with pytest.raises(FormatChangeError, match="Unexpected root element"):
        sap_sitemap.parse_sap_sitemap_urls(b"<html>not xml</html>")

    with pytest.raises(FormatChangeError, match="jobPostings"):
        workday.parse_workday_list(b'{"total": 0}', host="h", site="s")

    with pytest.raises(FormatChangeError, match="title"):
        rss.parse_rss(b"<rss><channel><item><link>https://x</link></item></channel></rss>", _company_by_id("skov"))

    with pytest.raises(FormatChangeError, match="offers"):
        json_api.parse_json_api(b'{"items": []}', _company_by_id("soundboks"))

    with pytest.raises(FormatChangeError, match="JobPosting"):
        schema_page.parse_schema_job_page("<html><body>no json-ld</body></html>")


def test_round7_new_company_fixtures() -> None:
    # Coloplast (SAP CSB sitemap)
    col_xml = (FIXTURES_DIR / "sap_sitemap_coloplast_2026-12-26.xml").read_bytes()
    col_total, col_dk = sap_sitemap.parse_sap_sitemap_urls(col_xml)
    assert col_total == 244
    assert len(col_dk) == 18
    assert any(p["city"] == "Humlebæk" for p in col_dk)
    assert any(p["city"] == "Espergærde" for p in col_dk)

    # Veo Technologies (Lever JSON API with Denmark filtering)
    veo_raw, veo_dk = json_api.parse_json_api(
        (FIXTURES_DIR / "json_api_veo_2026-12-26.json").read_bytes(), _company_by_id("veo")
    )
    assert veo_raw == 27
    assert len(veo_dk) == 23
    assert all(p.country == "Denmark" for p in veo_dk)
    assert all(p.text for p in veo_dk)
    assert all("miami" not in p.city.lower() for p in veo_dk)

    # Corti (Ashby JSON API)
    corti_raw, corti_dk = json_api.parse_json_api(
        (FIXTURES_DIR / "json_api_corti_2026-12-26.json").read_bytes(), _company_by_id("corti")
    )
    assert corti_raw == 6
    assert len(corti_dk) == 5
    assert all(p.city == "Copenhagen" for p in corti_dk)

    # NVIDIA (Workday)
    nv_total, _, nv_items = workday.parse_workday_list(
        (FIXTURES_DIR / "workday_nvidia_2026-12-26.json").read_bytes(),
        host="nvidia.wd5.myworkdayjobs.com",
        site="NVIDIAExternalCareerSite",
    )
    assert nv_total == 1
    assert len(nv_items) == 1
    assert nv_items[0]["is_denmark"] is True
    assert "Roskilde" in (nv_items[0]["locations_text"] or "")
