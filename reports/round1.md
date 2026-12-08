# Company Watch Denmark — Round 1 Report

**Date:** 2026-12-08  
**Author:** Carbon (coding agent)  
**For:** Dmytro (the Owner) and Claude  

---

## 1. Decisions A1–A4 done

- **A1 (Repository):**
  - Committed Round 0 locally on `main` at commit `85cbe31ffa3e3a5f6682dd0bb5e5589be81d944d`.
  - Configured remote `origin` -> `https://github.com/CideSui/company-watch-denmark.git`.
  - **Note:** `gh` CLI is not installed and `https://github.com/CideSui/company-watch-denmark.git` does not exist yet on GitHub (`git ls-remote` returned `Repository not found`). Please create the empty public repo `CideSui/company-watch-denmark` on GitHub so we can push `main`.
- **A2 (Database storage):** Updated `.gitignore` to ignore `data/` completely and untracked `data/.gitkeep` from `main`. The `data-state` orphan branch will be built in Round 5.
- **A3 (`COMPANY_WATCH_CONTACT`):** Updated `collector/shared/http.py` (`PoliteFetcher`) to require `COMPANY_WATCH_CONTACT` from the environment (defaulting `DEFAULT_REPO_URL` to `https://github.com/CideSui/company-watch-denmark`) and raise `MissingContactError` before making any HTTP request if missing. Verified `COMPANY_WATCH_CONTACT` is set in your environment and never printed or committed anywhere.
- **A4 (`CideSui/nordic-jobs-pipeline`):** Cloned read-only into scratch at commit `86404bc3017a27a9545a790e1f3a453c7449d999` (never modified). See Section 2 for the comparison.

---

## 2. Pipeline comparison (`CideSui/nordic-jobs-pipeline` @ `86404bc3017a27a9545a790e1f3a453c7449d999`)

| Component | Decision | What was kept / merged / dropped & contract conflicts |
| --- | --- | --- |
| `title_norm` (`JobClassifier.normalizeTitle`) | **Merged** | Kept Round 0's HTML entity decoding and Danish/English trailing city-suffix stripping (required by Data Contract v2; `nordic-jobs-pipeline` did not strip cities). Merged `GENDER_SUFFIX_PATTERN` (`(m/f/d)`, `(alle køn)`, etc.) and preservation of `+`/`#` in `C++`/`C#`. |
| `title_classifier` (`JobClassifier` + `title_rules_v1.json` `title-v1.3.0`) | **Merged** | Tested raw `title_rules_v1.json` against `tests/labels_sample.csv`: it missed 36 of 67 IT/CP roles (mostly `cyber-physical`, `hardware`, `test`, and `other IT` roles like `Systems Engineer`, `Test Engineer`, `Electrical Design Engineer`, `Platform Architect`) and matched 1 non-IT role (`NC-Programmør`). Merged `title_rules_v1.json` exclusions + IT/CP terms with Data Contract v2's 6 IT/CP role families and Danish manufacturing exclusions into `collector/shared/title_classifier.py` (`is_it_cp_title`). |
| `repost` (`RepostDeduplicator.java`) | **Merged (Contract wins)** | **Conflict:** `RepostDeduplicator` used `<= 30 * 86,400 s` from `published_at` / `first_seen_at` (including Swedish/Norwegian org-number keys). Data Contract v2 rule 5 wins: `collector/shared/repost.py` keys on `company_id + title_norm` and checks whether a counted posting (`repost_of is None`) is `open` or closed `< 30` days before `snapshot_date`. |
| `pii` (`PiiScrubber.java`) | **Kept Round 0 + small merge** | **Conflict:** `PiiScrubber.redactContactLines` deletes entire lines containing `"contact person"` / `"har du spørgsmål"` (removing contact names). Data Contract v2 requires contact names to stay, so `redactContactLines` was dropped. Merged support for parenthesized country codes like `(+45) 21 26 95 16` into `collector/shared/pii.py`. |

---

## 3. Fixture results (offline, C2)

