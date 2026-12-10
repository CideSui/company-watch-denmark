# Company Watch Denmark — Round 5 Report (Part 1)

**Date:** 2026-12-10  
**Author:** Carbon (coding agent)  
**For:** Dmytro (the Owner) and Claude  

---

## 1. Decisions A1–A3 & Pre-Flight Checks (E1–E4)

- **A1 (Publishing):** Configured `.github/workflows/collect-and-publish.yml` to deploy via `actions/configure-pages@v5` + `actions/upload-pages-artifact@v3` + `actions/deploy-pages@v4` to **`https://cidesui.github.io/company-watch-denmark/`** (no `gh-pages` branch, no generated HTML in `main`).
  - **Note for Owner:** GitHub Pages API currently returns `404` (not yet enabled with `"Source: GitHub Actions"`). Please enable **Settings -> Pages -> Source: GitHub Actions** and verify repository variable **`COMPANY_WATCH_CONTACT`** is set under **Settings -> Secrets and variables -> Actions -> Variables**.
- **A2 (Novo Nordisk C3 detail fetch):** Updated `collector/readers/json_api.py` (`novonordisk_aem`) to fetch `https://www.novonordisk.com/careers/find-a-job/job-ad.<jobId>.html` for IT/CP-looking titles under the shared 40-per-run cap (`text_pending=True` when capped/failed), tested in `tests/test_readers_fixtures.py::test_novonordisk_c3_detail_fetch_under_cap`.
- **A3 (LEGO facet fixture & Workday safety check):**
  - Recorded 1 live facet-filtered LEGO Workday response (`POST https://lego.wd103.myworkdayjobs.com/wday/cxs/lego/LEGO_External/jobs`, HTTP `200`, `10,003` bytes, `0.835` s, `total=69`, `20` items) and saved as `fixtures/workday_lego_2026-12-10.json` (+ SHA-256 in `fixtures/SHA256SUMS.txt`).
  - Added Workday safety check (`collector/readers/workday.py`): when a Denmark facet is applied, if `site_total > facet_dk_count`, the snapshot fails loudly as `error` (`format_change: Denmark facet ignored`) and collects nothing. Blank-location postings are kept only when a confirmed Denmark facet filtered the response.
- **E1–E4:**
  - **E1:** `collector/reset.py` preserves `companies.last_request_at` for all `robots_exception` companies (`terma`, `bang-olufsen`, `weibel`, `deif`, `skov`), and `collector/run.py` skips any `robots_exception` company fetched `< 72h` ago (even on manual runs).
  - **E2:** Recorded Owner confirmation of `novo-nordisk` `important: true` and `robots_exception: false` in `CHANGELOG.md`.
  - **E3:** Committed `docs/data_contract_v3.md`, `docs/data_contract_v2.md`, `docs/wireframe_v2_main.png`, and `docs/wireframe_v2_company.png`.
  - **E4:** `is_collection_due` (`collector/run.py --check-due`) measures from the most recent non-error snapshot with `requests_count > 0`, so an all-error outage retries the next day.

---

## 2. Small Fixes (B1–B6) & New 390 px Screenshots

- **B1 (`Based in <foreign>` title filter):** Added `is_foreign_based_in_title` in `collector/readers/common.py` and applied it in `collector/engine.py` (drops `"Service Manager ECSA - Based in Brazil"`, keeps `"Based in Denmark"` / `"Based in Copenhagen"`).
- **B2 (`labels-v1.1.1`):** Updated `_TITLE_GRADUATE_RE` (`\bgraduate\w*`) so `"Graduateprogram: Associate, Strategic Finance"` -> `graduate` before `associate` -> `junior`.
- **B3 (Phone layout `< 600px`):** Plain CSS in `site/assets/style.css` renders posting rows below `600px` as compact 4-line blocks (line 1: title link + deadline; line 2: company · city; line 3: family · level · work mode · date; line 4: labels) while keeping the desktop table unchanged.
  - Main page 390 px: `reports/round5_main_390.png`
  - Terma page 390 px: `reports/round5_terma_390.png`
- **B4 (Dates):** Formatted as `4 Dec 2026`; postings without `published_date` show `seen 4 Dec 2026`.
- **B5 (CSS variables):** All colours, fonts, spacing, and radii consolidated in `:root` at the top of `site/assets/style.css`.
- **B6 (Dry-run banner):** Shows `"Test data — collection starts 1 January 2027"` whenever `meta('is_dryrun') == '1'` (or `updated < 2027-01-01`), cleared automatically by `collector/reset.py`.
- **Bundle weight (`index.html + style.css + lang.js`):** **`83,369` bytes (`81.4 KB`)**, well below the `300 KB` limit.

