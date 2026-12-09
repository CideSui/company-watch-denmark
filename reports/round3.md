# Company Watch Denmark — Round 3 Report

**Date:** 2026-12-09  
**Author:** Carbon (coding agent)  
**For:** Dmytro (the Owner) and Claude  

---

## 1. Decisions A1–A3

- **A1 (Novo Nordisk — single live request):**
  - Called `GET https://www.novonordisk.com/bin/nncorp/careersearch?checkuser=true&keyword=&category=&country=Denmark&locale=en` once (`Accept: application/json`).
  - **Result:** HTTP `200`, `60` bytes, `0.501` s, payload: `{"data": false, "status": 200, "message": "success"}`.
  - **Decision:** Because `checkuser=true` returned `data: false` with no job list, IDs, titles, or links (and only 1 live request was permitted in Round 3), `novo-nordisk` remains in `pending:` in `companies.yaml` (30 active group-A companies, 2 pending: `kamstrup`, `novo-nordisk`), and no `novonordisk_aem` adapter was added.
- **A2 (`events.event_date` on `closed`):**
  - Confirmed **Option A** (`closed` `event_date` = `closed_date` = date of the 1st of 2 consecutive complete misses), already implemented in `collector/engine.py` in Round 2. Recorded in `CHANGELOG.md`.
- **A3 (`big_drop` threshold on small companies):**
  - Updated `collector/engine.py` (both initial check and post-confirmation check) so `big_drop` requires **more than half AND at least 4 postings missing**:
    `is_big_drop = o_count > 0 and f_count > 0 and (missing_count * 2 > o_count and missing_count >= 4)`
    (`is_sudden_zero` remains `o_count > 0 and f_count == 0`).
  - Updated `test_big_drop_confirmed_and_not_confirmed` in `tests/test_engine.py` (6 -> 1, 5 missing) and added `test_small_company_two_of_three_missing_is_complete` verifying that 2 of 3 postings missing is `complete` with `missing_streak = 1`.

---

## 2. `collector/labels.py` Design & Engine Integration

- **Module:** `collector/labels.py` (`LABELS_VERSION = "labels-v1.0.0"`), exposing `PostingLabels`, `is_unsolicited(title, text=None)`, and `label_posting(title, text, *, feed_work_mode=None, feed_work_mode_source=None, seniority_hint=None)`.
- **General rules (no lookups by `uid`, `title`, or `company_id` against `tests/labels_sample.csv`):**
  1. **`is_unsolicited`:** Matches `uopfordret`, `unsolicited`, `open application`, `spontaneous application`, `general application`, `talent pool` in title (or opening of text). Unsolicited postings always get `level = "n/a"` (satisfying the SQLite CHECK constraint).
  2. **`ad_language`:** Compares Danish vs English stop-word hits plus Danish diacritic (`æ/ø/å`) tie-breaker; returns `'no text'` when text is `None` or blank.
  3. **`security_clearance`:** Matches explicit clearance wording (`security clearance`, `sikkerhedsgodkendelse`/`sikkerhedsgodkendt`, `NATO secret`, `secret clearance`, `security vetting`); returns `'no text'` when text is missing.
  4. **`work_mode`:** Feed-level markup (`work_mode_source == "feed"` for `remote`/`hybrid`/`on-site`) takes priority over text; otherwise infers `hybrid`, `remote`, `on-site`, or `not stated` from text (or `'no text'` when text is missing).
  5. **`danish`:**
     - Strips geographic/cultural phrases (`Danish locations`, `Danish market`, `Danish defense`, `Danish culture`, etc.) first (**Contract Trap 2**).
     - Danish-language ads (`ad_language == "da"`) default to `'required'` unless explicitly waived (`not required` / `ikke et krav` / `en fordel`) (**Contract Trap 4**).
     - English-language ads check `not required` -> `plus` -> `required` -> `not stated`; missing text -> `'no text'`.
  6. **`level`:**
     - Title first (`intern` including Danish compounds like `salgspraktikant`/`værkstedspraktik`, `student` including `studentermedhjælper`, `graduate`, `junior`/`associate`, `senior`/`advanced`/`experienced`/`architect`, `lead`/`head of`/`director`/`vp`/`chief`/`engineering|it|software|test|department|program manager`), then feed `seniority_hint`, then text fallback.
     - Feed `seniority_hint` (`NormalizedPosting.seniority_hint` in `collector/readers/base.py`): extracted from `sap_xml` (`Seniority Level` / `Seniority` filter), SmartRecruiters `experienceLevel`, and Recruitee `experience_code`.
     - Text fallback masks residence-period clearance phrases (`resided in Denmark for 7 years`) (**Contract Trap 1**) and mentoring-junior phrases (`mentoring junior engineers`) (**Contract Trap 3**).
  7. **`role_family`:**
     - Title first; explicit IT/systems phrases (`software`, `qa automation`, `finance systems`, `business systems`, `it security`) override generic non-IT exclusions, while manufacturing/commercial titles (`Quality Engineer`, `Kvalitetsingeniør`, `Supplier Quality`, `Mechanical Engineer`, `Product Manager`, `Sales Manager`, etc.) map to `'non-IT'` (**Contract Trap 5**).
     - Text fallback only runs when the title itself is generic/ambiguous (`Student Worker`, `Intern`, `Engineer`, `Specialist`, `Consultant`, `Coordinator`, `Analyst`).
- **Engine integration (`collector/engine.py`):**
  - Replaced temporary `is_unsolicited_title` logic with `collector.labels.is_unsolicited`.
  - Added `_upsert_labels(...)` and `recompute_stale_labels(...)`: writes/updates `labels` and `postings.{ad_language, work_mode, work_mode_source, labels_version}` on every insert, whenever `text` arrives (`text_pending` 1 -> 0), on title change, or when `labels_version` changes.
  - Added `test_labels_written_on_insert_text_arrival_and_version_change` in `tests/test_engine.py`.

---

## 3. Sample Scoring (`tests/labels_sample.csv`, `n = 154`)

Run via `python -m collector.label_report` and enforced in `tests/test_labels_sample.py`:

| Field | Correct | Accuracy | Target | Status |
| --- | ---: | ---: | ---: | --- |
| `role_family` | 150 / 154 | **97.4%** | 90% | PASS |
| `level` | 143 / 154 | **92.9%** | 90% | PASS |
| `danish` | 144 / 154 | **93.5%** | 90% | PASS |
| `security_clearance` | 154 / 154 | **100.0%** | 100% | PASS |
| `work_mode` | 153 / 154 | **99.4%** | 90% | PASS |
| `ad_language` | 152 / 154 | **98.7%** | 90% | PASS |
| `is_unsolicited` | 154 / 154 | **100.0%** | 100% | PASS |

### All Disagreements (28 across 154 x 7 = 1,078 label cells)

