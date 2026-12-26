# Company Watch Denmark — data contract v5

Dec 26, 2026 · @Dmytro Vasyliuk

This contract fixes what Company Watch stores and how it counts. The collector, the labels and the page must follow it; a change needs the Owner's approval and a new version.

## Changes from v4 (approved by the Owner, 10–26 Dec 2026)

- New label `degree` (see "Labels").
- New table `posting_stack`: which technologies a posting names (see "Tech stack").
- City view, public Sources page, Stack page and links to Tech Tide (see "Pages added in v5").
- New `json_api` vendor `lever`.
- Automatic reset for go-live, and a guard on forced runs (see "Go-live and runs").
- Postings of a company without fresh data are marked with the date of that data.
- "Logic freeze" is replaced by a hard and a soft freeze (see "Freeze").

## Changes from v3 (approved by the Owner, 10 Dec 2026)

- **Important companies** are now a manual list chosen by the Owner (see "Important companies"). Terma, Schneider Electric, LINAK, BEUMER, Vestas, Weibel and Systematic are no longer important. They are still collected.
- **Priority order on the page** changed: software joins test and embedded in the top groups, and lists sort by importance, Danish requirement, role family and date inside each group (see "Priority order").
- **`security_clearance = yes`** also when the text requires a residence period in NATO/EU (or NATO/EU/MISWG) countries, for example "resided in a NATO and/or EU country for the past seven years". This is a clearance-type barrier even when the word "clearance" is missing.
- **New source kind `portal`:** the Odense Robotics job portal robotic-careers.com. Its postings are stored and labelled like company postings but never counted in company figures (see "Portal source").
- **Candidates:** `companies.yaml` gets a `candidates:` section for companies found but not yet collected. Group C stays for companies that cannot be read with the current readers.

## Changes from v2 (approved by the Owner, 10 Dec 2026)

- `text` is stored for **every** posting whose text arrives with the list (all role families), not only IT/CP. Extra detail requests are still made for IT/CP-looking titles only.
- New posting fields: `source_extra` (raw feed fields), `apply_deadline`, `employment_type`, `city_norm`, `region`, `cities`.
- New table `posting_texts`: a new version of the ad text is kept whenever the text changes.
- Personal contact details stay out: e-mail addresses and phone numbers are scrubbed from `text`, `posting_texts` and `source_extra`; feed fields that hold only a contact person (name, e-mail, phone) are not copied into `source_extra`. Contact names written inside the ad text stay as published.
- The December 2026 dry-run database is archived, re-labelled with the final label rules, and kept; it is never mixed into the live counts.
- Clarifications from Rounds 1–4 (`CHANGELOG.md`) are part of this version.

## Changes from v1

- New posting field `work_mode`: remote, hybrid, on-site, not stated, no text.
- `ad_language` is a column of its own in the labelled sample (it was hidden in the evidence notes).
- `security_clearance` is set by a general text rule for every company, not only Terma; it is a label and a page filter.
- The `test` family includes software testing and QA; manufacturing quality roles are non-IT.
- SAP Career Site Builder titles come from the job URL; no extra page fetch for the title.
- "Went quiet" stays at 8 weeks.

## Company record

One row per watchlist company, in `companies.yaml` in the repo. The Owner edits it; the collector never writes to it. Changes are logged in `CHANGELOG.md`.

| Field | Example | Rule |
| --- | --- | --- |
| `id` | `terma` | lower-case slug, never reused |
| `name` | Terma | as shown on the page |
| `group` | A | A = collected; C = cannot be read with the current readers (reviewed in Iteration 2); candidates live in their own `candidates:` section until checked |
| `important` | true | the Owner's manual list (see "Important companies") |
| `reader` | `sap_xml` | one of: `sap_xml`, `sap_sitemap`, `workday`, `rss`, `json_api`, `schema_page` |
| `vendor` | SuccessFactors classic | for `rss` and `json_api`: teamtailor, talentsoft, hr\_manager, recruitee, ashby, smartrecruiters, jibe |
| `source` | `{company: termaas}` | what the reader needs: company ID, tenant + sites, feed URL |
| `brand_filter` | `/MiR/` | only when one source serves two rows (Teradyne) |
| `robots_exception` | true | D10/D13: Terma, Bang & Olufsen, HR-Manager companies |
| `evidence_url`, `evidence_date` |  | proof of the job system, from discovery |
| `tracking_started` | 2027-01-01 | first real snapshot |

