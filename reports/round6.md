# Company Watch Denmark — Round 6 Report (Part 1, Pre-Freeze)

**Date:** 2026-12-10  
**Author:** Carbon (coding agent)  
**For:** Dmytro (the Owner) and Claude  

---

## 1. Part A: Workday from the Owner's PC & HBK/FLSmidth

- **10 Dec scheduled run check:** Inspected `data-state/watch.sqlite` from `Collect and Publish` (`https://github.com/CideSui/company-watch-denmark/actions/runs/48546696093`). All 5 Workday companies (`gn`, `lego`, `maersk-container-industry`, `microchip-herlev`, `radiometer`) received **`HTTP 429` (`blocked`)** on the first request from GitHub's runner.
- **Local Workday collector (`collector/local_workday.py`) & `workday-inbox`:**
  - `python -m collector.local_workday` runs on the Owner's Windows PC, checks `data/workday_local_state.json` (skips if `< 72h` since last fetch unless `--force`), fetches only `reader == "workday"` companies with `PoliteFetcher` and the shared 40-detail-fetch cap, saves `<company_id>_<YYYY-MM-DD>.json`, and force-pushes the single-commit orphan branch `workday-inbox`.
  - `.github/workflows/collect-and-publish.yml` checks out `origin/workday-inbox` into `workday_inbox/` and runs `collector.run --workday-inbox workday_inbox`.
  - `collector/run.py` loads the newest inbox file `<= 3` days old for each Workday company; if missing or stale (`> 3` days), it records `blocked` with `failure_reason = 'no_local_fetch'` (exit code stays `0`, nothing closes).
- **Plain-words Windows Task Scheduler setup instructions (for Dmytro):**
  1. Press **Win + R**, type `taskschd.msc`, press **Enter** to open **Task Scheduler**.
  2. Click **Create Task...** in the right-hand Actions panel.
  3. **General tab:** Name it `CompanyWatch-Workday`, select **Run only when user is logged on** (or **Run whether user is logged on or not**), and check **Run with highest privileges** only if needed (not required for user repo).
  4. **Triggers tab:** Click **New...** -> **Daily** -> set Start time (for example `04:30:00`, before the `05:17 UTC` GitHub Actions run) -> Recur every `1` days -> **OK**.
  5. **Actions tab:** Click **New...** -> Action: **Start a program**:
     - **Program/script:** `C:\Users\coole\.gemini\antigravity\scratch\company-watch-denmark\.venv\Scripts\python.exe`
     - **Add arguments:** `-m collector.local_workday`
     - **Start in:** `C:\Users\coole\.gemini\antigravity\scratch\company-watch-denmark`
  6. **Conditions / Settings tabs:** Uncheck **Start the task only if the computer is on AC power** (if on a laptop), check **Run task as soon as possible after a scheduled start is missed**, then click **OK**.
  7. Ensure `COMPANY_WATCH_CONTACT` is set in your Windows User environment variables (already set on this PC).
  8. **What happens if the PC is off for a few days?** The `collector/local_workday.py` 72-hour guard skips redundant runs when the PC wakes within 3 days, and fetches immediately once `>= 72h` have passed. While the inbox is `> 3` days stale, GitHub Actions marks the 5 Workday companies `blocked (no_local_fetch)` — no postings are closed, and tracking resumes automatically on the next local fetch.
- **A3 (HBK & FLSmidth):**
  - **HBK (`spectris.wd3.myworkdayjobs.com`, `HBK_Careers`):** Returned `2` Danish postings in Virum (`Produktionsingeniør / Procesingeniør / Udstyrsingeniør` and `Calibration Technician`), **`0` IT/CP roles in Denmark**. Kept in `group_c:`.
  - **FLSmidth:** `flsmidth.wd3.myworkdayjobs.com` returned `404` and `flsmidth.com/en-gb/company/careers` has no Workday links. Kept in `group_c:`.

---

## 2. Parts B–D: Priority Order, Important Companies, Dark Theme, & Clearance (`labels-v1.2.0`)

