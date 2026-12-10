# Round 6 Fixes (Pre-Freeze) Report

- **Date:** 2026-12-10
- **Repository:** https://github.com/CideSui/company-watch-denmark (`main`)
- **Code Commit:** `3c90f35` (`Round 6 fixes: full robotic-careers /jobs/ portal (76) and 390px header/subtitle wrapping`)
- **CI Run (`Tests`):** [48618400029](https://github.com/CideSui/company-watch-denmark/actions/runs/48618400029) — `completed` / `success`
- **Local Test Suite:** `pytest -q` -> **`93 passed`** (`23.05s`, 0 failures, 0 skipped)

---

## Fix 1 — Full `robotic-careers.com` Portal List

The front page of `robotic-careers.com` only lists 4 featured `<li class="nkt-job">` cards, whereas the dedicated `/jobs/` page contains the full portal listing on a single HTML page (no server pagination).

- **Live HTTP verification (2 requests):**
  - `GET https://robotic-careers.com/wp-json/` -> `401` (`79` bytes; WP REST restricted).
  - `GET https://robotic-careers.com/jobs/` -> `200` (`243,229` bytes; `76` `<li class="nkt-job">` items).
- **Updated configuration & fixture:**
  - `companies.yaml`: updated `portal-robotic-careers` `source.listing` and `careers_url` to `https://robotic-careers.com/jobs/`.
  - `fixtures/schema_page_portal-robotic-careers_jobs_2026-12-10.html`: saved full dated fixture (SHA-256 `9033256aef6d0a16d167549425736a49ba45d148e42f8f116dfe1ba39c4d1284`, recorded in `fixtures/SHA256SUMS.txt`).
  - `tests/test_readers_fixtures.py`: updated `test_portal_robotic_careers_html_fixture` to assert `len(postings) == expected_on_page == 76`.
- **Portal counts (from `/jobs/` fixture):**
  - **Total postings on page:** `76` (`76` unique IDs; `72` non-unsolicited `open` in replay, `4` unsolicited filtered)
  - **IT/CP:** `23`
  - **Entry-level:** `7`
  - **With description (`text` non-empty):** `70` (`6` without)

---

## Fix 2 — 390 px Mobile Header & Subtitle Wrapping

Added mobile layout rules under `@media (max-width: 600px)` in `site/assets/style.css`:
- `html, body { max-width: 100%; overflow-x: hidden; }`
- `.wrap, header, section, .card { max-width: 100%; }`
- `.subtitle, .sec-note { overflow-wrap: break-word; }`
- `.meta-bar { gap: var(--space-2) 10px; }`
- `.sec-head { flex-direction: column; align-items: flex-start; gap: 2px; }`

Headers, status pills, language toggle, section subtitles, and 4-line posting rows wrap cleanly within 390 px with zero right-edge overflow.

- **390 px Screenshots:**
  - Main page: [round6_fixes_main_390.png](round6_fixes_main_390.png)
  - Robotics cluster page: [round6_fixes_robotics_390.png](round6_fixes_robotics_390.png)
- **Measured demo page weights (`companies_count=31`, `open_count=655`, `entry_count=83`):**
  - `index.html`: `73,104` B
  - `style.css`: `9,285` B
  - `lang.js`: `1,457` B
  - **Main bundle total:** `83,846` B (`81.9 KB`)
  - `robotics.html`: `22,275` B

---

## Owner Decisions Acknowledged

- **Workday (Option A):** Owner sets up Windows Task Scheduler to run `python -m collector.local_workday` and runs `--force` once.
  - **Recommended Task Scheduler setting:** **"Run only when user is logged on"** so Git can use the saved Windows/GitHub credential session when pushing to `workday-inbox`.
  - **How to verify it worked:** Check the `workday-inbox` branch on GitHub (`https://github.com/CideSui/company-watch-denmark/tree/workday-inbox`) for today's pushed Workday snapshot files.
- **HR-ON `robots.txt` (Option A):** Respect `Disallow: /`; Kamstrup and Inwatec remain in `group_c:`.

---

## Code Freeze

Both Round 6 pre-freeze fixes are implemented, tested locally (`93 passed`), verified green on GitHub Actions (`Tests` run `48618400029`), and pushed to `origin/main`.
