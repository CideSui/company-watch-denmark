# Changelog

All notable changes to `companies.yaml`, label rules, and the database schema are recorded here.

## 2026-12-08 — Round 1 (Readers & Live Verification)
- **Contract clarifications, 8 Dec 2026:**
  - B1: `danish` value for ads with no text is `no text`; `tests/labels_sample.csv` loader maps `not stated (no text)` -> `no text`; removed `not stated (no text)` from `db.py` check constraint.
  - B2: `level = 'n/a'` is allowed only when `is_unsolicited = 1` (enforced in `db.py` check constraint and `tests/test_labels_sample_join.py`).
  - B3: `companies.yaml` is canonical (`brand_filter` inside `source`, `group` defaults to `'A'`, snake_case vendors); removed `evidence_date` from schema and `tracking_started` from `CompanyConfig` (stored in SQLite only).
  - B4: Same-host politeness interval remains >= 2.0 s.
  - B5: HR-Manager drops postings clearly outside Denmark (`S105`, `S125` in Japan) and keeps no-location postings with empty `city` and a warning.
  - B6: Company page metadata (`sector`, `careers_url`, banner) deferred to Round 4.
  - B7: `blocked` and `error` behave identically to `incomplete` (never close postings, count toward 3-in-a-row red rule).
- **Pipeline merge (`CideSui/nordic-jobs-pipeline` @ `86404bc3017a27a9545a790e1f3a453c7449d999`):**
  - Merged gender-suffix stripping and `C++`/`C#` preservation into `collector/shared/title_norm.py`.
  - Extended `collector/shared/pii.py` for parenthesized country codes while keeping contact names intact (Data Contract v2 wins over `redactContactLines`).
  - Added `collector/shared/repost.py` (30-day rule from `closed_date`/open status per Data Contract v2) and `collector/shared/title_classifier.py` (cheap IT/CP gate for C3).
- **`companies.yaml` updates (C4):**
  - `bang-olufsen`: set `source.country_field: filter4`.
  - `radiometer`: set `source.filter` to Workday facets `{CF_CDSE_REC_JOB_Req_OpCo_Extended: ["d6411cefd940108668b0e0d3a44aa0b2"], locationCountry: ["49ab063f422741e2aef271de00efeac8"]}`.
- **Readers & fixtures:** Implemented all 6 readers (`sap_xml`, `sap_sitemap`, `workday`, `rss`, `json_api`, `schema_page`), `collector/live_check.py`, and added 20 new dated fixtures (`2026-12-08`) to `fixtures/SHA256SUMS.txt`.

## 2026-12-08 — Round 0 (Setup)
- Initialized repository layout (`collector/`, `site/`, `data/`, `fixtures/`, `tests/`, `.github/workflows/`).
- Added `companies.yaml` (31 group-A companies + 1 pending company `kamstrup`) and `collector/shared/config.py` schema validation.
- Added 13 raw vendor fixtures from `2026-12-04` with `fixtures/SHA256SUMS.txt` and `tests/labels_sample.csv` (154 labelled postings).
- Implemented shared helpers: `collector/shared/title_norm.py`, `collector/shared/pii.py`, `collector/shared/http.py`.
- Implemented SQLite schema v2 (`companies`, `postings`, `snapshots`, `labels`, `events`) in `collector/shared/db.py`.
- Added `.github/workflows/tests.yml` to run `pytest -q` on push and pull request.