- **Part B (`priority_key` & `important: true`):**
  - Updated `priority_key(posting, *, include_importance=True)` in `collector/publish.py`: `software` now joins `test` and `embedded` in Groups 1 & 3; inside each group, sorts by `important` first -> not `danish='required'` -> role family (`test`, `software`, `embedded`, `cyber-physical`, `hardware`, `other IT`) -> newest -> `uid`. Verified in `tests/test_publish.py::test_priority_key_every_group_boundary_and_tiebreakers`.
  - Updated `companies.yaml` so `important: true` is set on the exact **12** Owner-chosen companies (`ambu`, `novo-nordisk`, `radiometer`, `gn`, `demant`, `ws-audiology`, `trackman`, `teton`, `force-technology`, `universal-robots`, `mir`, `danfoss`) and `important: false` on all others (`terma`, `schneider-kolding`, `linak`, `beumer`, `vestas`, `weibel`, `systematic`, etc.).
- **Part C (Dark grey theme & WCAG AA contrast ratios):**
  - Updated `:root` variables in `site/assets/style.css` (`#1f2124` bg, `#282b30` surface, `#f3f4f6` text, `#b3bac6` muted, `#7cb3ff` links).

| Pair | Foreground | Background | Ratio | WCAG AA (>= 4.5:1) |
| --- | --- | --- | ---: | --- |
| Primary text on bg | `#f3f4f6` | `#1f2124` | **14.66:1** | PASS |
| Primary text on surface | `#f3f4f6` | `#282b30` | **12.91:1** | PASS |
| Muted text on bg | `#b3bac6` | `#1f2124` | **8.27:1** | PASS |
| Muted text on surface | `#b3bac6` | `#282b30` | **7.27:1** | PASS |
| Links on bg | `#7cb3ff` | `#1f2124` | **7.49:1** | PASS |
| Links on surface | `#7cb3ff` | `#282b30` | **6.59:1** | PASS |
| Active button text on link | `#0b1120` | `#7cb3ff` | **8.74:1** | PASS |
| OK pill text on ok-bg | `#6ee7b7` | `#143326` | **9.00:1** | PASS |
| Down/Red text on down-bg | `#fca5a5` | `#3f1d20` | **7.86:1** | PASS |
| Warning/Clearance on warn-bg | `#fdba74` | `#3a2818` | **8.32:1** | PASS |
| Badge text on badge-bg | `#bfdbfe` | `#26314a` | **9.12:1** | PASS |
| Dry-run banner on dryrun-bg | `#93c5fd` | `#1e293b` | **8.11:1** | PASS |

  - **Screenshots:** `reports/round6_main_1280.png`, `reports/round6_main_390.png`, `reports/round6_terma_1280.png`, `reports/round6_terma_390.png`, `reports/round6_robotics_1280.png`.
- **Part D (`labels-v1.2.0` NATO/EU/MISWG residence clearance):**
  - Added general NATO/EU/MISWG residence-period pattern (`resided`/`stayed`/`lived`/`opholdt`/`boet` + `NATO`/`EU`/`MISWG` + years) to `detect_security_clearance` in `collector/labels.py`.
  - **Sample score:** `security_clearance` remains **154/154 (100.0%)** (`tests/test_labels_sample.py`, `9 passed`).
  - **Live `data-state` DB audit (comparing `v1.1.1` vs `v1.2.0`):** **`systematic`** gained **`2`** Copenhagen roles (`systematic:1450144733` *K Data Scientist, NSI 1358*; `systematic:1459811433` *K Data Scientist Senior Data Scientist, Defence Services 1358*); no other companies changed.

---

## 3. Part E: HR-ON, Kamstrup, & `portal-robotic-careers`

- **Kamstrup (`recruit.hr-on.com`):** Checking `https://recruit.hr-on.com/robots.txt` showed **`User-agent: *` / `Disallow: /`**, and `https://www.kamstrup.com/en-en/career/vacancies` returned **`HTTP 429` (`blocked`)**. Respecting `robots.txt` (no new exceptions), `kamstrup` stays out of group A and is recorded in `group_c:`.
- **Odense Robotics portal (`robotic-careers.com`):** `https://robotic-careers.com/robots.txt` **allows all** (`User-agent: * Disallow:`), and `https://robotic-careers.com/` (`127,957` B HTML) embeds structured `<li class="nkt-job">` postings with employer, title, link (`jobpostid`), categories, type, and description.
  - Saved `fixtures/schema_page_portal-robotic-careers_2026-12-10.html` (+ SHA-256).
  - Added `robotic_careers_html` in `collector/readers/schema_page.py`, `source_kind = 'portal'` in `db.py`/`config.py`/`companies.yaml`, `employer_name` & `also_tracked_uid` in `engine.py`, and **`robotics.html` ("Robotics cluster")** in `collector/publish.py` (linked from header, sorted by `priority_key` with `include_importance=False`, `"Also tracked"` badge when matched). Portal postings never count in company figures.