| Fixture | Raw count | Danish count | Expected count | Notes |
| --- | --- | --- | --- | --- |
| `sap_xml_terma.xml` | 102 | 75 | 102 / 75 | Exact match |
| `sap_sitemap_ambu.xml` | 157 | 51 | 157 / 51 (Ballerup) | Exact match; `sap_page_ambu.html` yields full ad text |
| `workday_list_lego.json` | 20 (total 342) | 7 | 20 list | 7 Billund items (6 with DK/empty `locationsText`, plus 1 dual-location `Lead Software Engineer` in Billund with `locationsText="United Kingdom"`). `workday_job_lego.json` parses `"Software Engineer (C++/BLE/Native)"`, `0000040330`, `Denmark`, with full text |
| `rss_teamtailor_wsa.xml` | 62 | 17 | 62 / 17 | Exact match |
| `rss_talentsoft_force.xml` | 3 | 3 | 3 / 3 | Exact match |
| `rss_hrmanager_skov.xml` | 8 | 6 | 8 / 6 | Exact match (`S105` and `S125` in Japan dropped; 2 no-location postings kept with empty `city` + warning) |
| `json_recruitee_soundboks.json` | 4 | 4 | 4 / 4 | Exact match |
| `json_ashby_teton.json` | 39 | 18 | 39 / 18 | Exact match |
| `json_smartrecruiters_beumer.json` | 14 | 14 | 14 / 14 | Exact match |
| `json_jibe_schneider.json` | 18 | 13 | 18 / 13 | Exact match; URLs built as `https://careers.se.com/jobs/{req_id}` |
| `schemaorg_page_gatehouse.html` | 1 | 1 | 1 / 1 | Exact match (`Nørresundby`, `datePosted` empty -> `None`) |

- **Sample join after Denmark filter:** **152 of 152** non-Japan rows in `tests/labels_sample.csv` appear in their reader's Danish output, and **`S105` & `S125` do NOT appear** in SKOV's output.

---

## 4. Live run (`python -m collector.live_check`, C5)

All **31 of 31** companies returned HTTP 200 (`status=complete`) within the 100-request budget (**60 requests**, **9.10 MB**, **94.66 s**). Detail fetches were capped at **2 per company** (C3).

| Company | Reader | HTTP | Status | Raw | DK | Req | Bytes | Sec | Detail (done/needed) | Warnings |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `terma` | `sap_xml` | 200 | complete | 100 | 72 | 1 | 1,769,878 | 1.24 | 0/0 | 0 |
| `novo-nordisk` | `sap_xml` | 200 | complete | 124 | 0 | 1 | 2,076,726 | 1.70 | 0/0 | 0 |
| `bang-olufsen` | `sap_xml` | 200 | complete | 3 | 2 | 1 | 25,395 | 0.51 | 0/0 | 0 |
| `ambu` | `sap_sitemap` | 200 | complete | 157 | 50 | 3 | 259,582 | 5.06 | 2/29 | 0 |
| `grundfos` | `sap_sitemap` | 200 | complete | 305 | 24 | 3 | 346,428 | 5.20 | 2/4 | 0 |
| `demant` | `sap_sitemap` | 200 | complete | 320 | 18 | 3 | 242,643 | 4.78 | 2/2 | 0 |
| `systematic` | `sap_sitemap` | 200 | complete | 57 | 33 | 3 | 232,262 | 4.86 | 2/14 | 0 |
| `vestas` | `sap_sitemap` | 200 | complete | 972 | 75 | 3 | 803,892 | 5.05 | 2/4 | 0 |
| `danfoss` | `sap_sitemap` | 200 | complete | 729 | 80 | 3 | 502,077 | 4.99 | 2/15 | 0 |
| `universal-robots` | `sap_sitemap` | 200 | complete | 40 | 8 | 1 | 131,786 | 1.09 | 0/0 | 0 |
| `mir` | `sap_sitemap` | 200 | complete | 1 | 1 | 1 | 90,045 | 2.58 | 1/1 | 0 |
| `everllence` | `sap_sitemap` | 200 | complete | 106 | 11 | 2 | 89,530 | 2.74 | 1/1 | 0 |
| `lego` | `workday` | 200 | complete | 71 | 71 | 7 | 67,334 | 15.16 | 2/6 | 0 |
| `gn` | `workday` | 200 | complete | 25 | 25 | 5 | 29,885 | 10.70 | 2/2 | 0 |
| `radiometer` | `workday` | 200 | complete | 11 | 10 | 3 | 18,550 | 6.24 | 2/3 | 0 |
| `microchip-herlev` | `workday` | 200 | complete | 2 | 0* | 2 | 37,718 | 3.75 | 0/0 | 0 |
| `maersk-container-industry` | `workday` | 200 | complete | 13 | 0* | 1 | 4,202 | 0.62 | 0/0 | 0 |
| `ws-audiology` | `rss` | 200 | complete | 64 | 19 | 1 | 416,288 | 0.61 | 0/0 | 0 |
| `prevas` | `rss` | 200 | complete | 53 | 5 | 1 | 361,759 | 0.73 | 0/0 | 0 |
| `linak` | `rss` | 200 | complete | 18 | 18 | 1 | 46,375 | 1.23 | 0/0 | 0 |
| `kk-wind` | `rss` | 200 | complete | 9 | 9 | 1 | 19,298 | 0.58 | 0/0 | 0 |
| `force-technology` | `rss` | 200 | complete | 3 | 3 | 1 | 8,029 | 0.63 | 0/0 | 0 |
| `weibel` | `rss` | 200 | complete | 17 | 17 | 1 | 101,037 | 1.26 | 0/0 | 8 |
| `deif` | `rss` | 200 | complete | 13 | 13 | 1 | 100,541 | 1.97 | 0/0 | 6 |
| `skov` | `rss` | 200 | complete | 8 | 6 | 1 | 54,147 | 2.18 | 0/0 | 2 |
| `trackman` | `json_api` | 200 | complete | 38 | 20 | 1 | 774,500 | 0.45 | 0/0 | 0 |
| `soundboks` | `json_api` | 200 | complete | 4 | 4 | 1 | 64,805 | 0.34 | 0/0 | 0 |
| `teton` | `json_api` | 200 | complete | 33 | 18 | 1 | 407,654 | 0.40 | 0/0 | 0 |
| `beumer` | `json_api` | 200 | complete | 14 | 14 | 3 | 30,209 | 4.58 | 2/8 | 0 |
| `schneider-kolding` | `json_api` | 200 | complete | 18 | 13 | 1 | 362,696 | 0.76 | 0/0 | 0 |
| `gatehouse` | `schema_page` | 200 | complete | 1 | 1 | 2 | 62,378 | 2.65 | 0/0 | 0 |

