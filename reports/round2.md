# Company Watch Denmark — Round 2 Report

**Date:** 2026-12-09  
**Author:** Carbon (coding agent)  
**For:** Dmytro (the Owner) and Claude  

---

## 1. Carry-over items A1–A6

- **A1 (GitHub repo & CI):**
  - Repository: `https://github.com/CideSui/company-watch-denmark`
  - **Green CI run:** `https://github.com/CideSui/company-watch-denmark/actions/runs/48174941352` (`Tests` on `ubuntu-latest`, Python 3.12, commit `b0e100a`, `68 passed`).
  - *Note on earlier `20232b6` failure:* Windows Git's `core.autocrlf=true` converted `\r\n` → `\n` in 7 XML/HTML fixture blobs when first committed. Added `.gitattributes` (`fixtures/** -text`, `tests/labels_sample.csv -text`) and re-indexed `fixtures/` with 0 blob mismatches.
- **A2 (Novo Nordisk):**
  - Moved `novo-nordisk` from group A to `pending:` in `companies.yaml` with note `"career2 feed is the US entity only (8 Dec 2026)"` (active group A = **30**; pending = **2**).
  - Investigated in **5 requests total** (strictly within cap):
    1. `GET https://www.novonordisk.com/robots.txt` (`200`, 48 B) — allowed (only `Sitemap: https://www.novonordisk.com/sitemap.xml`, no `Disallow`).
    2. `GET https://www.novonordisk.com/careers/find-a-job.html` (`200`, 99,281 B) — Adobe Experience Manager (AEM) page linking to `careersearch_copy.nocache.html` and `career-search-results.html`.
    3. `GET .../careersearch_copy.nocache.html/nncorp/components/careers/careersearch` (`200`, 45,728 B).
    4. `GET .../career-search-results.html?countries=Denmark` (`200`, 57,896 B) — references `careersearchresults/clientlibs...min.js`.
    5. `GET https://www.novonordisk.com/etc.clientlibs/nncorp/components/careers/careersearchresults/clientlibs.lc-33fb173b86fce5519671e0c69fa62ab6-lc.min.js` (`200`, 82,719 B) — reveals the AEM JSON endpoint:
       `GET https://www.novonordisk.com/bin/nncorp/careersearch?checkuser=true&keyword=&category=&country=Denmark&locale=en` (plus `/bin/nncorp/careercontent?content=jobCountDictionary&locale=en`).
  - Stopped at the 5-request cap; not directly readable by any of the 6 existing readers without adding a `novonordisk_aem` vendor adapter to `json_api`. Kept in `pending:`.
- **A3 (Kamstrup):** Untouched in `pending:`.
- **A4 (`text_pending` & 40 detail-fetch cap):**
  - Added `postings.text_pending` (`INTEGER NOT NULL DEFAULT 0 CHECK (text_pending IN (0, 1))`) in `collector/shared/db.py` and recorded it in `CHANGELOG.md`.
  - `collector/run.py` caps detail fetches at **40 per run**, skips postings that already have stored `text`, and prioritizes existing `open` rows with `text_pending = 1` oldest-first (`first_seen ASC, uid ASC`).
- **A5 & A6:** Kept no-location HR-Manager postings as-is; Microchip and Maersk Denmark-prefix fix stays in `collector/readers/workday.py`.

---

## 2. What was built in B1–B4 & contract interpretations

- **`collector/engine.py`:**
  - Deterministic injected `snapshot_date` (`YYYY-MM-DD`, never reads wall-clock `date.today()`), executed inside **one atomic transaction per company** (`with conn:`).
  - **B1 Snapshot statuses:** `complete`, `incomplete` (`sudden_zero` when `O > 0` and `F == 0`; `big_drop` when `O > 0` and `missing > O / 2`), `blocked` (HTTP 403, 429, or bot-check HTML detected by `is_bot_check_response` in `collector/shared/http.py` with zero retries), `error` (HTTP/network error or `FormatChangeError` naming the missing field).
  - **Cross-run confirmation:** Unconfirmed `sudden_zero` / `big_drop` snapshots serialize incoming postings in `snapshots.pending_postings_json`. If the next snapshot confirms the drop, the prior snapshot is re-classified to `complete` and applied first, so missing postings close with `closed_date` = the first snapshot's date. If not confirmed, `pending_postings_json` is cleared and the prior snapshot stays `incomplete`.
  - **B2 Events:** `initial` (sets `companies.tracking_started`), `opened`, `closed` (only after `missing_streak >= 2` across consecutive `complete` snapshots; `incomplete`/`error`/`blocked` neither close nor reset `missing_streak`), `reopened` (reappearing `<= 30` days after `closed_date`), `> 30` days reopening as a new `opened` event with new `first_seen` while preserving the old `closed` event (recorded in `CHANGELOG.md`), `repost` (`< 30` days, `repost_of is NULL` originals only, most-recent tie-break), `unsolicited` (never opens/closes/counts), and in-place field updates (`title`, `url`, `city`, `last_seen`, `text`) with no event.
  - **B3 Health:** `companies.health_status` turns `'red'` after 3 trailing non-complete snapshots and clears to `'ok'` on 1 `complete` snapshot.