## Posting record

One row per posting, kept forever (closed postings stay). Only postings located in Denmark are stored.

| Field | Type | Rule |
| --- | --- | --- |
| `uid` | text | `company_id:source_job_id`; the key of the table |
| `company_id` | text | from the company record |
| `source_job_id` | text | the job system's own ID (per reader, below) |
| `title` | text | as published, HTML entities decoded |
| `title_norm` | text | lower case, punctuation and city suffixes removed; used for reposts |
| `url` | text | a link that opens the posting itself |
| `city` | text | as given; empty if the source has none |
| `ad_language` | da / en / no text | from the ad text |
| `work_mode` | remote / hybrid / on-site / not stated / no text | the job system's field where it has one, else words in the text ("hybrid", "work from home", "hjemmearbejde", "fully remote") |
| `published_date` | date or null | the source's own date, when it gives one |
| `first_seen` | date | first snapshot that contained it |
| `last_seen` | date | last snapshot that contained it |
| `closed_date` | date or null | set by the closing rule (Snapshots and events) |
| `status` | open / closed |  |
| `is_initial` | bool | true if seen in the company's first snapshot |
| `repost_of` | uid or null | set by the repost rule |
| `text` | text or null | full ad text, PII-scrubbed; stored for every posting whose text is available without an extra request, and for IT/CP postings fetched by a detail request |
| `source_extra` | JSON or null | all other fields the job system returns for the posting (department, category, employment type, locations, tags), as returned; PII-scrubbed; contact-person fields left out |
| `apply_deadline` | date or null | from a feed field, else from the text ("ansøgningsfrist", "apply by", "deadline"); null if not stated |
| `employment_type` | full-time / part-time / temporary / student / unknown | from a feed field, else from the text; student jobs with weekly hours count as student |
| `city_norm` | text | canonical Danish spelling of the main city (Søborg, Brønshøj, Aarhus); empty if unknown |
| `region` | Hovedstaden / Sjælland / Syddanmark / Midtjylland / Nordjylland / unknown | from `city_norm` |
| `cities` | JSON list | every Danish city the posting names, for multi-location postings |
| `salary_text` | text or null | the sentence that states pay, only when stated |
| labels |  | see Labels |
| `labels_version` | text | version of the rules that set the labels |

