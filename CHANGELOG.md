# Changelog

All notable changes to `companies.yaml`, label rules, and the database schema are recorded here.

## 2026-12-31 — Bug Fix: Local Workday Guard 72h -> 40h
- **`collector/local_workday.py`:** Lowered the local fetch guard from 72 hours to `LOCAL_FETCH_GUARD_HOURS = 40` so a daily scheduled run never skips into a 4-day gap beyond the 3-day inbox window. The 72-hour robots guard in `collector/run.py` and the 3-day GitHub schedule remain unchanged.

## 2026-12-27 — Round 7 Fix: HR-Manager `take=100` & Truncation Guard
- **HR-Manager feed truncation (`companies.yaml`, `collector/readers/rss.py`, `collector/engine.py`):** Appended `take=100` to `weibel`, `deif`, and `skov` feed URLs (HR-Manager defaults to 25 sorted alphabetically, which cut off 11 Weibel postings on 23 Dec). Added guard returning `incomplete` (`failure_reason = possibly_truncated`) when HR-Manager returns `>= take` items, opening/closing nothing.

## 2026-12-27 — Round 7 (Pre-Freeze: Data Contract v5)
- **Go-live & run safety (`collector/reset.py`, `collector/run.py`, `.github/workflows/`):** Added scheduled resets on 31 Dec (`19:43` and `21:43` UTC) gated on `meta.is_dryrun = 1` and UTC date `>= 2026-12-31`; added fallback reset in `collect-and-publish.yml` on `>= 2027-01-01`; refused manual reset when `is_dryrun != 1`; refused overwriting existing archive and verified archive integrity & posting count; added 24h guard for `force_run`; added `publish_only` workflow input (with `--recompute` on stored texts).
- **Local collector & stale data (`collector/local_workday.py`, `collector/publish.py`):** Added rotating log outside Git (`local_workday.log`, last 200 lines), `pending_push` retry inside 72h, pruning to newest 2 files per company, and `"data from <date>"` badge on every posting of a company without a complete snapshot in the latest run.
- **New companies & cities (`companies.yaml`, `collector/readers/`):** Added `lever` vendor to `json_api`; added `Humlebæk` and `Espergærde` (`Hovedstaden`) and optional `single_site_city` HR-Manager fallback (`weibel`=Allerød, `deif`=Skive, `skov`=Glyngøre). Added Coloplast, Veo Technologies, Corti, and NVIDIA (`important: false`). Moved Silicon Labs, Dynatest, Newtec Engineering, and Teknologisk Institut to `group_c:` with reasons.
- **Degree label (`collector/labels.py`, `collector/shared/db.py`):** Added `degree` column and classifier (`LABELS_VERSION = "labels-v1.3.0"`, 140/154 = 90.9% agreement on `tests/labels_sample_v2.csv`), posting badges, and client-side degree filter.
- **Tech stack (`collector/stack.py`, `stack_dictionary_v2.csv`, `collector/publish_v5.py`):** Added `posting_stack` table and verbatim regex matcher (258/258 exact matches against `it_postings_26dec` on the 26 Dec DB copy), `stack.html`, and `"Most named technologies"` on company pages (>= 5 IT/CP postings with text).
- **Cities, Sources, Tech Tide & 390 px layout (`collector/publish_v5.py`, `site/assets/style.css`):** Added top-10 cities table on `index.html` and full `cities.html` (each city uses its own region via `DANISH_CITY_TO_REGION`), `sources.html` (public fields only, tested for zero forbidden internal strings), **Tech Tide** top-right link (`https://cidesui.github.io/nordic-jobs-site/index.html`), full navigation bar, and removed `overflow-x: hidden` workaround below 600 px.

