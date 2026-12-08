# Company Watch Denmark — Round 0 Report

**Date:** 2026-12-08  
**Author:** Carbon (coding agent)  
**For:** Dmytro (the Owner) and Claude  

---

## 1. What was done (mapped to the 8 Round 0 steps)

1. **Repository.** Initialized local Git repository at `C:\Users\coole\.gemini\antigravity\scratch\company-watch-denmark` with the layout from `iteration1_plan.md` (`companies.yaml`, `CHANGELOG.md`, `collector/readers/`, `collector/engine.py`, `collector/labels.py`, `collector/shared/`, `site/`, `data/`, `fixtures/`, `tests/`, `.github/workflows/`). No remote GitHub repository was created yet (waiting on the Owner's confirmation). Only allowed dependencies (`requests`, `PyYAML`, `pytest`) were installed in `.venv`. *Note:* local Windows environment has Python 3.13.5, so all code is written to be strictly Python 3.12-compatible and CI pins Python `"3.12"`.
2. **`companies.yaml` and schema check.** Copied `companies.yaml` byte-for-byte from `company_watch_round0_inputs.zip`. Implemented `collector/shared/config.py` (`load_config`, `ConfigError`, `CompanyConfig`, `ConfigLoadResult`) validating against duplicate IDs, unknown readers, missing required `source` fields per reader, and `robots_exception: true` on any vendor other than `successfactors_classic` and `hr_manager`. Verified `companies.yaml` loads **31 active companies**, skips **1 pending company** (`kamstrup`), and emits **2 Round 1 placeholder warnings**:
   - `bang-olufsen: source.country_field has Round 1 placeholder: TO_CHECK_IN_ROUND_1`
   - `radiometer: source.filter has Round 1 placeholder: Radiometer / Bronshoj, Denmark — exact facet to fix in Round 1`
3. **Fixtures.** Copied all 13 fixture files plus `README.md` and `SHA256SUMS.txt` byte-for-byte into `fixtures/`. Added `tests/test_fixtures.py` verifying all **13 of 13** SHA-256 digests match `fixtures/SHA256SUMS.txt` and no extra data files exist.
4. **Labelled sample.** Copied `labels_sample.csv` byte-for-byte to `tests/labels_sample.csv`. Added `tests/test_labels_sample_join.py` joining every row via `(fixture_file, fixture_key_field, fixture_key)` against its parsed XML/JSON fixture. Result: **154 of 154** rows found.
5. **Shared helpers.** Built fresh, tested modules in `collector/shared/` (since read access to `CideSui/nordic-jobs-pipeline` has not been granted yet):
   - `collector/shared/title_norm.py`: `title_norm(title)` decodes HTML entities, lowercases, strips trailing Danish/English city, region, and country suffixes (including compound suffixes like `Soeborg or Lystrup` and parenthesized cities), replaces punctuation with spaces, and collapses whitespace.
   - `collector/shared/pii.py`: `scrub_pii(text)` removes e-mail addresses and phone numbers (Danish `+45` / `0045` / 8-digit forms and international forms including `on 49 6151 86005-0`) while keeping contact person names, shift hours, dates, URLs, and job IDs intact.
   - `collector/shared/http.py`: `PoliteFetcher` serializes requests per host (1 at a time), enforces >= 2.0 s between requests to the same host, uses a 30.0 s timeout, sets `User-Agent: CompanyWatchDK/0.1 (+<repo URL>; contact: <owner-email-placeholder>)`, retries once on network error or 5xx, and **never retries 403 or 429** (returns `status="blocked"` immediately).
6. **Database schema.** Implemented `collector/shared/db.py` with plain `sqlite3` SQL (no ORM) and `PRAGMA foreign_keys = ON`, defining `companies`, `postings` (`uid = company_id:source_job_id`), `snapshots` (`status` in `complete`, `incomplete`, `blocked`, `error`), `labels`, and `events`. Added `tests/test_db.py` verifying empty database creation, all 5 tables and columns, `uid` and `(company_id, source_job_id)` uniqueness, and check/foreign-key constraints.
7. **`CHANGELOG.md`.** Created `CHANGELOG.md` starting with the dated `2026-12-08 — Round 0 (Setup)` entry.
8. **CI.** Added `.github/workflows/tests.yml` running `pytest -q` on `push` and `pull_request` on Python 3.12 (no scheduled collection yet).

---

## 2. Test summary & measured local footprint

```text
37 passed in 0.71s
```

- **Failures:** None.
- **Network requests during tests:** 0 (HTTP tests use a fake session and clock).
- **Working tree size (excluding `.venv/` and `.git/`):** 3,481,173 bytes (~3.32 MB), of which ~3.26 MB is `fixtures/`.

---

## 3. Files created, with line counts

| File | Size / Lines |
| --- | --- |
| `.github/workflows/tests.yml` | 19 lines |
| `.gitignore` | 6 lines |
| `CHANGELOG.md` | 11 lines |
| `pyproject.toml` | 22 lines |
| `companies.yaml` (copied unchanged) | 79 lines |
| `collector/__init__.py` | 1 line |
| `collector/engine.py` | 1 line |
| `collector/labels.py` | 3 lines |
| `collector/readers/__init__.py` | 1 line |
| `collector/shared/__init__.py` | 22 lines |
| `collector/shared/config.py` | 226 lines |
| `collector/shared/db.py` | 154 lines |
| `collector/shared/http.py` | 203 lines |
| `collector/shared/pii.py` | 69 lines |
| `collector/shared/title_norm.py` | 197 lines |
| `data/.gitkeep` | 0 lines |
| `site/.gitkeep` | 0 lines |
| `fixtures/README.md` (copied unchanged) | 25 lines |
| `fixtures/SHA256SUMS.txt` (copied unchanged) | 13 lines |
| `fixtures/*` (13 raw fixture files, copied unchanged) | 3,421,490 B |
| `tests/labels_sample.csv` (copied unchanged) | 155 lines |
| `tests/test_config.py` | 134 lines |
| `tests/test_db.py` | 159 lines |
| `tests/test_fixtures.py` | 34 lines |
| `tests/test_http.py` | 173 lines |
| `tests/test_labels_sample_join.py` | 79 lines |
| `tests/test_pii.py` | 44 lines |
| `tests/test_title_norm.py` | 49 lines |

---

## 4. Questions and decisions for the Owner (most important first)

### 1. Repository name and visibility
- **Option A (Recommended):** `company-watch-denmark`, **public**. Standard GitHub Actions runners are free and unlimited for public repos, GitHub Pages works out of the box at `<user>.github.io/company-watch-denmark`, and the methodology is transparent.
- **Option B:** `company-watch-dk`, **public**. Shorter slug with the same free Actions/Pages benefits.
- **Option C:** Private repository. Consumes the account's 2,000 free Actions minutes/month quota and limits public GitHub Pages on free plans.

### 2. Where `data/watch.sqlite` is stored across runs
- **Option A (Recommended):** **Dedicated orphan branch (`data-state`, force-updated to 1 commit) or a rolling GitHub Release asset (`latest-db`)**. Keeps `main` git history tiny (< 5 MB forever) instead of accumulating binary SQLite diffs 10 times/month, never expires after 90 days like Actions artifacts/caches, and stays well under the 100 MB repo budget.
- **Option B:** **Committed directly to `main` (`data/watch.sqlite`)**. Simplest workflow (one `git commit` per 3-day run), but binary SQLite diffs on `main` grow `.git/` history faster than the raw 5–15 MB/year database size and would eventually need history squashing to stay under 100 MB.
- **Option C:** **GitHub Actions artifact**. Keeps git clean, but artifacts expire (max 90 days) and add API download/upload complexity if runs are paused.

### 3. Contact e-mail for the `User-Agent` header
- **Option A (Recommended):** A dedicated project/alias e-mail injected at runtime via a GitHub Actions variable/secret (`COMPANY_WATCH_CONTACT`), keeping personal mail separate and avoiding any e-mail address in source code.
- **Option B:** Your primary e-mail injected via GitHub Actions variable/secret (`COMPANY_WATCH_CONTACT`).
- **Option C:** GitHub repository URL only (no e-mail). Not recommended because the SAP classic and HR-Manager `robots.txt` exceptions specifically require a contact address in `User-Agent`.

### 4. Read access to the main pipeline repo (`CideSui/nordic-jobs-pipeline`)
- **Option A (Recommended if 1-to-1 parity with Tech Tide is desired):** Grant read access before Round 2/3 so Carbon can align repost dedup, PII edge cases, and the job-title classifier with the main pipeline and record the exact source commit.
- **Option B:** Keep Company Watch standalone and refine `title_norm`, `scrub_pii`, and Round 3 label rules directly against Data Contract v2 and `tests/labels_sample.csv`.

---

## 5. Anything in the contract or plan that looks wrong or unclear

1. **`danish` value when an ad has no text:** `data_contract_v2.md` specifies `no text`, whereas `tests/labels_sample.csv` (14 rows, e.g. `S087`, `S006`, `S010`) and the inputs `README.md` use `not stated (no text)`. (`db.py` currently accepts both so neither breaks.)
2. **`level` value for unsolicited applications:** `data_contract_v2.md` lists `student, intern, graduate, junior, mid, senior, lead`, while `tests/labels_sample.csv` (`S028`, `S076`, `S153`) and the inputs `README.md` use `n/a`. (`db.py` currently allows `'n/a'`.)
3. **`companies.yaml` vs. Company record table in `data_contract_v2.md`:** `brand_filter` is nested inside `source` in `companies.yaml` (`universal-robots`, `mir`) rather than top-level; `group`, `evidence_date`, and `tracking_started` are omitted in `companies.yaml`; and `vendor` uses snake_case (`successfactors_classic`, `successfactors_csb`, `hr_manager`, `hitalento`). Confirm `companies.yaml` is canonical and `config.py` defaults `group` to `'A'`.
4. **Same-host politeness interval:** `carbon_round0_prompt.md` specifies **>= 2 s** between requests to the same host, whereas `data_contract_v2.md` and `iteration1_plan.md` Round 1 mention **1 request per second**. `PoliteFetcher` currently defaults to `2.0` s.
5. **Non-Danish postings in `tests/labels_sample.csv`:** `S105` (`Area Sales Manager, Japan`) and `S125` (`Service Engineer Japan`) from SKOV (`rss_hrmanager_skov.xml`) are roles in Japan (`note: "role in Japan: feed has no location field"`). Confirm Round 3 label evaluation scores all 154 rows as-is, while Round 1's HR-Manager Denmark filter excludes non-Danish roles from collection.
6. **Company page fields in `wireframe_v2_company` vs. `companies.yaml`:** The company page wireframe shows a sector subtitle (`Defence and aerospace`), a `"<Company> careers page ↗"` link, and a clearance summary banner, whereas `companies.yaml` has no `sector` field and only 3 of 31 companies have `evidence_url`. Clarify before Round 4 whether `sector` / `careers_url` should be added to `companies.yaml` or omitted on the page.
7. **Snapshot failure statuses (`incomplete` / `blocked` / `error`):** Confirm that `blocked` and `error` behave identically to `incomplete` for the "never close postings" rule and count toward the "3 incomplete snapshots in a row turn the company red" threshold.