In the sample of 154: work mode came from a job-system field for 26 postings and from the text for 60 (mostly Terma's "work from home up to two days per week"); 54 say nothing.

## Important companies

A manual list in `companies.yaml` (`important: true`), set by the Owner. Guide for choosing: a history of student, intern or graduate roles in test, software or embedded; English used in ads and at work; test roles; offices outside Jutland; no clearance or residence barrier for most roles. Important companies are underlined, listed first in the company table, and sorted first inside each priority group.

List of 10 Dec 2026: Ambu, Novo Nordisk, Radiometer, GN, Demant, WS Audiology, Trackman, Teton.ai, FORCE Technology, Universal Robots, Mobile Industrial Robots (MiR), Danfoss.

## Priority order

Every list of postings on the page uses one order. Unsolicited postings never appear.

| Group | Postings |
| --- | --- |
| 1 | entry level (student, intern, graduate, junior) + test, software or embedded |
| 2 | entry level + cyber-physical, hardware or other IT |
| 3 | mid level + test, software or embedded |
| 4 | entry and mid level, non-IT |
| 5 | all other IT/CP postings (senior and lead; mid cyber-physical, hardware, other IT) |
| 6 | senior and lead, non-IT |

Inside a group, in this order: important companies first; then postings without `danish = required`; then role family in the order test, software, embedded, cyber-physical, hardware, other IT; then newest (`published_date`, else `first_seen`); then `uid`.

## Portal source

robotic-careers.com (run by Odense Robotics) lists jobs of cluster companies; its listings are hosted on HR-ON. It is collected every 3 days like a company, under the source id `portal-robotic-careers`.

- `uid` = `portal-robotic-careers:<HR-ON job id>`; the employer's name is stored in `employer_name`.
- Same labels, text storage, PII scrubbing, events and failure rules as company postings.
- Never counted in company figures, the company table or the main page sections.
- If a portal posting is the same job as a posting we collect from the employer's own site (same employer and `title_norm`, or the same apply URL), it gets `also_tracked_uid` pointing to that posting, and the page marks it "also tracked".
- Shown on its own page "Robotics cluster" (new this week, entry roles, IT/CP roles), sorted by the priority order without the importance step.

## Text versions

Table `posting_texts`: `uid`, `version` (1, 2, …), `captured_on` (snapshot date), `text_hash`, `text`. A row is added on first capture and whenever the scrubbed text's hash changes. `postings.text` always holds the latest version.

## Labels

Set by rules from the title and text, measured against the hand-labelled sample (154 postings, Sheet "Company Watch Denmark — labelled sample", checked by the Owner on 4 Dec 2026). Target: 90% agreement with the sample for each label.

| Label | Values | Rule |
| --- | --- | --- |
| `role_family` | software, embedded, hardware, cyber-physical, test, other IT, non-IT | software: applications, backend, frontend, platform, DevOps, data, AI. embedded: software inside a device (firmware, embedded Linux, FPGA, DSP). hardware: electronics, RF, power electronics, acoustics. cyber-physical: the whole system of software, electronics and the physical world (systems engineering, robotics, automation, control). test: software testing, QA, test automation, verification. other IT: IT operations, databases, information security, business systems. non-IT: everything else, including mechanical engineering and manufacturing quality ("Quality Engineer" on a production line is non-IT) |
| `level` | student, intern, graduate, junior, mid, senior, lead | title words first (Student, Intern, Senior, Advanced, Experienced, Lead, Head, Director), then years asked; a company's own tag (Terma's seniority) is a hint only |
| `danish` | required, plus, not required, not stated, no text | an ad written in Danish counts as required unless it says Danish is only a plus |
| `security_clearance` | yes / no / no text | yes when the text mentions "security clearance", "sikkerhedsgodkendelse" or the Danish Defence Intelligence Service, or requires a residence period in NATO/EU (or NATO/EU/MISWG) countries; applies to every company. In the sample: all 75 Terma postings and no others |
| `degree` | not mentioned, computer science, engineering, computer science + engineering, other, no text | which field of education the ad accepts. Computer science: computer science, software engineering, IT, data science, IT vocational. Engineering: electrical, electronics, mechanical, mechatronics, systems, automation, aerospace, materials, production; academy-level technical education (maskinmester, teknolog, electronics technician); the plain word "engineering", also when listed beside business fields. Both named, or "computer engineering" = computer science + engineering. Other: craft trades, business and all other fields, PhD in another field, or a degree with no field. Not mentioned: no requirement, or only "an advantage" / "a plus" / "not required" |
| `is_unsolicited` | true / false | "Uopfordret ansøgning", "Unsolicited application": stored, never counted as a vacancy |

Known traps from the sample:

- Terma's "7 years" belongs to the clearance text (7 years in NATO, EU or MISWG countries), not to experience.
- "Danish locations" or "the Danish market" says nothing about the language.
- "Junior" in a senior ad can mean mentoring juniors.

## Tech stack

Table `posting_stack`: `uid`, `term`, `dictionary_version`; one row per posting and term. It says that the ad names the term, not how often, and not that it is required.

- The dictionary is `stack_dictionary_v2.csv` (258 terms), approved by the Owner. Each row has `term`, `group`, `kind` (`tool`, `general`, `standard`), `regex` and `flags`. The regex is used exactly as given.
- Computed from `postings.text` for IT/CP postings only. A text change or a new dictionary version recomputes it.
- Postings without text are left out of the percentages, and the page says how many postings had text.

