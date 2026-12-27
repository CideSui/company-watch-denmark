# Round 7 Report (Pre-Freeze, Data Contract v5)

- **Date:** 2026-12-27
- **Repository:** https://github.com/CideSui/company-watch-denmark (`main`)
- **Commits:** `4a67c5b` (Part A), `f60f0a2` (Part B), `0104f7c` (Part C), `95b0bf3` (Part D), `bd56b83` (Parts E–H), `874c75c` (final fixes + `CHANGELOG.md`)
- **Local Test Suite:** `pytest -q` -> **`106 passed in 63.53s`** (0 failures, 0 skipped)
- **GitHub Actions `Tests` CI:** [52135885782](https://github.com/CideSui/company-watch-denmark/actions/runs/52135885782) — `completed` / `success`

---

## 1. Status of Parts A–H

| Part | Status | Notes |
| --- | --- | --- |
| **A. Go-live** | **done** | Scheduled resets (`43 19 31 12 *`, `43 21 31 12 *`), `is_dryrun = 1` + UTC date guards, fallback reset on `>= 2027-01-01`, archive non-overwrite & integrity check, empty site, `initial` snapshot after skip, 24h `force_run` guard, `publish_only` workflow input. `tests/test_go_live.py` 6/6 passed. |
| **B. 26 Dec issues** | **partly** | B2/B3 (`local_workday.py` log outside Git capped at 200 lines, `pending_push` retry inside 72h, prune to newest 2 files/company), B4 (`data from <date>` badge on stale postings), B5 (Schneider probe), B6 (Novo Nordisk audit + `single_site_city` HR-Manager fallback), B7 (Weibel audit) are **done**. **B1 (`CompanyWatch-Workday`)** root cause found (`Arguments: m collector.local_workday`, missing `-`), but `Set-ScheduledTask` returned `Access is denied` (`0x80070005`) — requires elevated PowerShell by Owner (commands in Section 2). |
| **C. New companies** | **done** | Added `lever` vendor (`json_api`), `Humlebæk`/`Espergærde` (`Hovedstaden`), 4 companies (`important: false`) with dated fixtures + SHA-256 sums, and moved 4 unsupported/blocked companies to `group_c:`. |
| **D. Degree label** | **done** | `LABELS_VERSION = "labels-v1.3.0"`, `140/154` (**90.9%**) on `tests/labels_sample_v2.csv`, posting badge, and client-side filter working alongside Danish language filter. |
| **E. Tech stack** | **done** | `posting_stack` table + verbatim `stack_dictionary_v2.csv` matcher (`258/258` exact matches, `0` diffs on the 26 Dec DB copy), `stack.html`, company `"Most named technologies"` (>= 5 IT/CP postings with text). |
| **F. Cities** | **done** | Top-10 cities on `index.html` and full `cities.html` (`City not stated` last, multi-city note, portal excluded). Fixed per-city region lookup via `DANISH_CITY_TO_REGION` so `Søborg` shows `Hovedstaden` (unit-tested and verified in rehearsal). |
| **G. Sources & links** | **done** | `sources.html` (public fields only; portal section; names-only `"Not collected yet"`), full navigation bar (`Cities`, `Stack`, `Sources`), G3 forbidden-string test across all built HTML, and **Tech Tide** link (`https://cidesui.github.io/nordic-jobs-site/index.html`) on every page. |
| **H. 390 px header** | **done** | Removed `overflow-x: hidden` workaround below `600px` and enabled clean flex wrapping for `.meta-bar`, `h1`, and `.top-nav`. |

---

## 2. Dress Rehearsal Numbers & Windows Task Result

### Dress rehearsal (copy of `origin/data-state:watch.sqlite`, 2026-12-26)

| Stage | `companies` | `postings` | `labels` | `snapshots` | `events` | `posting_texts` | `posting_stack` | `is_dryrun` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Before reset | 32 | 1230 | 1230 | 235 | 1451 | 519 | — | `1` |
| Archive (`watch.dryrun-2026.sqlite`) | 32 | 1230 | 1230 | 235 | 1451 | 519 | 1275 | `1` |
| After reset | 36 | 0 | 0 | 0 | 0 | 0 | 0 | `0` |
| After first run (`2027-01-01`, replay fixtures) | 36 | 783 | 783 | 36 | 768 | 317 | 534 | `0` |

- `reset_for_go_live` preserved **5** `robots_exception` guards and recomputed **1230** archived labels.
- Empty site built cleanly: `companies_count=35, open_count=0, entry_count=0, main_bundle_bytes=25657`.
- First run exited `0` (`36/36 complete`, `incomplete=0, blocked=0, error=0, red=0`).
- Live-like site built cleanly: `companies_count=35, open_count=696, entry_count=85, main_bundle_bytes=88915` (`86.8 KB`).
- Verified in `cities.html`: **`Søborg -> Hovedstaden`**.

### Windows Task Scheduler (`CompanyWatch-Workday`)

- **Current state (27 Dec 2026):** `Arguments` = `m collector.local_workday` (missing leading `-`), `LastRunTime` = `25-Dec-26 16:57:32`, **`LastTaskResult = 2`**, `StartWhenAvailable = True`.
- `Set-ScheduledTask` from this shell returned `Access is denied` (`0x80070005`). Run in **PowerShell as Administrator** to fix and verify result code `0`:

```powershell
$a = New-ScheduledTaskAction -Execute 'C:\Users\coole\.gemini\antigravity\scratch\company-watch-denmark\.venv\Scripts\python.exe' -Argument '-m collector.local_workday' -WorkingDirectory 'C:\Users\coole\.gemini\antigravity\scratch\company-watch-denmark'
Set-ScheduledTask -TaskName 'CompanyWatch-Workday' -Action $a
Start-ScheduledTask -TaskName 'CompanyWatch-Workday'
Start-Sleep -Seconds 5
(Get-ScheduledTaskInfo -TaskName 'CompanyWatch-Workday').LastTaskResult
```

---

## 3. The Eight Candidate Companies

| Company | Added? | Reader / Vendor | DK postings (fixture) | IT/CP (title) | Reason / notes |
| --- | --- | --- | ---: | ---: | --- |
| **Coloplast** | Yes | `sap_sitemap` (`successfactors_csb`) | 18 | 0 | `careers.coloplast.com/sitemap.xml` (244 total URLs); added `Humlebæk` & `Espergærde`. |
| **Veo Technologies** | Yes | `json_api` (`lever`) | 23 | 11 | `api.lever.co/v0/postings/veo?mode=json` (27 total; filtered Miami/US out). |
| **Corti** | Yes | `json_api` (`ashby`) | 5 | 2 | `api.ashbyhq.com/posting-api/job-board/corti` (6 total; 1 London-only dropped, 1 talent community). |
| **NVIDIA** | Yes | `workday` | 1 | 1 | `nvidia.wd5.myworkdayjobs.com` (`NVIDIAExternalCareerSite`); 1 detail request (`<= 40` local cap). |
| **Silicon Labs** | No (`group_c`) | — | — | — | `silabs.com/about-us/careers` returned `HTTP 403`. |
| **Dynatest** | No (`group_c`) | — | — | — | Emply (`dynatest.career.emply.com`), 0 `JobPosting` JSON-LD blocks, no Emply reader. |
| **Newtec Engineering** | No (`group_c`) | — | — | — | `newtec.com/career/jobs` has no `JobPosting` JSON-LD or supported ATS. |
| **Teknologisk Institut** | No (`group_c`) | — | — | — | Uses HR-Manager (`candidate.hr-manager.net`); no new `robots.txt` exception. |

All 4 added companies have `important: false`.

---

## 4. Degree Label Agreement (`labels_sample_v2.csv`)

- **All 8 labels meet target thresholds:**
  - `role_family`: 150/154 (`97.4%`)
  - `level`: 144/154 (`93.5%`)
  - `danish`: 144/154 (`93.5%`)
  - `security_clearance`: 154/154 (`100.0%`)
  - `work_mode`: 153/154 (`99.4%`)
  - `ad_language`: 152/154 (`98.7%`)
  - `is_unsolicited`: 154/154 (`100.0%`)
  - **`degree`: 140/154 (`90.9%`)**

- **14 disagreeing rows on `degree`:**
  1. `S072` | exp=`other` | got=`engineering` | 2026-279 - Teknisk salgspraktikant, Brøndby
  2. `S082` | exp=`other` | got=`not mentioned` | Project Manager, Program Excellence, Lystrup
  3. `S090` | exp=`not mentioned` | got=`other` | Product Marketing & Intelligence Manager
  4. `S037` | exp=`computer science + engineering` | got=`engineering` | Quality Manager, Quality Assurance for Product & Solutions, Lystrup
  5. `S049` | exp=`other` | got=`engineering` | Senior Commercial Audiology Manager - Signia, Rexton & Tactical Brands
  6. `S051` | exp=`other` | got=`not mentioned` | Customer Success Manager - 1 Year Maternity Cover, Jutland Denmark
  7. `S053` | exp=`not mentioned` | got=`other` | Senior Data Engineer
  8. `S078` | exp=`other` | got=`not mentioned` | Business Development Director
  9. `S085` | exp=`other` | got=`not mentioned` | 2026-276 - Montør til aftenhold, Vejen
  10. `S092` | exp=`engineering` | got=`other` | Tool Design Engineer, Grenaa
  11. `S131` | exp=`engineering` | got=`not mentioned` | Power Electronics Lead Engineer - R&D
  12. `S144` | exp=`engineering` | got=`other` | Business Analyst, Growth & Transformation (Counter-Drone & Integrated Protection), Soeborg
  13. `S146` | exp=`not mentioned` | got=`engineering` | Director, Radar & Security Projects, Lystrup
  14. `S154` | exp=`other` | got=`not mentioned` | Management Assistant, IPD, Research & Development, Lystrup

---

## 5. Findings: Schneider Electric, Novo Nordisk, Weibel & Missing Cities

- **Schneider Electric (`careers.se.com`):** Single polite request from the Owner's PC returned **`HTTP 403`** (`383` B, `text/html`, `0.64s`). No retry; stays red and is not moved to the local collector.
- **Novo Nordisk (`bin/nncorp/careersearch`):** Live API returned `HTTP 200` (`161,678` B) with **`totalMatches = 207`, `jobs_len = 207`, `uniq_ids = 207`, `countries = ['Denmark']`** — all Danish postings arrive in one answer with zero duplicates and zero truncation. The growth from `86` (10 Dec) to `213` open (26 Dec) reflects real mid-December hiring waves (`+30, +67, +45, +39, +14` openings across 13–26 Dec) plus the 2-missed-snapshots closing lag (`6` postings pending closure).
- **Weibel (`big_drop` on 23 Dec — CORRECTED 27 Dec 2026):** The HR-Manager RSS feed defaults to `take=25` postings sorted by title. On 23 Dec the feed returned exactly 25 items ending at `"Senior Field Service Engineer – Instrumentation Radar Systems"`. Of the 13 "missing" postings, **11** came after that title alphabetically (cut off by the default 25-item limit, NOT removed), and the other 2 had passed their deadlines. The earlier "real turnover" note was incorrect. Big-drop rule left unchanged; fix adds `take=100` and a `possibly_truncated` guard (see end of report).
- **Postings without a city (26 Dec DB, open non-unsolicited):** `deif` (15), `weibel` (15), `portal-robotic-careers` (12), `kk-wind` (8), `skov` (3), `schneider-kolding` (1), `teton` (1). Added `source.single_site_city` fallback in `collector/readers/rss.py` for HR-Manager single-site companies (`weibel`=`Allerød`, `deif`=`Skive`, `skov`=`Glyngøre`) used only when title and text name no Danish city.

---

## 6. Run Time & Requests vs Budget

- Replay rehearsal across all **36 sources** (`2027-01-01`): `86` requests total (including `30` Ambu, `6` Systematic, `5` Grundfos, `4` GN, `3` Demant, `2` each for LEGO/Microchip/NVIDIA), `~6.7 MB` downloaded — within the Data Contract v5 budget of `60–100` requests, `~15 MB`, and `2–4 min` per live run (under `100 min/month` on GitHub Actions).
- `stack_dictionary_v2.csv`: **`258/258` exact matches (`0` diffs)** across `282` IT/CP postings with text on the 26 Dec DB copy.

---

## 7. Questions & Next Steps for the Owner

1. **Fix `CompanyWatch-Workday` (elevated PowerShell):** Run the 5 lines in Section 2 to change `m collector.local_workday` -> `-m collector.local_workday` and confirm `LastTaskResult == 0`. *(Recommended before the 29 Dec run.)*
2. **Deploy now with `publish_only`:** `gh` CLI is not installed on this PC, so please trigger **Actions → Collect and Publish → Run workflow → `publish_only = true`** on GitHub (makes zero company requests and recomputes `degree` + `posting_stack` on stored texts). *(Recommended: run once now, then let the 29 Dec schedule run normally.)*
3. **`important:` flag on the 4 new companies:** Coloplast, Veo Technologies, Corti, and NVIDIA all start with `important: false`. *(Recommended: review Veo Technologies and Corti for `important: true` in Iteration 2 after January data arrives.)*
4. **Schneider Electric (`HTTP 403`):** Blocked from both GitHub and the Owner's PC. *(Recommended: leave red through freeze and revisit in Iteration 2.)*

---

## Weibel / HR-Manager Truncation Fix (27 Dec 2026)

- **Fix applied (`companies.yaml`, `collector/readers/rss.py`, `collector/engine.py`, `tests/test_weibel_truncation.py`):**
  - Appended `&take=100` to the HR-Manager RSS feed URLs for `weibel`, `deif`, and `skov`.
  - For `vendor == "hr_manager"` only: if `raw_count >= take`, `rss.read()` returns `status="incomplete"`, `error="possibly_truncated"`, and `engine.py` records `incomplete`/`possibly_truncated` without opening or closing anything.
- **Full test suite:** `pytest -q` -> **`108 passed in 42.69s`** (0 failures, 0 skipped).
- **Live-DB-copy verification (`watch_2026-12-26.sqlite` copy):** Replaying the 23 Dec pending snapshot (25 items) plus the 11 alphabetically cut-off Weibel postings (`36` total) returned `complete`, `opened=14`, `closed=1` (1 expired role), **`closed_cutoff_count = 0`** (none of the 11 cut-off postings closed).
- **Zero live requests** were made to HR-Manager or any other company.

### Reader Pagination / Truncation Audit (Point 4 — offline code, fixtures & DB)

| Reader / Vendor | Default page size / limit? | All pages read? | Max `postings_found` in DB | Risk |
| --- | --- | --- | ---: | --- |
| `rss` / `hr_manager` | **Yes — default `25`, max `100` (`take`)** | **Now `take=100` + `possibly_truncated` guard** | Weibel `25`, DEIF `18`, SKOV `6` | **Fixed** (Weibel was hitting 25) |
| `rss` / `teamtailor` | No pagination parameter observed in RSS feed | Single XML feed | WS Audiology `21`, Prevas `6` | Low (all `< 25` in DK) |
| `rss` / `talentsoft` | `offerRss.ashx` single XML feed | Single XML feed | LINAK `18`, KK Wind `10`, FORCE `4` | Low (all `< 25`) |
| `sap_xml` / `successfactors_classic` | Single full XML feed | Single XML feed | Terma `74`, B&O `8` | Low |
| `sap_sitemap` / `successfactors_csb` | Single `sitemap.xml` (up to 50k URLs) | Reads full `<urlset>` | Danfoss `104`, Vestas `77`, Ambu `56`, Demant `33` | Low |
| `workday` / `workday` | Yes (`limit=20` per POST) | Yes — loops `offset += 20` up to `total`, dedupes `externalPath` | LEGO `68`, Radiometer `11`, GN `9`, MCI `7`, Microchip `2` | Low |
| `json_api` / `recruitee` | Single `/api/offers/` response | Returns full list | Trackman `23`, SOUNDBOKS `4` | Low |
| `json_api` / `ashby` | Single job-board JSON response | Returns full list | Teton `22`, Corti `5` (fixture) | Low |
| `json_api` / `lever` | Single `?mode=json` JSON list | Returns full list | Veo `23` (fixture, 27 total) | Low |
| `json_api` / `smartrecruiters` | Yes (`limit=100` in URL) | Single request (`14` << `100`) | BEUMER `14` | Low (no paging loop yet if > 100) |
| `json_api` / `jibe` | Yes (`limit=100` in URL) | Single request (`14` << `100`) | Schneider `14` | Low (currently blocked HTTP 403) |
| `json_api` / `novonordisk_aem` | No cap observed | Single request (`totalMatches == len(jobs) == 207`) | Novo Nordisk `207` | Low |
| `schema_page` / `hitalento` | Single listing HTML page | Single page | Gatehouse `1` | Low |
| `schema_page` / `robotic_careers_html` | Single `/jobs/` HTML page | Single page (all `76` cards on page) | Portal `80` | Low |