## 2026-12-10 — Round 6 Fixes (Pre-Freeze)
- **Full `robotic-careers.com` portal list (`companies.yaml`, `fixtures/`):** Switched `portal-robotic-careers` from the 4-item front page to `https://robotic-careers.com/jobs/` (all 76 postings on a single HTML page; 72 non-unsolicited open, 23 IT/CP, 7 entry-level, 70 with description). Added dated fixture `fixtures/schema_page_portal-robotic-careers_jobs_2026-12-10.html` (SHA-256 recorded in `fixtures/SHA256SUMS.txt`) and updated `tests/test_readers_fixtures.py` to assert the parsed count matches the site count (`76`).
- **390 px phone header & subtitle layout (`site/assets/style.css`):** Added `@media (max-width: 600px)` wrapping and width constraints for `.meta-bar`, `.sec-head`, `.subtitle`, `.sec-note`, `.wrap`, `header`, `section`, and `.card` so mobile viewports have zero right-edge overflow.
- **Owner decisions recorded:** Workday (`local_workday.py`) remains on Option A via Windows Task Scheduler (recommended: "Run only when user is logged on"); HR-ON `robots.txt` (`Disallow: /`) remains respected (Option A), keeping Kamstrup and Inwatec in `group_c:`.

## 2026-12-10 — Round 6 (Part 1, Pre-Freeze: Data Contract v4)
- **Contract (`docs/data_contract_v4.md`):** Committed Data Contract v4.
- **Part A (Workday via Owner's PC):**
  - Added `collector/local_workday.py` (`workday-inbox` orphan branch + 72h guard) and `--workday-inbox` support in `collector/run.py` + `.github/workflows/collect-and-publish.yml` (stale/missing inbox marks company `blocked` with `failure_reason='no_local_fetch'`).
  - Re-checked HBK (`spectris/HBK_Careers`, 2 non-IT Danish roles only) and FLSmidth (`404` / moved off Workday); both kept in `group_c:`.
- **Part B (Priority order & important companies):**
  - Updated `priority_key` in `collector/publish.py`: `software` joins `test` and `embedded` in groups 1 & 3; inside each group sorts by `important` first, not `danish='required'`, role family (`test`, `software`, `embedded`, `cyber-physical`, `hardware`, `other IT`), newest, `uid`.
  - Set `important: true` on the 12 Owner-selected companies (`ambu`, `novo-nordisk`, `radiometer`, `gn`, `demant`, `ws-audiology`, `trackman`, `teton`, `force-technology`, `universal-robots`, `mir`, `danfoss`) and `important: false` on all others.
- **Part C (Dark grey theme):** Updated `:root` variables in `site/assets/style.css` (`#1f2124` background, `#282b30` cards/tables, `#f3f4f6` text, WCAG AA `6.59:1–14.66:1`).
- **Part D (Clearance rule extension, `LABELS_VERSION = "labels-v1.2.0"`):** Added NATO/EU/MISWG residence-period rule (`resided`/`stayed`/`opholdt` + NATO/EU + years) in `collector/labels.py`. Sample `security_clearance` remains 100%; live DB gained 2 Systematic Copenhagen roles (`systematic:1450144733`, `systematic:1459811433`).
- **Part E (Portal source & HR-ON):**
  - `recruit.hr-on.com/robots.txt` has `Disallow: /` and `www.kamstrup.com` returned `429`; moved `kamstrup` to `group_c:`.
  - Added `portal-robotic-careers` (`https://robotic-careers.com/`, allowed by `robots.txt`) using `robotic_careers_html` in `collector/readers/schema_page.py`, `source_kind='portal'`, `employer_name`, `also_tracked_uid`, and `robotics.html` ("Robotics cluster") in `collector/publish.py`.
- **Part F (Candidates & `group_c:`):** Audited 8 candidates + 3 group-C re-checks (`<= 3` requests each, respecting `robots.txt`); added `candidates:` (8 entries) and `group_c:` (14 entries with reasons) to `companies.yaml`.

## 2026-12-10 — Round 5 (Part 1: Data Contract v3, Schedule, GitHub Pages, Reset)
- **Docs (`docs/`):** Committed `data_contract_v3.md`, `data_contract_v2.md`, `wireframe_v2_main.png`, and `wireframe_v2_company.png`.
- **Owner confirmations (A1–A3, E2):**
  - Confirmed `novo-nordisk` `important: true` and `robots_exception: false` (allowed by `novonordisk.com/robots.txt`).
  - Added C3 IT/CP detail-page fetching (`job-ad.<jobId>.html`) for `novonordisk_aem` under the shared 40-per-run cap.
  - Recorded facet-filtered LEGO fixture `fixtures/workday_lego_2026-12-10.json` (`total=69`, `20` items) and added Workday safety check failing loudly as `error` if a Denmark facet's `total > facet_count`.
- **Data Contract v3 schema (`collector/shared/db.py`, `collector/engine.py`, readers):**
  - Added `posting_texts` (versioned scrubbed text history on hash change), `meta` (`is_dryrun`), `companies.last_request_at`, and `postings.{city_norm, region, cities, source_extra, apply_deadline, employment_type}`.
  - Stored feed text for all role families when present without extra requests; dropped contact-person keys and scrubbed emails/phones from `source_extra`, `text`, and `posting_texts`.
  - Dropped `"based in <non-Danish place>"` titles across all readers (`collector/readers/common.py`, `collector/engine.py`).
- **Labels (`collector/labels.py`, `LABELS_VERSION = "labels-v1.1.1"`):**
  - Matched compound `graduate*` titles (e.g. `Graduateprogram: Associate`) before `associate`/`junior`.
- **Site & Workflows (`collector/publish.py`, `site/assets/style.css`, `collector/reset.py`, `collector/run.py`, `.github/workflows/`):**
  - Consolidated `:root` CSS variables, added `<600px` 4-line compact mobile posting layout, `4 Dec 2026` + `seen` date formatting, `apply by <date>` deadlines, `city_norm` display, and dry-run banner.
  - Added E1 72-hour `robots_exception` guard, E4 non-error due-check (`--check-due`), `collector/reset.py` (preserving 72h guards across reset), `collect-and-publish.yml` (daily 05:17 UTC + `data-state` branch + Pages deploy), and `reset-for-go-live.yml` (`dryrun-2026` Release + `data-state` archive).

## 2026-12-09 — Round 4 (Fixes + Static Site)
- **A1 (Workday Denmark filter & facets):**
  - Added `præstø` / `praesto` / `praestoe` to `DANISH_CITIES_MAP` in `collector/readers/common.py`.
  - Stored Denmark facets in `companies.yaml`: `gn` (`filter: {locationCountry: ["49ab063f422741e2aef271de00efeac8"]}`) and `lego` (`filter: {Location: ["49ab063f422741e2aef271de00efeac8"]}`).
  - Fixed `collector/readers/workday.py` so `used_dk_facet` is scoped per site and never keeps rows whose non-empty `locationsText` is outside Denmark; multi-location checks count toward `max_detail_fetches`; unknown/foreign locations are dropped with warnings.
- **A2–A3 (`collector/labels.py`, `LABELS_VERSION = "labels-v1.1.0"`):**
  - `role_family`: added `test development` and `tester` to `test`, `qa`/`quality assurance` + `software|application|app|tester` -> `test`, standalone `IT`/`Digital, IT` -> `other IT`, `system(s) architect` & `defense/defence systems` -> `cyber-physical` (after business-systems -> `other IT`), while keeping manufacturing quality as `non-IT`.
  - `level`: `"Lead"` as first or last word of title -> `lead`; narrowed `graduate` text fallback to explicit `graduate programme` only (removing `nyuddannet` from text fallback).
- **A4 (HR-Manager foreign `Location:` filter):** Extended `_FOREIGN_WORKPLACE_RE` in `collector/readers/rss.py` to match `Location: ... <non-DK country>` lines (e.g. India, Australia in DEIF's feed).
- **A6 (`novo-nordisk` -> group A):** Added `novonordisk_aem` adapter to `collector/readers/json_api.py` and `collector/shared/config.py`, saved `fixtures/json_api_novo-nordisk_2026-12-09.json` (`86` Danish jobs) + `SHA256SUMS.txt`, and moved `novo-nordisk` back to group A in `companies.yaml` (`31` active, `1` pending: `kamstrup`).
- **Part B (`careers_url` & static site):**
  - Added optional `careers_url` to `CompanyConfig` and populated it for all `31` active companies in `companies.yaml`.
  - Implemented `collector/publish.py` (`priority_key`, main/company/about pages) and plain HTML/CSS/JS assets in `site/assets/`.

## 2026-12-09 — Round 3 (Labels + Decisions A1–A3)
- **Decision A1 (`novo-nordisk`):** Ran the single allowed live request to `https://www.novonordisk.com/bin/nncorp/careersearch?checkuser=true&keyword=&category=&country=Denmark&locale=en` (HTTP 200, 60 bytes, 0.501 s). Response returned `{"data": false, "status": 200, "message": "success"}` without job listings, so `novo-nordisk` remains in `pending:` in `companies.yaml` (30 active, 2 pending).
- **Decision A2 (`events.event_date` on `closed`):** Confirmed Option A (`closed` `event_date` = `closed_date` = date of 1st of 2 consecutive complete misses; already implemented in Round 2).
- **Decision A3 (`big_drop` on small companies):** Updated `collector/engine.py` so `big_drop` requires **more than half AND at least 4 postings missing** (`missing_count * 2 > o_count and missing_count >= 4`; `sudden_zero` unchanged).
- **Labels (`collector/labels.py`, `LABELS_VERSION = "labels-v1.0.0"`):**
  - Implemented general rule-based labelling for `role_family`, `level`, `danish`, `security_clearance`, `is_unsolicited`, `work_mode`, and `ad_language`, handling all 5 Data Contract v2 traps.
  - Added optional `seniority_hint` to `NormalizedPosting` (`collector/readers/base.py`), populated from `sap_xml` (`Seniority Level` / `Seniority` filter), SmartRecruiters `experienceLevel`, and Recruitee `experience_code`.
  - Integrated labelling into `collector/engine.py` (writes/updates `labels` and `postings` label columns on insert, `text_pending` → 0 arrival, title change, or `labels_version` change; replaced temporary `is_unsolicited_title` check).
  - Added `collector/label_report.py` and `tests/test_labels_sample.py` (all 7 sample targets pass: `role_family` 97.4%, `level` 92.9%, `danish` 93.5%, `security_clearance` 100.0%, `work_mode` 99.4%, `ad_language` 98.7%, `is_unsolicited` 100.0%).

## 2026-12-08 — Round 2 (Snapshots, Events, Failures)
- **Watchlist (`companies.yaml`):** Moved `novo-nordisk` from group A to `pending:` (`"career2 feed is the US entity only (8 Dec 2026)"`). Active group-A companies: 30; pending: 2 (`kamstrup`, `novo-nordisk`).
- **Schema additions (`collector/shared/db.py`):**
  - Added `postings.text_pending` (`INTEGER NOT NULL DEFAULT 0`, A4) to support capping detail fetches at 40 per run and backfilling oldest-first.
  - Added `companies.health_status` (`'ok' | 'red'`) and `companies.consecutive_failures` (`INTEGER NOT NULL DEFAULT 0`, B3).
  - Added `snapshots.pending_postings_json` (`TEXT`) to allow confirming `sudden_zero` / `big_drop` incomplete snapshots on the next run.
- **Contract clarification (B2.4):** Reappearing `uid` > 30 days after `closed_date` counts as a new `opened` event with a new `first_seen`, preserving the prior `closed` event.
- **Engine & Orchestrator:** Implemented `collector/engine.py` (snapshot statuses, events, 3-failure red rule, atomic per-company transactions), `collector/run.py` (live + `--replay` mode, 40-detail-fetch cap, oldest-first `text_pending` backfill), and bot-check detection in `collector/shared/http.py`.
- **Fixtures & CI:** Added `.gitattributes` (`-text` on `fixtures/**` and `tests/labels_sample.csv`) so GitHub Actions Linux runners receive exact raw fixture bytes, plus 7 `2026-12-08` replay fixtures in `fixtures/SHA256SUMS.txt`.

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