---

## 4. Part F: Candidate & Group C Audit

| Company | Office | Job System / Career URL | Readable? | Postings | Decision |
| --- | --- | --- | --- | ---: | --- |
| `acodyne` | Brøndby Strand | Own site (`acodyne.com`), no ATS | No | — | `group_c` |
| `uxv-technologies` | Ishøj | Own page (`uxvtechnologies.com/company/career/jobsite`), no JSON-LD/ATS | No | — | `group_c` |
| `northcom` | Ishøj | Own WordPress page (`northcom.dk/job/`), no ATS | No | — | `group_c` |
| `cobod` | Copenhagen | Own page (`cobod.com/careers/`), no ATS | No | — | `group_c` |
| `nordic-wing` | Værløse | Own page (`nordic-wing.com/careers/`), no ATS | No | — | `group_c` |
| `onrobot` | Odense | Own page (`onrobot.com/en/careers`), no ATS | No | — | `group_c` |
| `blue-ocean-robotics` | Odense | Own page (`blue-ocean-robotics.com/career`), no ATS | No | — | `group_c` |
| `inwatec` | Odense | Embedded HR-ON `easyXDM` iframe (`recruit.hr-on.com` `Disallow: /`) | No | — | `group_c` |
| `onomondo` (re-check) | Copenhagen | `careers.onomondo.com` DNS/connection failed | No | — | `group_c` |
| `reshape-biotech` (re-check) | Copenhagen | `careers.reshapebiotech.com` DNS/connection failed | No | — | `group_c` |
| `dis-creadis` (re-check) | Stilling | `api.hr-manager.net/JobPortal.svc/dis` returned HTTP 400 | No | — | `group_c` |
| `kamstrup` | Stilling | `recruit.hr-on.com` (`Disallow: /`); `kamstrup.com` HTTP 429 | No | — | `group_c` |
| `hbk` | Virum | Workday (`spectris/HBK_Careers`) | Yes | 2 non-IT (0 IT/CP) | `group_c` |
| `flsmidth` | Valby | Workday `404` / moved off Workday | No | — | `group_c` |

*(All 8 candidates are also listed in the new `candidates:` section in `companies.yaml`.)*

---

## 5. Part G: Weights, Size, Budget, & Tests

- **Page weight:**
  - `index.html`: `73,104` B; `style.css`: `9,007` B; `lang.js`: `1,457` B -> **`83,568` bytes (`81.6 KB`)** (< `300 KB` limit).
  - `robotics.html`: `4,759` B.
- **Database size & yearly projection:** Replay DB with 32 active sources (`31` companies + `1` portal, `667+` postings) = **`3,358,720` bytes (`3.203 MB`)**. Projected 2027 DB size = **`6–18 MB`**, well under the `100 MB` budget.
- **Request budget per run:** ~**`72`** requests on GitHub Actions (26 non-Workday companies + 1 portal) + ~**`10–15`** local Workday requests = ~**`82–87`** requests total (**`< 120`** budget).
- **Tests & CI:** `pytest -q` -> **`93 passed in 33.67s`**; commit `721670a` CI run: `https://github.com/CideSui/company-watch-denmark/actions/runs/48590118123`.

---

## 6. Questions for the Owner

1. **Should we keep `workday-inbox` workflow enabled right away before 1 January?**
   - **Option A (Recommended):** Set up the daily Task Scheduler job (`python -m collector.local_workday`) on your Windows PC now so we get at least 3 complete snapshots across all 32 sources (including the 5 Workday companies) before the 1 January reset.
   - **Option B:** Run `python -m collector.local_workday --force` manually 3 times between now and 30 December, then enable Task Scheduler on 1 January.

2. **For `recruit.hr-on.com` (`kamstrup`, `inwatec`), should we keep respecting its `Disallow: /` in `robots.txt`?**
   - **Option A (Recommended):** Yes — keep `kamstrup` and `inwatec` in `group_c:` as required by the no-new-exceptions rule, and rely on `portal-robotic-careers` (`robotic-careers.com`, which allows crawling) for cluster roles.
   - **Option B:** Grant a manual `robots_exception` for `kamstrup` in Iteration 2 (after the 1 January freeze).

*(Part 2 of `reports/round6.md` will be added after the final December dry-run snapshots on this frozen code.)*