- **Totals:** **31 companies**, **60 requests**, **9,537,649 bytes (9.10 MB)**, **94.66 s**, **20 new dated fixtures** (`*-2026-12-08.*`) saved and added to `fixtures/SHA256SUMS.txt`.
- **Failed companies:** **0**.
- **Estimated detail fetches in a full cold run:** **89 detail fetches** (22 already performed in this run; 67 remaining across `ambu`, `grundfos`, `systematic`, `vestas`, `danfoss`, `lego`, `radiometer`, `beumer`). A full cold run would take ~127 requests (~3–4 min), while steady-state 3-day runs in Round 2+ only need detail fetches for **newly opened `uid`s** (typically ~65–75 requests total).
- **Post-run local fixture findings:**
  - `novo-nordisk`: `filter7` in all 124 XML `<Job>` elements returned `"United States"` (no Danish jobs in the `career2` XML feed).
  - `*microchip-herlev` & `maersk-container-industry`: during the live run, `dk=0` occurred because their `locationsText` values (`"Denmark - Herlev"`, `"Denmark, Tinglev, 6360"`) had a `"Denmark"` prefix rather than an exact `"Denmark"` match. Fixed in `collector/readers/workday.py` right after inspecting the saved fixtures and verified offline (`2` Danish jobs for Microchip, `8` matching Denmark/Tinglev for Maersk).

---

## 5. Placeholders filled (C4) and Kamstrup result (C6)

- **Bang & Olufsen (`bang-olufsen`):** Live XML feed (`sap_xml_bang-olufsen_2026-12-08.xml`, 3 jobs) uses `filter4` (`label = "Job Post Country"`, `value = "Denmark"`). Set `source.country_field: filter4` in `companies.yaml`.
- **Radiometer (`radiometer`):** Danaher Workday (`DanaherJobs`, 1,502 total) uses `CF_CDSE_REC_JOB_Req_OpCo_Extended` (`d6411cefd940108668b0e0d3a44aa0b2` = Radiometer, 68 jobs) and `locationCountry` (`49ab063f422741e2aef271de00efeac8` = Denmark, 11 jobs). Set `source.filter` in `companies.yaml` to this exact facet mapping.
- **Kamstrup (`pending:`):** `GET https://recruit.hr-on.com/api/jobs/kamstrup?filter=Ledigestillinger-DK` returned **HTTP 200** (`149,084 bytes`, `1.29 s`), but the response did not match a standard JSON list (`jobs=None`, likely HTML rather than JSON). Kept under `pending:` as instructed.

---

## 6. Test summary

```text
54 passed in 2.01s
```

---

## 7. Questions for the Owner

1. **Create `CideSui/company-watch-denmark` on GitHub:**
   - **Option A (Recommended):** Create the empty **public** repo `CideSui/company-watch-denmark` on GitHub and grant push access (or push locally from `main`).
   - **Option B:** Create it under a different name and update `origin` + `DEFAULT_REPO_URL` in `collector/shared/http.py`.
2. **Novo Nordisk (`sap_xml`) returning 124 US-only jobs:**
   - **Option A (Recommended):** Keep `novo-nordisk` as-is in Round 1 and inspect/check in Round 2 whether Novo Nordisk's `career2` XML feed caps at ~124 US jobs or requires a different career endpoint/sitemap.
   - **Option B:** Move `novo-nordisk` to `pending:` until its Danish job endpoint is verified.
3. **Kamstrup (HR-ON) returned HTTP 200 with 149 KB non-JSON:**
   - **Option A (Recommended):** Leave `kamstrup` in `pending:` for now and inspect its HTML/API endpoint in Round 5 only if time permits.
   - **Option B:** Drop `kamstrup` from `companies.yaml` for v1.