## Pages added in v5

- **Cities:** open postings per `city_norm`, with region. Postings without a city form one row, "City not stated".
- **Stack:** tools, general terms and standards are three separate lists and are never ranked together.
- **Sources:** where the data comes from. Public fields only: company, city or region if known, job system in plain words, link to the career page, date of the last good data, status. Never shown: robots.txt exceptions, where a source is collected from, internal reasons and notes.

## Go-live and runs

- On the evening of 31 Dec 2026 the dry-run database is archived and an empty live database starts. If that run does not happen, the first run on or after 1 Jan 2027 does the reset before collecting.
- A reset is possible only while `meta.is_dryrun = 1`; after go-live no job may reset the database.
- A forced run is refused when the previous run was less than 24 hours ago, because two close runs would close postings too early.
- A posting whose company has no complete snapshot in the last run carries the note "data from \<last good date>" wherever it is listed.

## Freeze

From 30 Dec 2026, by decision of the Owner.

| | What | Why |
| --- | --- | --- |
| Hard freeze: no change during 2027 without a new contract version | source list, stored fields, event rules (opened, closed, reopened, repost), Denmark filter, failure rules, 3-day rhythm | what is missed or counted differently cannot be recovered later |
| Soft freeze: may change with the Owner's approval; the whole year is then recomputed | label rules, tech dictionary, important list, priority order, page design | everything is recomputed from stored texts |

Bug fixes are allowed in both. A company added after 1 Jan is counted from its own first snapshot and is marked with that date.

## Snapshots and events

Every 3 days the collector reads every group-A company once. Only a **complete** snapshot counts: the reader answered without error and passed the checks in Failures.