| ID | Company | Field | Sample | Rule | Title | One-line cause |
| --- | --- | --- | --- | --- | --- | --- |
| `S007` | Terma | `danish` | `required` | `not stated` | Purchasing Manager, Grenaa | Implicit requirement ("communicate with Danish shop floor/suppliers") without explicit fluency phrasing |
| `S010` | BEUMER Group | `danish` | `required` | `no text` | Vedligeholdelsestekniker, fast daghold | SmartRecruiters list fixture has no ad text (`text=None`); B1 rule requires `no text` |
| `S013` | WS Audiology | `danish` | `plus` | `not stated` | Finance Business Partner, DK/SE/NO | Soft Nordic-language preference phrased without standard `Danish is a plus` wording |
| `S018` | Teton.ai | `role_family` | `other IT` | `cyber-physical` | Finance Systems Engineer | `Systems Engineer` matched `cyber-physical` before `Finance Systems` matched `other IT` |
| `S019` | Terma | `danish` | `required` | `not stated` | Global Facility Project Coordinator, Global Facility, Lystrup | Indirect wording for Danish communication not matched by general `required` patterns |
| `S022` | WS Audiology | `role_family` | `non-IT` | `hardware` | Lead Mechanical Design Engineer | `Mechanical Design` didn't match `mechanical engineer`; text mentions acoustics/electronics hardware |
| `S030` | Terma | `level` | `senior` | `lead` | Test Systems Manager, Space Systems, Lystrup | `Test Systems Manager` matched manager-lead rule while sample treated it as `senior` |
| `S042` | Terma | `role_family` | `cyber-physical` | `non-IT` | Student Worker for Product Safety, Soeborg | Title has `Product Safety` (no IT/CP term) and intro text didn't trigger generic CP fallback |
| `S046` | Terma | `level` | `lead` | `mid` | Maintenance & Tooling Manager, Grenaa | Narrowed manager rule treated `Maintenance & Tooling Manager` as IC `mid` |
| `S060` | Terma | `danish` | `plus` | `not stated` | Project Manager, Global Facility, Lystrup | Non-standard phrasing of Danish preference |
| `S061` | Terma | `level` | `mid` | `junior` | Operatører til Komposit - fast nat, Grenaa | Terma XML `filter5` tagged operator role as `Entry level` |
| `S062` | Terma | `level` | `senior` | `lead` | Program Manager, Naval & C2, Program Excellence Department, Lystrup or Soeborg | `Program Manager` matched `lead` while sample labelled `senior` |
| `S066` | Terma | `danish` | `required` | `not stated` | Financial Controller, Lystrup | Indirect Danish language expectation without explicit `fluent`/`required` wording |
| `S070` | Terma | `level` | `lead` | `mid` | Lead System Engineer, Self-Protection Systems (SPS), Lystrup | `Lead System Engineer` missed singular `System` (pattern had `Systems`) |
| `S072` | FORCE Technology | `work_mode` | `not stated` | `hybrid` | 2026-279 - Teknisk salgspraktikant, Brøndby | Boilerplate mention of flexible/home-office benefit matched `hybrid` |
| `S079` | SKOV | `level` | `lead` | `mid` | Project Execution - Team Manager | `Team Manager` not in narrowed `_TITLE_LEAD_RE` list |
| `S090` | Teton.ai | `level` | `senior` | `mid` | Product Marketing & Intelligence Manager | Title has no `Senior`; `Product Marketing ... Manager` treated as `mid` |
| `S102` | Terma | `danish` | `plus` | `not stated` | Asset Engineer, Production Equipment, Grenaa | Non-standard phrasing of Danish advantage |
| `S103` | Teton.ai | `level` | `mid` | `senior` | Information Security & Compliance Manager | Text states 5+ / 6+ years experience, triggering `senior` |
| `S108` | Schneider Electric | `danish` | `not stated` | `required` | Technical Lead - Power & Grid/Industry | Mixed-language ad triggered `danish` requirement pattern |
| `S116` | BEUMER Group | `danish` | `required` | `no text` | Værkstedspraktik - April 2027 | SmartRecruiters list fixture has no ad text (`text=None`); B1 rule requires `no text` |
| `S122` | SKOV | `danish` | `not required` | `required` | Embedded Software Developer | Danish-language/bilingual cue without explicit `not required` phrase matched `required` |
| `S126` | Schneider Electric | `level` | `lead` | `mid` | Offer Procurement Lead - Data Center Systems | `Procurement Lead` missed by domain-specific `lead <role>` pattern |
| `S128` | Schneider Electric | `ad_language` | `en` | `da` | Project Technician - CTS | Bilingual EN+DA ad had higher Danish stop-word count in `text` |
| `S129` | WS Audiology | `level` | `senior` | `lead` | Refurbishment Business Development Manager | `Development Manager` matched `lead` while sample labelled `senior` |
| `S135` | Terma | `level` | `mid` | `senior` | Product Manager, Defense, Søborg or Lystrup | Text mentioned 6+ years experience, triggering `senior` |
| `S146` | Terma | `role_family` | `non-IT` | `cyber-physical` | Director, Radar & Security Projects, Lystrup | `Radar` in title matched `cyber-physical` even though role is project director |
| `S150` | Schneider Electric | `ad_language` | `en` | `da` | Studentermedhjælper til Customer Care Center | Bilingual EN+DA ad had higher Danish stop-word count in `text` |

---

## 4. Unseen-Data Check (8 Dec Replay, 30 Active Companies, 598 Postings)

Replayed offline via `python -m collector.run --replay fixtures --date 2026-12-08 --fallback-fixtures` (`30/30 complete`, `0 incomplete`, `0 blocked`, `0 error`).

### Overall Counts
- **role_family**: non-IT: 422, software: 74, other IT: 30, cyber-physical: 25, hardware: 20, embedded: 15, test: 12
- **level**: mid: 338, senior: 120, lead: 52, student: 30, intern: 30, graduate: 13, n/a: 11, junior: 4
- **danish**: no text: 374, not stated: 154, required: 58, plus: 11, not required: 1
- **security_clearance**: no text: 374, no: 137, yes: 87
- **is_unsolicited**: false: 587, true: 11
- **work_mode**: no text: 372, not stated: 107, hybrid: 75, on-site: 43, remote: 1
- **ad_language**: no text: 374, en: 172, da: 52