---

## 3. Data Contract v3 (D1–D7) & Sample Score (`labels-v1.1.1`)

- **D1–D5:**
  - `collector/shared/db.py` + `collector/engine.py` now store feed `text` for all role families, `source_extra` (contact-person keys dropped, emails/phones scrubbed), `apply_deadline` (`"apply by 15 Jan"` shown on page when known), `employment_type`, `city_norm`, `region` (5 Danish regions), `cities` (JSON list), and versioned `posting_texts` (new row only when `text_hash` changes).
  - **Replay DB stats (4 Dec + 8 Dec + synthetic test DB, `667` postings):**
    - `posting_texts`: **`222`** rows
    - `source_extra` populated: **`347`** postings
    - `apply_deadline` extracted: **`15`** postings
    - `employment_type`: `full-time: 101`, `student: 34`, `temporary: 5`, `unknown: 527`
    - `region`: `Hovedstaden: 264`, `Midtjylland: 204`, `Syddanmark: 127`, `Sjælland: 29`, `Nordjylland: 7`, `unknown: 36`
    - **DB size after D1–D5:** **`3,350,528` bytes (`3.195 MB`)**, ~`5.0 KB / posting`. Projected yearly size (`1,000–3,000` postings/year + text versions): **`6–18 MB`**, well under the `100 MB` budget.
- **D7 (Public repo PII audit):** `tests/test_v3_contract.py::test_d7_full_replay_db_contains_no_emails_or_phones` scans every `postings.text`, `postings.source_extra`, and `posting_texts.text` across all 31 companies and passes with zero email/phone leaks.
- **Sample score (`python -m collector.label_report`, `labels-v1.1.1`, `n = 154`):**

| Field | Correct | Accuracy | Target | Status |
| --- | ---: | ---: | ---: | --- |
| `role_family` | 150 / 154 | **97.4%** | 90% | PASS |
| `level` | 144 / 154 | **93.5%** | 90% | PASS |
| `danish` | 144 / 154 | **93.5%** | 90% | PASS |
| `security_clearance` | 154 / 154 | **100.0%** | 100% | PASS |
| `work_mode` | 153 / 154 | **99.4%** | 90% | PASS |
| `ad_language` | 152 / 154 | **98.7%** | 90% | PASS |
| `is_unsolicited` | 154 / 154 | **100.0%** | 100% | PASS |

---

## 4. Workflows, Reset Test on a Copy, & CI

- **Workflows added:**
  - `.github/workflows/collect-and-publish.yml` (daily `05:17 UTC` + `workflow_dispatch`, `data-state` orphan branch with `watch.sqlite`, `watch.prev.sqlite`, `watch.dryrun-2026.sqlite`, Pages deploy, `$GITHUB_STEP_SUMMARY`, 20-minute timeout, `concurrency: collect`).
  - `.github/workflows/reset-for-go-live.yml` (manual reset archiving `watch.dryrun-2026.sqlite` to `data-state` and GitHub Release `dryrun-2026`).
- **Reset test on a copy (`reset_for_go_live`):**
  - Input DB: `3,350,528` bytes (`667` postings).
  - Recomputed `2` stale labels, archived `watch.dryrun-2026.sqlite` (`3,350,528` bytes), preserved `5` `robots_exception` `last_request_at` timestamps, and created fresh live DB (`98,304` bytes, `0` postings, `meta.is_dryrun = '0'`). Verified in `tests/test_v3_contract.py::test_c3_e1_e4_reset_preserves_72h_guard_and_due_check`.
- **Owner click path for the 31 Dec / 1 Jan reset:**
  1. Open **`https://github.com/CideSui/company-watch-denmark/actions/workflows/reset-for-go-live.yml`**.
  2. Click **Run workflow** (top-right of the workflow runs list).
  3. In the **confirm** box, type **`RESET`** (all caps).
  4. Click the green **Run workflow** button and wait ~1 minute for it to finish (it archives `watch.dryrun-2026.sqlite` on `data-state` + GitHub Release `dryrun-2026`, clears the test banner, and creates the empty live database while keeping the 72h robots guard).
- **Local `pytest -q`:** **`89 passed in 38.80s`**
- **Pushed commit:** `c685d9a` (CI run: `https://github.com/CideSui/company-watch-denmark/actions/runs/48540140147`)
- **Pages URL (once Pages -> GitHub Actions is enabled):** `https://cidesui.github.io/company-watch-denmark/`

*(Part 2 of `reports/round5.md` will be added after the December dry run.)*