1. **Initial.** All postings in a company's first complete snapshot get `is_initial = true` and are never counted as opened.
2. **Opened.** A posting first seen in a later complete snapshot. Its opening date is `first_seen`; `published_date` is shown beside it when the source gives one.
3. **Closed.** A posting missing from 2 consecutive complete snapshots of its company. `closed_date` is the date of the first of those two. Failed snapshots do not count towards the two.
4. **Back again.** The same `uid` reappearing within 30 days of closing is reopened: `closed_date` is cleared and no new opening is counted.
5. **Repost.** A new `uid` with the same company and `title_norm` as a posting that is open or closed less than 30 days ago gets `repost_of` set and is not counted as opened (the main dashboard's 30-day rule).
6. **Unsolicited** postings are stored but never opened or closed.

Counting on the page:

- Weeks are ISO weeks, Monday to Sunday, Copenhagen time; months and years are calendar ones.
- "New this week" = opened in the last 7 days.
- "Went quiet" (Q5) = no opening for 8 weeks.
- Open and close dates are accurate to about 3 days, because snapshots are 3 days apart.

## Per reader

Each rule below was seen in the fixtures of 4 Dec 2026 (`company_watch_fixtures_2026-12-04.zip`). The parser for a reader is written against its fixture first.

| Reader | Companies | Job ID | Denmark filter | Link | Published date | Work mode | Text |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `sap_xml` | Terma, Bang & Olufsen | `ReqId` | the "Location" filter field = Denmark; its tag number differs per company (Terma `filter4`), so it is set per company | built: `career?company=X&career_ns=job_listing&navBarLevel=JOB_SEARCH&career_job_req_id=ReqId` | `Posted-Date` (DD/MM/YYYY) where given | text | in the feed |
| `sap_sitemap` | Ambu, Grundfos, Demant, Systematic, Vestas, Danfoss, Universal Robots, MiR, Everllence | number at the end of the job URL | Danish city at the start of the URL slug | the sitemap URL | not in the sitemap | text, IT/CP only | title from the URL slug (city and suffix removed); the page is fetched only for IT/CP-looking titles, to get the text |
| `workday` | LEGO, GN (2 sites), Radiometer, Microchip, Maersk Container Industry | the R-number in `bulletFields`, else `externalPath` | `locationsText`; "N Locations" needs the detail call; Danaher filtered to Radiometer | tenant URL + `externalPath` | only "Posted N days ago": not stored, `first_seen` is used | text, IT/CP only | detail call, IT/CP only |
| `rss` | Teamtailor (WS Audiology, Prevas), TalentSoft (LINAK, KK Wind, FORCE), HR-Manager (Weibel, DEIF, SKOV) | the ID in the link | Teamtailor `tt:country`; TalentSoft feed asks for Denmark; HR-Manager has no location: check the text, else `city` empty and a warning | `link` | `pubDate` | Teamtailor `remoteStatus`; others text | `description` |
| `json_api` | Recruitee (Trackman, SOUNDBOKS), Ashby (Teton), SmartRecruiters (BEUMER), Jibe (Schneider), Novo Nordisk's own careers search, Lever | `id` / `req_id` | country field; SmartRecruiters asks `country=dk` | from the feed; Jibe built as `careers.se.com/jobs/{req_id}` | `published_at`, `publishedAt`, `releasedDate`, `posted_date` | Recruitee `remote`/`hybrid`/`on_site`; Ashby `workplaceType`; SmartRecruiters `location.remote`; Jibe text | in the feed; SmartRecruiters needs one call per posting |
| `schema_page` | Gatehouse Satcom | URL slug | `jobLocation` | page URL | `datePosted`, often empty | text | in the JSON-LD block |

Kamstrup is in group C: HR-ON's robots.txt forbids bots. Workday paging repeats postings past `total`: stop at `total` and deduplicate by `externalPath`.

## Failures

No silent green runs: a problem is visible on the page and in the run log, never filled with estimates.

- **Error** (HTTP error, timeout, unreadable answer): the snapshot is incomplete. Nothing is closed; the company shows "data from \<last good date>".
- **Sudden zero**: a company that had postings returns none. Treated as incomplete until the next snapshot also returns zero; then it is accepted and the postings close.
- **Big drop**: more than half of a company's open postings missing at once. Same as a sudden zero: wait one snapshot before closing.
- **Blocked** (HTTP 403 or 429, bot check page): the company is paused and flagged; no retries in the same run.
- **Format change** (a field the parser needs is missing): the run fails loudly for that reader and names the field.
- Three incomplete snapshots in a row turn the company red on the page.
- Every run writes one log line per company: reader, HTTP status, postings found, opened, closed, seconds taken.

## Storage and budget

A run reads 31 companies with about 60–100 requests and 15 MB of downloads; at one request per second that is 2–4 minutes. Estimates from the fixtures, to be measured in the dry run.

| Item | Estimate | Budget |
| --- | --- | --- |
| GitHub Actions | 10 runs a month × 2–4 min = 20–40 min | under 100 min a month (free on standard runners if the repo is public) |
| Database (SQLite) | 1,000–3,000 postings a year; text for postings with feed text plus IT/CP detail text, about 5 KB each, plus text versions: 10–25 MB a year | under 100 MB |
| Raw answers | not kept, except the last answer per reader for debugging |  |
| Dry-run archive | `watch.dryrun-2026.sqlite`, about 2–5 MB, kept on `data-state` and as a GitHub Release asset | |

Politeness: one request at a time per host, a User-Agent with a contact address, no retries after 403 or 429.

## Decisions taken and what waits

| Question | Decision (4 Dec 2026) |
| --- | --- |
| Titles on SAP Career Site Builder sites | from the job URL |
| Security clearance | label and page filter, general text rule for every company |
| "Went quiet" threshold | 8 weeks without an opening |
| New fields | `ad_language` and `work_mode` (4 Dec); `degree` and tech stack (26 Dec) |
| Hosting | separate site on GitHub Pages: `cidesui.github.io/company-watch-denmark` (9 Dec 2026); can be joined with the main dashboard later |
| Extra stored data (10 Dec 2026) | feed text for all postings, raw feed fields, deadline, employment type, city and region, text versions, dry-run archive |
| Recruiter contacts | not collected (10 Dec 2026) |
| City view on the page | data stored now; a table (v5); a map is an idea for a later version |