### Per-Company Counts
| Company | Total | role_family | level | danish | clearance | work_mode | ad_lang | unsol |
| --- | ---: | --- | --- | --- | --- | --- | --- | ---: |
| `ambu` | 50 | non-IT:23, software:10, other IT:9, embedded:4, hardware:2, test:2 | mid:25, senior:20, lead:3, student:2 | no text:49, not stated:1 | no text:49, no:1 | no text:49, not stated:1 | no text:49, en:1 | 0 |
| `bang-olufsen` | 2 | non-IT:1, embedded:1 | mid:1, senior:1 | required:1, not stated:1 | no:2 | not stated:2 | en:2 | 0 |
| `beumer` | 14 | non-IT:6, cyber-physical:5, software:2, hardware:1 | mid:8, senior:4, n/a:1, intern:1 | no text:14 | no text:14 | no text:12, hybrid:2 | no text:14 | 1 |
| `danfoss` | 80 | non-IT:65, software:9, test:2, other IT:2, hardware:1, embedded:1 | mid:59, senior:10, lead:5, student:3, intern:2, junior:1 | no text:80 | no text:80 | no text:80 | no text:80 | 0 |
| `deif` | 13 | non-IT:10, cyber-physical:2, software:1 | mid:12, lead:1 | not stated:9, required:4 | no:13 | not stated:7, hybrid:6 | en:9, da:4 | 0 |
| `demant` | 18 | non-IT:16, software:1, other IT:1 | graduate:7, mid:5, senior:3, lead:2, student:1 | no text:18 | no text:18 | no text:18 | no text:18 | 0 |
| `everllence` | 11 | non-IT:10, software:1 | student:7, mid:3, intern:1 | no text:11 | no text:11 | no text:11 | no text:11 | 0 |
| `force-technology` | 3 | non-IT:3 | mid:2, intern:1 | required:3 | no:3 | not stated:2, hybrid:1 | da:3 | 0 |
| `gatehouse` | 1 | other IT:1 | senior:1 | not stated:1 | no:1 | on-site:1 | en:1 | 0 |
| `gn` | 20 | non-IT:18, test:1, other IT:1 | mid:12, lead:4, senior:3, student:1 | no text:20 | no text:20 | no text:20 | no text:20 | 0 |
| `grundfos` | 24 | non-IT:20, other IT:3, software:1 | mid:14, senior:7, lead:2, student:1 | no text:24 | no text:24 | no text:24 | no text:24 | 0 |
| `kk-wind` | 9 | non-IT:8, cyber-physical:1 | mid:5, senior:3, intern:1 | not stated:9 | no:9 | not stated:6, hybrid:3 | en:9 | 0 |
| `lego` | 20 | non-IT:19, software:1 | mid:8, senior:7, lead:4, student:1 | no text:20 | no text:20 | no text:20 | no text:20 | 0 |
| `linak` | 18 | non-IT:15, hardware:1, embedded:1, software:1 | intern:11, mid:4, n/a:3 | required:14, not stated:4 | no:18 | not stated:18 | da:14, en:4 | 3 |
| `maersk-container-industry` | 8 | non-IT:4, cyber-physical:2, embedded:1, software:1 | mid:8 | no text:8 | no text:8 | no text:8 | no text:8 | 0 |
| `microchip-herlev` | 2 | non-IT:1, embedded:1 | senior:2 | no text:2 | no text:2 | no text:2 | no text:2 | 0 |
| `mir` | 1 | software:1 | mid:1 | no text:1 | no text:1 | no text:1 | no text:1 | 0 |
| `prevas` | 5 | non-IT:3, hardware:1, embedded:1 | mid:3, n/a:2 | not stated:3, required:2 | no:5 | not stated:4, hybrid:1 | en:3, da:2 | 2 |
| `radiometer` | 11 | non-IT:8, cyber-physical:1, software:1, test:1 | intern:5, senior:3, mid:2, lead:1 | no text:11 | no text:11 | no text:11 | no text:11 | 0 |
| `schneider-kolding` | 13 | non-IT:6, hardware:4, software:1, test:1, other IT:1 | senior:4, mid:4, lead:3, intern:1, student:1 | not stated:10, required:2, plus:1 | no:13 | hybrid:10, not stated:3 | en:12, da:1 | 0 |
| `skov` | 6 | non-IT:5, embedded:1 | mid:5, lead:1 | not stated:3, required:3 | no:6 | not stated:5, hybrid:1 | en:4, da:2 | 0 |
| `soundboks` | 4 | non-IT:2, embedded:1, hardware:1 | mid:3, senior:1 | not stated:4 | no:4 | on-site:4 | en:4 | 0 |
| `systematic` | 33 | non-IT:19, software:12, test:2 | mid:13, senior:12, lead:5, intern:3 | no text:33 | no text:33 | no text:33 | no text:33 | 0 |
| `terma` | 75 | non-IT:43, software:14, cyber-physical:10, other IT:5, test:2, hardware:1 | mid:46, senior:15, lead:5, student:4, n/a:2, intern:2, junior:1 | not stated:49, required:17, plus:9 | yes:75 | hybrid:48, not stated:27 | en:59, da:16 | 2 |
| `teton` | 18 | software:7, non-IT:6, other IT:2, hardware:1, cyber-physical:1, embedded:1 | mid:15, lead:2, senior:1 | not stated:16, plus:1, required:1 | no:18 | on-site:17, remote:1 | en:18 | 0 |
| `trackman` | 20 | non-IT:11, software:7, test:1, other IT:1 | mid:10, student:4, senior:3, n/a:1, junior:1, graduate:1 | not stated:19, required:1 | no:20 | on-site:20 | en:19, da:1 | 1 |
| `universal-robots` | 8 | non-IT:8 | mid:3, senior:2, junior:1, lead:1, student:1 | no text:8 | no text:8 | no text:8 | no text:8 | 0 |
| `vestas` | 75 | non-IT:71, software:2, hardware:1, other IT:1 | mid:54, senior:7, lead:6, graduate:4, intern:2, n/a:2 | no text:75 | no text:75 | no text:75 | no text:75 | 2 |
| `weibel` | 17 | non-IT:9, hardware:4, cyber-physical:2, other IT:1, software:1 | mid:10, senior:5, graduate:1, student:1 | not stated:9, required:8 | yes:12, no:5 | not stated:17 | en:9, da:8 | 0 |
| `ws-audiology` | 19 | non-IT:12, embedded:2, hardware:2, other IT:2, cyber-physical:1 | lead:7, senior:6, mid:3, student:3 | not stated:16, required:2, not required:1 | no:19 | not stated:15, hybrid:3, on-site:1 | en:18, da:1 | 0 |