- **`collector/run.py`:** `python -m collector.run --date YYYY-MM-DD [--replay DIR] [--db PATH]` with `ReplayFetcher` for zero-network offline replay, global 40-detail-fetch cap, summary sorted with failed/`red` companies first, exit code `1` if any company had `status == "error"` and `0` otherwise.
- **Contract interpretations:**
  1. `snapshots.pending_postings_json` stores unconfirmed anomaly payloads so `sudden_zero` / `big_drop` confirmation works cleanly across separate `collector.run` invocations.
  2. `closed_date` and `events.event_date` on `closed` events both use the date of the 1st of the 2 consecutive `complete` misses (`prev_complete_date`).
  3. Temporary unsolicited title check uses `\buopfordret\b` (in addition to `unsolicited application`, `open application`, `spontaneous application`) to catch Terma's `"Uopfordret, Faglært arbejde..."` (`S028`, `S153`).
  4. Bot-check HTML pages (even with HTTP 200) are classified as `blocked` and exit `0`.

---

## 3. Test summary & rule test list

```text
68 passed in 6.55s
```

Rule, replay, and invariant tests in `tests/test_engine.py` and `tests/test_replay_integration.py`:
- `test_initial_then_opened_and_same_uid_update`
- `test_closed_only_after_two_complete_misses_and_incomplete_between`
- `test_reopened_at_29_days_vs_new_opening_at_31_days`
- `test_repost_within_30_days_vs_older`
- `test_unsolicited_never_counts`
- `test_sudden_zero_confirmed_and_not_confirmed`
- `test_big_drop_confirmed_and_not_confirmed`
- `test_blocked_format_change_and_red_after_three_failures`
- `test_run_exit_codes_and_detail_cap_40_oldest_first`
- `test_invariant_no_event_from_non_complete_snapshot`
- `test_replay_two_snapshots_dec4_to_dec8_no_closures`
- `test_replay_full_30_company_watchlist`

---

## 4. Replay integration numbers (`2026-12-04 -> 2026-12-08`)

Run across the 7 non-`robots_exception` companies that have both `2026-12-04` and `2026-12-08` primary fixtures (Terma and SKOV were not re-fetched on 8 Dec to strictly honor the 1-request-per-3-days rule on `robots_exception` hosts; their Round 1 live counts were Terma `75 -> 72`, SKOV `6 -> 6`):

| Company | 4 Dec (`initial`) | 8 Dec found | Opened | Repost | `missing_streak = 1` | Closed |
| --- | --- | --- | --- | --- | --- | --- |
| `ambu` | 51 | 50 | 1 | 1 | 3 | 0 |
| `ws-audiology` | 17 | 19 | 2 | 0 | 0 | 0 |
| `force-technology` | 3 | 3 | 0 | 0 | 0 | 0 |
| `soundboks` | 4 | 4 | 0 | 0 | 0 | 0 |
| `teton` | 18 | 18 | 0 | 0 | 0 | 0 |
| `beumer` | 13 regular (14 raw) | 14 | 0 | 0 | 0 | 0 |
| `schneider-kolding` | 13 | 13 | 1 | 0 | 1 | 0 |

All `2026-12-04` rows were marked `is_initial = 1` (`opened = 0`), and `2026-12-08` produced **0 closures** across all 7 companies.

---

## 5. Measurements (B6)

- **2-snapshot replay DB size (7 companies, 14 snapshots):** **532,480 bytes (520.0 KB)**; runtime: **0.619 s**.
- **Full 30-company replay DB size (1 snapshot, 598 postings, 224 with ad text):** **1,736,704 bytes (1,696.0 KB / 1.66 MB)**; runtime: **1.696 s**.
- **Projected yearly DB size:** ~122 runs/year × 30 companies ≈ 3,660 snapshot rows (~0.7 MB) + ~600 initial + ~2,000 new postings/year (~2.9 KB/posting avg ≈ 7.5 MB) + events/indexes = **~8–12 MB/year**, well under the **100 MB** budget.

---

## 6. Questions for the Owner

1. **Novo Nordisk AEM JSON endpoint (`www.novonordisk.com/bin/nncorp/careersearch`):**
   - **Option A (Recommended):** Probe `https://www.novonordisk.com/bin/nncorp/careersearch?checkuser=true&keyword=&category=&country=Denmark&locale=en` once in Round 3 (allowed by `robots.txt`), save it as a dated fixture, and if it returns clean Danish postings, add a `novonordisk_aem` vendor entry to `collector/readers/json_api.py`.
   - **Option B:** Keep `novo-nordisk` in `pending:` until the January review.
2. **`events.event_date` on `closed` events:**
   - **Option A (Recommended):** Keep `events.event_date = closed_date` (date of the 1st of the 2 consecutive complete misses, matching `postings.closed_date`).
   - **Option B:** Record the confirmation snapshot date in `events.event_date` while keeping the 1st-miss date in `postings.closed_date`.