### 40 Random IT/CP Postings (seed=20261209, pool=176)
| # | Company | Title | role_family | level | danish | clearance | work_mode | Link |
| ---: | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `microchip-herlev` | Senior Engineer II-FPGA Design | `embedded` | `senior` | `no text` | `no text` | `no text` | [link](https://microchiphr.wd5.myworkdayjobs.com/External/job/Denmark---Herlev/Senior-Engineer-II-FPGA-Design_R4815-26-1) |
| 2 | `systematic` | C Senior Solution Architect 8000 | `software` | `senior` | `no text` | `no text` | `no text` | [link](https://jobs.systematic.com/job/Aarhus-C-Senior-Solution-Architect-8000/1447484933/) |
| 3 | `terma` | Advanced Systems Engineer, Maritime & Land, Søborg | `cyber-physical` | `senior` | `plus` | `yes` | `hybrid` | [link](https://career5.successfactors.eu/career?company=termaas&career_ns=job_listing&navBarLevel=JOB_SEARCH&career_job_req_id=1247) |
| 4 | `teton` | Software Engineer (Frontend) | `software` | `mid` | `not stated` | `no` | `on-site` | [link](https://jobs.ashbyhq.com/teton/22671438-748c-4c58-a504-df93be48fc17) |
| 5 | `maersk-container-industry` | Embedded Software Engineer | `embedded` | `mid` | `no text` | `no text` | `no text` | [link](https://maersk.wd3.myworkdayjobs.com/MCI_Careers/job/Denmark-Tinglev-6360/Embedded-Software-Engineer_R184440) |
| 6 | `weibel` | Information Security Analyst | `other IT` | `mid` | `required` | `yes` | `not stated` | [link](https://candidate.hr-manager.net/ApplicationInit.aspx?cid=1716&ProjectId=144250&DepartmentId=18956&MediaId=5) |
| 7 | `weibel` | System Safety Engineer | `cyber-physical` | `mid` | `not stated` | `yes` | `not stated` | [link](https://candidate.hr-manager.net/ApplicationInit.aspx?cid=1716&ProjectId=144245&DepartmentId=18956&MediaId=5) |
| 8 | `vestas` | N Senior Software Architect Regi 8200 | `software` | `senior` | `no text` | `no text` | `no text` | [link](https://careers.vestas.com/job/Aarhus-N-Senior-Software-Architect-Regi-8200/1459958833/) |
| 9 | `schneider-kolding` | Electrical Power Engineer  - R&D | `hardware` | `mid` | `not stated` | `no` | `hybrid` | [link](https://careers.se.com/jobs/140581) |
| 10 | `ambu` | Senior Quality Management R&D Engineer Software Development | `software` | `senior` | `no text` | `no text` | `no text` | [link](https://jobs.ambu.com/job/Ballerup-Senior-Quality-Management-R&D-Engineer-Software-Development/1445050733/) |
| 11 | `grundfos` | Project coordinator for Cybersecurity testing 82 8850 | `other IT` | `mid` | `no text` | `no text` | `no text` | [link](https://jobs.grundfos.com/job/Bjerringbro-Project-coordinator-for-Cybersecurity-testing-82-8850/1461631133/) |
| 12 | `danfoss` | Senior Network Engineer 6430 | `other IT` | `senior` | `no text` | `no text` | `no text` | [link](https://jobs.danfoss.com/job/Nordborg-Senior-Network-Engineer-6430/1379457757/) |
| 13 | `weibel` | Senior RF Engineer | `hardware` | `senior` | `not stated` | `yes` | `not stated` | [link](https://candidate.hr-manager.net/ApplicationInit.aspx?cid=1716&ProjectId=144264&DepartmentId=18956&MediaId=5) |
| 14 | `gn` | QA Engineer, Mobile | `test` | `mid` | `no text` | `no text` | `no text` | [link](https://gn.wd3.myworkdayjobs.com/GN-Careers/job/Home-Office-North-America/QA-Engineer--Mobile_R30473) |
| 15 | `grundfos` | Scrum Master 82 8850 | `other IT` | `mid` | `no text` | `no text` | `no text` | [link](https://jobs.grundfos.com/job/Bjerringbro-Scrum-Master-82-8850/1463487433/) |
| 16 | `danfoss` | Lead Data Engineer AI & Databricks 1175 | `software` | `mid` | `no text` | `no text` | `no text` | [link](https://jobs.danfoss.com/job/Copenhagen-Lead-Data-Engineer-AI-&-Databricks-1175/1376451557/) |
| 17 | `linak` | 2026-1989 - Praktik inden for embedded softwareudvikling - Foråret 2027 | `embedded` | `intern` | `required` | `no` | `not stated` | [link](https://linak-cand.talent-soft.com/Pages/Offre/detailoffre.aspx?idOffre=1989&idOrigine=502&LCID=2057&offerReference=2026-1989) |
| 18 | `danfoss` | Director Cloud & Edge Platform mfd 6000 | `other IT` | `lead` | `no text` | `no text` | `no text` | [link](https://jobs.danfoss.com/job/Kolding-Director-Cloud-&-Edge-Platform-mfd-6000/1378955157/) |
| 19 | `terma` | Advanced Systems Engineer, Maritime Projects, Søborg | `cyber-physical` | `senior` | `not stated` | `yes` | `hybrid` | [link](https://career5.successfactors.eu/career?company=termaas&career_ns=job_listing&navBarLevel=JOB_SEARCH&career_job_req_id=1428) |
| 20 | `ambu` | Global Process Lead Software Development | `software` | `lead` | `no text` | `no text` | `no text` | [link](https://jobs.ambu.com/job/Ballerup-Global-Process-Lead-Software-Development/1453326233/) |
| 21 | `ws-audiology` | Senior Product Owner – Business Central | `other IT` | `senior` | `not stated` | `no` | `not stated` | [link](https://careersemea.wsa.com/jobs/8664324-senior-product-owner-business-central) |
| 22 | `teton` | AI Research Scientist / Engineer – Generative World Models | `software` | `mid` | `not stated` | `no` | `on-site` | [link](https://jobs.ashbyhq.com/teton/b5119c52-e927-4d79-aa85-43d1651ea954) |
| 23 | `systematic` | C Senior QA Engineer, Defence Bespoke 8000 | `test` | `senior` | `no text` | `no text` | `no text` | [link](https://jobs.systematic.com/job/Aarhus-C-Senior-QA-Engineer%2C-Defence-Bespoke-8000/1456335433/) |
| 24 | `terma` | Intern, Software Engineer, Self Protection Air, Lystrup | `software` | `intern` | `not stated` | `yes` | `not stated` | [link](https://career5.successfactors.eu/career?company=termaas&career_ns=job_listing&navBarLevel=JOB_SEARCH&career_job_req_id=1463) |
| 25 | `kk-wind` | 2026-1005 - Intern - NPD & Product Management M/F | `cyber-physical` | `intern` | `not stated` | `no` | `not stated` | [link](https://kkwindsolutions-career.talent-soft.com/Pages/Offre/detailoffre.aspx?idOffre=1005&idOrigine=502&LCID=2057) |
| 26 | `terma` | Advanced Systems Engineer, Lystrup | `cyber-physical` | `senior` | `plus` | `yes` | `hybrid` | [link](https://career5.successfactors.eu/career?company=termaas&career_ns=job_listing&navBarLevel=JOB_SEARCH&career_job_req_id=1179) |
| 27 | `maersk-container-industry` | Control System Engineer | `cyber-physical` | `mid` | `no text` | `no text` | `no text` | [link](https://maersk.wd3.myworkdayjobs.com/MCI_Careers/job/Denmark-Tinglev-6360/Control-System-Engineer_R176584) |
| 28 | `weibel` | Senior Power Electronics Engineer | `hardware` | `senior` | `not stated` | `yes` | `not stated` | [link](https://candidate.hr-manager.net/ApplicationInit.aspx?cid=1716&ProjectId=144268&DepartmentId=18956&MediaId=5) |
| 29 | `terma` | Test Systems Manager, Space Systems, Lystrup | `test` | `lead` | `not stated` | `yes` | `hybrid` | [link](https://career5.successfactors.eu/career?company=termaas&career_ns=job_listing&navBarLevel=JOB_SEARCH&career_job_req_id=1328) |
| 30 | `danfoss` | Lead Back End Developer 6000 | `software` | `mid` | `no text` | `no text` | `no text` | [link](https://jobs.danfoss.com/job/Kolding-Lead-Back-End-Developer-6000/1375848157/) |
| 31 | `terma` | Software Engineer, Java, Soeborg | `software` | `mid` | `not stated` | `yes` | `hybrid` | [link](https://career5.successfactors.eu/career?company=termaas&career_ns=job_listing&navBarLevel=JOB_SEARCH&career_job_req_id=1478) |
| 32 | `trackman` | C# /.NET Software Developer – Team Sport Application | `software` | `mid` | `not stated` | `no` | `on-site` | [link](https://careers.trackman.com/o/c-net-software-developer-team-sport-application) |
| 33 | `beumer` | Senior Automation Engineer, Project Engineering | `cyber-physical` | `senior` | `no text` | `no text` | `no text` | [link](https://jobs.smartrecruiters.com/BEUMERGroup1/744000146615672) |
| 34 | `ambu` | Software Test Engineer, Application SW | `test` | `mid` | `no text` | `no text` | `no text` | [link](https://jobs.ambu.com/job/Ballerup-Software-Test-Engineer%2C-Application-SW/1463067133/) |
| 35 | `demant` | Project manager (fmd) driving product development with a focus on software 2765 | `software` | `mid` | `no text` | `no text` | `no text` | [link](https://careers.demant.com/demant/job/Sm%C3%B8rum-Project-manager-%28fmd%29-driving-product-development-with-a-focus-on-software-2765/1460251233/) |
| 36 | `systematic` | K Data Scientist, NSI 1358 | `software` | `mid` | `no text` | `no text` | `no text` | [link](https://jobs.systematic.com/job/Copenhagen-K-Data-Scientist%2C-NSI-1358/1450144733/) |
| 37 | `radiometer` | Technical Solution Architect | `software` | `senior` | `no text` | `no text` | `no text` | [link](https://danaher.wd1.myworkdayjobs.com/DanaherJobs/job/Bronshoj-Denmark/Technical-Solution-Architect_R1321504) |
| 38 | `ambu` | Product Security Engineer | `other IT` | `mid` | `no text` | `no text` | `no text` | [link](https://jobs.ambu.com/job/Ballerup-Product-Security-Engineer/1451523033/) |
| 39 | `ambu` | Senior FPGA Engineer | `embedded` | `senior` | `no text` | `no text` | `no text` | [link](https://jobs.ambu.com/job/Ballerup-Senior-FPGA-Engineer/1457900333/) |
| 40 | `danfoss` | Senior Software Engineer Connectivity and Fieldbus 6300 | `software` | `senior` | `no text` | `no text` | `no text` | [link](https://jobs.danfoss.com/job/Graasten-Senior-Software-Engineer-Connectivity-and-Fieldbus-6300/1378703957/) |

### All student/intern/graduate/junior Postings (count=77)
| Level | Company | role_family | Title | Link |
| --- | --- | --- | --- | --- |
| `graduate` | `demant` | `non-IT` | Audiology Graduate Demant Graduate Programme 2765 | [link](https://careers.demant.com/demant/job/Sm%C3%B8rum-Audiology-Graduate-Demant-Graduate-Programme-2765/1464260733/) |
| `graduate` | `demant` | `non-IT` | Diagnostics Graduate Demant Graduate Programme 2765 | [link](https://careers.demant.com/demant/job/Sm%C3%B8rum-Diagnostics-Graduate-Demant-Graduate-Programme-2765/1464256533/) |
| `graduate` | `demant` | `non-IT` | Engineering Graduate Demant Graduate Programme 2765 | [link](https://careers.demant.com/demant/job/Sm%C3%B8rum-Engineering-Graduate-Demant-Graduate-Programme-2765/1464262333/) |
| `graduate` | `demant` | `non-IT` | Finance Graduate Demant Graduate Programme 2765 | [link](https://careers.demant.com/demant/job/Sm%C3%B8rum-Finance-Graduate-Demant-Graduate-Programme-2765/1464258333/) |
| `graduate` | `demant` | `non-IT` | Global Business Hearing Care Graduate Demant Graduate Programme 2765 | [link](https://careers.demant.com/demant/job/Sm%C3%B8rum-Global-Business-Hearing-Care-Graduate-Demant-Graduate-Programme-2765/1464259433/) |
| `graduate` | `demant` | `non-IT` | IT Finance & Analytics Graduate Demant Graduate Programme 2765 | [link](https://careers.demant.com/demant/job/Sm%C3%B8rum-IT-Finance-&-Analytics-Graduate-Demant-Graduate-Programme-2765/1464254733/) |
| `graduate` | `demant` | `non-IT` | Operations Graduate Demant Graduate Programme 2765 | [link](https://careers.demant.com/demant/job/Sm%C3%B8rum-Operations-Graduate-Demant-Graduate-Programme-2765/1464261433/) |
| `graduate` | `trackman` | `non-IT` | Graduateprogram: Associate, Strategic Finance | [link](https://careers.trackman.com/o/graduateprogram-associate-strategic-finance) |
| `graduate` | `vestas` | `non-IT` | N Business, Commercial & Strategy, NCE Vestas Graduate Programme Regi 8200 | [link](https://careers.vestas.com/job/Aarhus-N-Business%2C-Commercial-&-Strategy%2C-NCE-Vestas-Graduate-Programme-Regi-8200/1461651933/) |
| `graduate` | `vestas` | `non-IT` | N Digital, IT & Projects, NCE Vestas Graduate Programme Regi 8200 | [link](https://careers.vestas.com/job/Aarhus-N-Digital%2C-IT-&-Projects%2C-NCE-Vestas-Graduate-Programme-Regi-8200/1461652833/) |
| `graduate` | `vestas` | `non-IT` | N Engineering, R&D & Innovation, NCE & MED Vestas Graduate Programme Regi 8200 | [link](https://careers.vestas.com/job/Aarhus-N-Engineering%2C-R&D-&-Innovation%2C-NCE-&-MED-Vestas-Graduate-Programme-Regi-8200/1461653433/) |
| `graduate` | `vestas` | `non-IT` | N Supply Chain, Service & Logistics, NCE Vestas Graduate Programme Regi 8200 | [link](https://careers.vestas.com/job/Aarhus-N-Supply-Chain%2C-Service-&-Logistics%2C-NCE-Vestas-Graduate-Programme-Regi-8200/1461652433/) |
| `graduate` | `weibel` | `non-IT` | Eltekniker til radarproduktion | [link](https://candidate.hr-manager.net/ApplicationInit.aspx?cid=1716&ProjectId=144251&DepartmentId=18956&MediaId=5) |
| `intern` | `beumer` | `non-IT` | Værkstedspraktik - April 2027 | [link](https://jobs.smartrecruiters.com/BEUMERGroup1/744000162231838) |
| `intern` | `danfoss` | `software` | Engineering Intern, Software Platform 6300 | [link](https://jobs.danfoss.com/job/Graasten-Engineering-Intern%2C-Software-Platform-6300/1379068557/) |
| `intern` | `danfoss` | `non-IT` | Regional Market Communication Intern 8600 | [link](https://jobs.danfoss.com/job/Silkeborg-Regional-Market-Communication-Intern-8600/1377467857/) |
| `intern` | `everllence` | `non-IT` | Apprentice Production 2605 | [link](https://jobs.everllence.com/job/Br%C3%B8ndby-Apprentice-Production-2605/1444733833/) |
| `intern` | `force-technology` | `non-IT` | 2026-279 - Teknisk salgspraktikant, Brøndby | [link](https://forcetechnology-career.talent-soft.com/Pages/Offre/detailoffre.aspx?idOffre=279&idOrigine=502&LCID=2057) |
| `intern` | `kk-wind` | `cyber-physical` | 2026-1005 - Intern - NPD & Product Management M/F | [link](https://kkwindsolutions-career.talent-soft.com/Pages/Offre/detailoffre.aspx?idOffre=1005&idOrigine=502&LCID=2057) |
| `intern` | `linak` | `hardware` | 2026-1988 - Praktik inden for elektronik - Foråret 2027 | [link](https://linak-cand.talent-soft.com/Pages/Offre/detailoffre.aspx?idOffre=1988&idOrigine=502&LCID=2057&offerReference=2026-1988) |
| `intern` | `linak` | `embedded` | 2026-1989 - Praktik inden for embedded softwareudvikling - Foråret 2027 | [link](https://linak-cand.talent-soft.com/Pages/Offre/detailoffre.aspx?idOffre=1989&idOrigine=502&LCID=2057&offerReference=2026-1989) |
| `intern` | `linak` | `non-IT` | 2026-1990 - Praktik inden for leverandørkvalitet og bæredygtighed - Foråret 2027 | [link](https://linak-cand.talent-soft.com/Pages/Offre/detailoffre.aspx?idOffre=1990&idOrigine=502&LCID=2057&offerReference=2026-1990) |
| `intern` | `linak` | `non-IT` | 2026-1994 - Praktik inden for mekanik - Foråret 2027 | [link](https://linak-cand.talent-soft.com/Pages/Offre/detailoffre.aspx?idOffre=1994&idOrigine=502&LCID=2057&offerReference=2026-1994) |
| `intern` | `linak` | `non-IT` | 2026-1995 - Praktik inden for produktion - Foråret 2027 | [link](https://linak-cand.talent-soft.com/Pages/Offre/detailoffre.aspx?idOffre=1995&idOrigine=502&LCID=2057&offerReference=2026-1995) |
| `intern` | `linak` | `non-IT` | 2026-1996 - Praktik inden for produktionskvalitet og Q test - Foråret 2027 | [link](https://linak-cand.talent-soft.com/Pages/Offre/detailoffre.aspx?idOffre=1996&idOrigine=502&LCID=2057&offerReference=2026-1996) |
| `intern` | `linak` | `software` | 2026-1997 - Praktik inden for software eller IT - Foråret 2027 | [link](https://linak-cand.talent-soft.com/Pages/Offre/detailoffre.aspx?idOffre=1997&idOrigine=502&LCID=2057&offerReference=2026-1997) |
| `intern` | `linak` | `non-IT` | 2026-1998 - Praktik inden for supply chain - Foråret 2027 | [link](https://linak-cand.talent-soft.com/Pages/Offre/detailoffre.aspx?idOffre=1998&idOrigine=502&LCID=2057&offerReference=2026-1998) |
| `intern` | `linak` | `non-IT` | 2026-1999 - Praktik inden for UX/UI - Foråret 2027 | [link](https://linak-cand.talent-soft.com/Pages/Offre/detailoffre.aspx?idOffre=1999&idOrigine=502&LCID=2057&offerReference=2026-1999) |
| `intern` | `linak` | `non-IT` | 2026-2000 - Praktik indenfor salg & business development - Forår 2027 | [link](https://linak-cand.talent-soft.com/Pages/Offre/detailoffre.aspx?idOffre=2000&idOrigine=502&LCID=2057&offerReference=2026-2000) |
| `intern` | `linak` | `non-IT` | 2026-2024 - Erhvervspraktik | [link](https://linak-cand.talent-soft.com/Pages/Offre/detailoffre.aspx?idOffre=2024&idOrigine=502&LCID=2057&offerReference=2026-2024) |
| `intern` | `radiometer` | `non-IT` | Engineering Intern | [link](https://danaher.wd1.myworkdayjobs.com/DanaherJobs/job/Bronshoj-Denmark/Engineering-Intern_R1322655) |
| `intern` | `radiometer` | `non-IT` | Engineering Intern | [link](https://danaher.wd1.myworkdayjobs.com/DanaherJobs/job/Bronshoj-Denmark/Engineering-Intern_R1324324) |
| `intern` | `radiometer` | `non-IT` | Engineering Intern | [link](https://danaher.wd1.myworkdayjobs.com/DanaherJobs/job/DNK---Bronshoj---Multiple-OpCo/Engineering-Intern_R1324435) |
| `intern` | `radiometer` | `non-IT` | Engineering intern | [link](https://danaher.wd1.myworkdayjobs.com/DanaherJobs/job/Bronshoj-Denmark/Engineering-intern_R1324325) |
| `intern` | `radiometer` | `non-IT` | Laborantpraktikant til Sensorlaboratoriet | [link](https://danaher.wd1.myworkdayjobs.com/DanaherJobs/job/Bronshoj-Denmark/Laborantpraktikant-til-Sensorlaboratoriet_R1324431-1) |
| `intern` | `schneider-kolding` | `hardware` | Intern - Battery Center of Excellence | [link](https://careers.se.com/jobs/134504) |
| `intern` | `systematic` | `software` | C Internship Data Scientist 8000 | [link](https://jobs.systematic.com/job/Aarhus-C-Internship-Data-Scientist-8000/1432974433/) |
| `intern` | `systematic` | `software` | C Internship Junior Software Developer 8000 | [link](https://jobs.systematic.com/job/Aarhus-C-Internship-Junior-Software-Developer-8000/1432965533/) |
| `intern` | `systematic` | `non-IT` | C Internship Junior UX Designer 8000 | [link](https://jobs.systematic.com/job/Aarhus-C-Internship-Junior-UX-Designer-8000/1453392133/) |
| `intern` | `terma` | `software` | Intern, Software Engineer, Self Protection Air, Lystrup | [link](https://career5.successfactors.eu/career?company=termaas&career_ns=job_listing&navBarLevel=JOB_SEARCH&career_job_req_id=1463) |
| `intern` | `terma` | `non-IT` | Praktikant til Maintenance, Aerostructures Manufacturing, Grenaa | [link](https://career5.successfactors.eu/career?company=termaas&career_ns=job_listing&navBarLevel=JOB_SEARCH&career_job_req_id=1534) |
| `intern` | `vestas` | `non-IT` | N Finance Intern Regi 8200 | [link](https://careers.vestas.com/job/Aarhus-N-Finance-Intern-Regi-8200/1459971733/) |
| `intern` | `vestas` | `non-IT` | N Procurement Intern Regi 8200 | [link](https://careers.vestas.com/job/Aarhus-N-Procurement-Intern-Regi-8200/1459946933/) |
| `junior` | `danfoss` | `non-IT` | Associate Engineer 6000 | [link](https://jobs.danfoss.com/job/Kolding-Associate-Engineer-6000/1378832457/) |
| `junior` | `terma` | `non-IT` | Associate Project Manager, Lystrup | [link](https://career5.successfactors.eu/career?company=termaas&career_ns=job_listing&navBarLevel=JOB_SEARCH&career_job_req_id=1637) |
| `junior` | `trackman` | `non-IT` | Junior Environmental Artist | [link](https://careers.trackman.com/o/junior-environmental-artist) |
| `junior` | `universal-robots` | `non-IT` | Junior Patent Engineer | [link](https://jobs.teradyne.com/Universal-Robots/job/Odense-Junior-Patent-Engineer/1444861200/) |
| `student` | `ambu` | `non-IT` | Student Assistant Agile Transformation & Delivery | [link](https://jobs.ambu.com/job/Ballerup-Student-Assistant-Agile-Transformation-&-Delivery/1455779933/) |
| `student` | `ambu` | `non-IT` | Student Assistant for Clinical Study | [link](https://jobs.ambu.com/job/Ballerup-Student-Assistant-for-Clinical-Study/1463377933/) |
| `student` | `danfoss` | `non-IT` | Student Worker Program Management Office 6430 | [link](https://jobs.danfoss.com/job/Nordborg-Student-Worker-Program-Management-Office-6430/1377600157/) |
| `student` | `danfoss` | `non-IT` | Student Worker Strategy and Enterprise Architecture 6430 | [link](https://jobs.danfoss.com/job/Nordborg-Student-Worker-Strategy-and-Enterprise-Architecture-6430/1373909457/) |
| `student` | `danfoss` | `non-IT` | Student Worker Technology Management & Innovation 6430 | [link](https://jobs.danfoss.com/job/Nordborg-Student-Worker-Technology-Management-&-Innovation-6430/1374219957/) |
| `student` | `demant` | `non-IT` | Student Assistant, Experience Planning 2765 | [link](https://careers.demant.com/demant/job/Sm%C3%B8rum-Student-Assistant%2C-Experience-Planning-2765/1463035033/) |
| `student` | `everllence` | `non-IT` | SV Student Worker Claims team Dani 2450 | [link](https://jobs.everllence.com/job/K%C3%B8benhavn-SV-Student-Worker-Claims-team-Dani-2450/1464301233/) |
| `student` | `everllence` | `non-IT` | SV Student Worker Dani 2450 | [link](https://jobs.everllence.com/job/K%C3%B8benhavn-SV-Student-Worker-Dani-2450/1458438033/) |
| `student` | `everllence` | `non-IT` | SV Student Worker Dani 2450 | [link](https://jobs.everllence.com/job/K%C3%B8benhavn-SV-Student-Worker-Dani-2450/1462180333/) |
| `student` | `everllence` | `non-IT` | SV Student Worker Dani 2450 | [link](https://jobs.everllence.com/job/K%C3%B8benhavn-SV-Student-Worker-Dani-2450/1463301833/) |
| `student` | `everllence` | `non-IT` | SV Student Worker Dani 2450 | [link](https://jobs.everllence.com/job/K%C3%B8benhavn-SV-Student-Worker-Dani-2450/1464225133/) |
| `student` | `everllence` | `non-IT` | Student Assistant to On site Recovery in Brøndby 2605 | [link](https://jobs.everllence.com/job/Br%C3%B8ndby-Student-Assistant-to-On-site-Recovery-in-Br%C3%B8ndby-2605/1463837433/) |
| `student` | `everllence` | `non-IT` | Student Worker Nort 9900 | [link](https://jobs.everllence.com/job/Frederikshavn-Student-Worker-Nort-9900/1458468733/) |
| `student` | `gn` | `non-IT` | Student Assistant, Test Development, GN Hearing | [link](https://gn.wd3.myworkdayjobs.com/GN-Careers/job/Ballerup/Student-Assistant--Test-Development--GN-Hearing_R30959-1) |
| `student` | `grundfos` | `non-IT` | Student Assistant for Group Logistics 82 8850 | [link](https://jobs.grundfos.com/job/Bjerringbro-Student-Assistant-for-Group-Logistics-82-8850/1463017633/) |
| `student` | `lego` | `non-IT` | Student Worker - Marketing | [link](https://lego.wd103.myworkdayjobs.com/LEGO_External/job/Billund/Student-Worker---Marketing_0000040268) |
| `student` | `schneider-kolding` | `non-IT` | Studentermedhjælper til Customer Care Center | [link](https://careers.se.com/jobs/140559) |
| `student` | `terma` | `non-IT` | Student Worker for Manufacturing Finance, Lystrup and Grenaa | [link](https://career5.successfactors.eu/career?company=termaas&career_ns=job_listing&navBarLevel=JOB_SEARCH&career_job_req_id=1580) |
| `student` | `terma` | `non-IT` | Student Worker for Product Safety, Soeborg | [link](https://career5.successfactors.eu/career?company=termaas&career_ns=job_listing&navBarLevel=JOB_SEARCH&career_job_req_id=1597) |
| `student` | `terma` | `non-IT` | Student Worker, Product Management, Lystrup | [link](https://career5.successfactors.eu/career?company=termaas&career_ns=job_listing&navBarLevel=JOB_SEARCH&career_job_req_id=1524) |
| `student` | `terma` | `software` | Student Worker, Software Engineer, Self Protection Air, Lystrup | [link](https://career5.successfactors.eu/career?company=termaas&career_ns=job_listing&navBarLevel=JOB_SEARCH&career_job_req_id=1486) |
| `student` | `trackman` | `non-IT` | Student Assistant – Range Golf Product & Business Development | [link](https://careers.trackman.com/o/student-assistant-range-golf-product-business-development) |
| `student` | `trackman` | `non-IT` | Student Assistant, Quality Assurance - Golf Application | [link](https://careers.trackman.com/o/student-assistant-quality-assurance-golf-application) |
| `student` | `trackman` | `test` | Student Assistant, Software Quality Assurance | [link](https://careers.trackman.com/o/student-assistant-software-quality-assurance) |
| `student` | `trackman` | `software` | Student assistant, Quality Assurance - Golf tester | [link](https://careers.trackman.com/o/student-assistant-quality-assurance-golf-tester) |
| `student` | `universal-robots` | `non-IT` | Student Worker, Legal | [link](https://jobs.teradyne.com/Universal-Robots/job/Odense-Student-Worker%2C-Legal/1452898900/) |
| `student` | `weibel` | `non-IT` | HR Student Assistant | [link](https://candidate.hr-manager.net/ApplicationInit.aspx?cid=1716&ProjectId=144267&DepartmentId=18956&MediaId=5) |
| `student` | `ws-audiology` | `non-IT` | Student Assistant - Rexton and Tactical Brands Global Marketing | [link](https://careersemea.wsa.com/jobs/8818206-student-assistant-rexton-and-tactical-brands-global-marketing) |
| `student` | `ws-audiology` | `other IT` | Student Assistant to Business & Data Analysis | [link](https://careersemea.wsa.com/jobs/8697560-student-assistant-to-business-data-analysis) |
| `student` | `ws-audiology` | `non-IT` | Studenter medhjælper - Audiologi | [link](https://careersemea.wsa.com/jobs/8813357-studenter-medhjaelper-audiologi) |

### HR-Manager Postings with No Location (Weibel, DEIF, SKOV; count=18)
| Company | Title | role_family | level | Link |
| --- | --- | --- | --- | --- |
| `deif` | PCBA Operatører til DEIFs nathold | `non-IT` | `mid` | [link](https://candidate.hr-manager.net/ApplicationInit.aspx?cid=2273&ProjectId=143867&DepartmentId=19003&MediaId=5) |
| `deif` | Business Development Manager | `non-IT` | `lead` | [link](https://candidate.hr-manager.net/ApplicationInit.aspx?cid=2273&ProjectId=143932&DepartmentId=18998&MediaId=5) |
| `deif` | Business Project Manager, Power Conversion | `non-IT` | `mid` | [link](https://candidate.hr-manager.net/ApplicationInit.aspx?cid=2273&ProjectId=143941&DepartmentId=18993&MediaId=5) |
| `deif` | Sales Representative for DEIF SCEE | `non-IT` | `mid` | [link](https://candidate.hr-manager.net/ApplicationInit.aspx?cid=2273&ProjectId=143948&DepartmentId=18995&MediaId=5) |
| `deif` | Administration Assistant (On Third Party Payroll) | `non-IT` | `mid` | [link](https://candidate.hr-manager.net/ApplicationInit.aspx?cid=2273&ProjectId=143949&DepartmentId=18998&MediaId=5) |
| `deif` | Application Engineer - VIC | `cyber-physical` | `mid` | [link](https://candidate.hr-manager.net/ApplicationInit.aspx?cid=2273&ProjectId=143950&DepartmentId=18997&MediaId=5) |
| `deif` | Technical Project Manager – Hardware & Mechanics | `non-IT` | `mid` | [link](https://candidate.hr-manager.net/ApplicationInit.aspx?cid=2273&ProjectId=143951&DepartmentId=19001&MediaId=5) |
| `skov` | Sales Manager | `non-IT` | `mid` | [link](https://candidate.hr-manager.net/ApplicationInit.aspx?cid=1585&ProjectId=144017&DepartmentId=18986&MediaId=5) |
| `skov` | Embedded Software Developer | `embedded` | `mid` | [link](https://candidate.hr-manager.net/ApplicationInit.aspx?cid=1585&ProjectId=144018&DepartmentId=18960&MediaId=5) |
| `skov` | Key Account Director at SKOV | `non-IT` | `lead` | [link](https://candidate.hr-manager.net/ApplicationInit.aspx?cid=1585&ProjectId=144019&DepartmentId=18962&MediaId=5) |
| `weibel` | System Engineer | `cyber-physical` | `mid` | [link](https://candidate.hr-manager.net/ApplicationInit.aspx?cid=1716&ProjectId=144244&DepartmentId=18956&MediaId=5) |
| `weibel` | System Safety Engineer | `cyber-physical` | `mid` | [link](https://candidate.hr-manager.net/ApplicationInit.aspx?cid=1716&ProjectId=144245&DepartmentId=18956&MediaId=5) |
| `weibel` | System Architect | `non-IT` | `senior` | [link](https://candidate.hr-manager.net/ApplicationInit.aspx?cid=1716&ProjectId=144246&DepartmentId=18956&MediaId=5) |
| `weibel` | Technical Defense Systems Lead | `non-IT` | `mid` | [link](https://candidate.hr-manager.net/ApplicationInit.aspx?cid=1716&ProjectId=144252&DepartmentId=18956&MediaId=5) |
| `weibel` | Senior Electronics Hardware Engineer | `hardware` | `senior` | [link](https://candidate.hr-manager.net/ApplicationInit.aspx?cid=1716&ProjectId=144274&DepartmentId=18956&MediaId=5) |
| `weibel` | Senior Product Engineer | `hardware` | `senior` | [link](https://candidate.hr-manager.net/ApplicationInit.aspx?cid=1716&ProjectId=144275&DepartmentId=18956&MediaId=5) |
| `weibel` | Atlassian Application Specialist | `software` | `mid` | [link](https://candidate.hr-manager.net/ApplicationInit.aspx?cid=1716&ProjectId=144276&DepartmentId=18956&MediaId=5) |
| `weibel` | Customer Project Manager | `non-IT` | `mid` | [link](https://candidate.hr-manager.net/ApplicationInit.aspx?cid=1716&ProjectId=144277&DepartmentId=18956&MediaId=5) |

---

## 5. Measurements (B4)

- **Labelling time (598 replayed postings via `recompute_stale_labels`):** `815.54 ms` total (**`1.364 ms / posting`**).
- **SQLite DB size after labels (`round3_replay.sqlite`):** `1,822,720` bytes (`1,780.0 KB` / `1.738 MB`).
- **Live HTTP requests in Round 3:** `1` total (`GET https://www.novonordisk.com/bin/nncorp/careersearch?checkuser=true&keyword=&category=&country=Denmark&locale=en` -> HTTP `200`, `60` bytes, `0.501` s).

---

## 6. Test & CI Results

- **Local test suite (`pytest -q`):** **`77 passed in 13.10s`** (including `tests/test_labels_sample.py`, `tests/test_engine.py`, `tests/test_replay_integration.py`, `tests/test_readers_fixtures.py`, `tests/test_config.py`, `tests/test_fixtures_sha256.py`).
- **Commit pushed to `origin/main`:** `68609e6`
- **GitHub Actions CI (`ubuntu-latest`, Python 3.12):** **GREEN** — `https://github.com/CideSui/company-watch-denmark/actions/runs/48311483187`
- **Next-round note:** If we want `novo-nordisk` unlocked in Round 4, we may need to inspect the AEM `careersearch` request without `checkuser=true` (or with POST/pagination parameters from `clientlibs.min.js`).
