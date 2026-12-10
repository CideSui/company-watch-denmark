# Company Watch Denmark — data contract v2

Dec 4, 2026 · @Dmytro Vasyliuk

This contract fixes what Company Watch stores and how it counts. The collector, the labels and the page must follow it; a change needs the Owner's approval and a new version.

## Changes from v1

- New posting field `work_mode`: remote, hybrid, on-site, not stated, no text.
- `ad_language` is a column of its own in the labelled sample (it was hidden in the evidence notes).
- `security_clearance` is set by a general text rule for every company, not only Terma; it is a label and a page filter.
- The `test` family includes software testing and QA; manufacturing quality roles are non-IT.
- SAP Career Site Builder titles come from the job URL; no extra page fetch for the title.
- "Went quiet" stays at 8 weeks. Degree waits for v2 of the project.

## Company record

One row per watchlist company, in `companies.yaml` in the repo. The Owner edits it; the collector never writes to it. Changes are logged in `CHANGELOG.md`.

| Field | Example | Rule |
| --- | --- | --- |
| `id` | `terma` | lower-case slug, never reused |
| `name` | Terma | as shown on the page |
| `group` | A | A = collected, C = paused until the January review |
| `important` | true | shown underlined and first on the page |
| `reader` | `sap_xml` | one of: `sap_xml`, `sap_sitemap`, `workday`, `rss`, `json_api`, `schema_page` |
| `vendor` | SuccessFactors classic | for `rss` and `json_api`: teamtailor, talentsoft, hr\_manager, recruitee, ashby, smartrecruiters, jibe |
| `source` | `{company: termaas}` | what the reader needs: company ID, tenant + sites, feed URL |
| `brand_filter` | `/MiR/` | only when one source serves two rows (Teradyne) |
| `robots_exception` | true | D10/D13: Terma, Novo Nordisk, Bang & Olufsen, HR-Manager companies |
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
| `text` | text or null | full ad text, PII-scrubbed; stored only for IT/CP role families |
| `salary_text` | text or null | the sentence that states pay, only when stated |
| labels |  | see Labels |
| `labels_version` | text | version of the rules that set the labels |

In the sample of 154: work mode came from a job-system field for 26 postings and from the text for 60 (mostly Terma's "work from home up to two days per week"); 54 say nothing.

## Labels

Set by rules from the title and text, measured against the hand-labelled sample (154 postings, Sheet "Company Watch Denmark — labelled sample", checked by the Owner on 4 Dec 2026). Target: 90% agreement with the sample for each label.

| Label | Values | Rule |
| --- | --- | --- |
| `role_family` | software, embedded, hardware, cyber-physical, test, other IT, non-IT | software: applications, backend, frontend, platform, DevOps, data, AI. embedded: software inside a device (firmware, embedded Linux, FPGA, DSP). hardware: electronics, RF, power electronics, acoustics. cyber-physical: the whole system of software, electronics and the physical world (systems engineering, robotics, automation, control). test: software testing, QA, test automation, verification. other IT: IT operations, databases, information security, business systems. non-IT: everything else, including mechanical engineering and manufacturing quality ("Quality Engineer" on a production line is non-IT) |
| `level` | student, intern, graduate, junior, mid, senior, lead | title words first (Student, Intern, Senior, Advanced, Experienced, Lead, Head, Director), then years asked; a company's own tag (Terma's seniority) is a hint only |
| `danish` | required, plus, not required, not stated, no text | an ad written in Danish counts as required unless it says Danish is only a plus |
| `security_clearance` | yes / no / no text | yes when the text mentions "security clearance", "sikkerhedsgodkendelse" or the Danish Defence Intelligence Service; applies to every company. In the sample: all 75 Terma postings and no others |
| `is_unsolicited` | true / false | "Uopfordret ansøgning", "Unsolicited application": stored, never counted as a vacancy |

Known traps from the sample:

- Terma's "7 years" belongs to the clearance text (7 years in NATO, EU or MISWG countries), not to experience.
- "Danish locations" or "the Danish market" says nothing about the language.
- "Junior" in a senior ad can mean mentoring juniors.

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
| `sap_xml` | Terma, Novo Nordisk, Bang & Olufsen | `ReqId` | the "Location" filter field = Denmark; its tag number differs per company (Terma `filter4`, Novo `filter7`), so it is set per company | built: `career?company=X&career_ns=job_listing&navBarLevel=JOB_SEARCH&career_job_req_id=ReqId` | `Posted-Date` (DD/MM/YYYY) where given; Novo has none | text | in the feed |
| `sap_sitemap` | Ambu, Grundfos, Demant, Systematic, Vestas, Danfoss, Universal Robots, MiR, Everllence | number at the end of the job URL | Danish city at the start of the URL slug | the sitemap URL | not in the sitemap | text, IT/CP only | title from the URL slug (city and suffix removed); the page is fetched only for IT/CP-looking titles, to get the text |
| `workday` | LEGO, GN (2 sites), Radiometer, Microchip, Maersk Container Industry | the R-number in `bulletFields`, else `externalPath` | `locationsText`; "N Locations" needs the detail call; Danaher filtered to Radiometer | tenant URL + `externalPath` | only "Posted N days ago": not stored, `first_seen` is used | text, IT/CP only | detail call, IT/CP only |
| `rss` | Teamtailor (WS Audiology, Prevas), TalentSoft (LINAK, KK Wind, FORCE), HR-Manager (Weibel, DEIF, SKOV) | the ID in the link | Teamtailor `tt:country`; TalentSoft feed asks for Denmark; HR-Manager has no location: check the text, else `city` empty and a warning | `link` | `pubDate` | Teamtailor `remoteStatus`; others text | `description` |
| `json_api` | Recruitee (Trackman, SOUNDBOKS), Ashby (Teton), SmartRecruiters (BEUMER), Jibe (Schneider) | `id` / `req_id` | country field; SmartRecruiters asks `country=dk` | from the feed; Jibe built as `careers.se.com/jobs/{req_id}` | `published_at`, `publishedAt`, `releasedDate`, `posted_date` | Recruitee `remote`/`hybrid`/`on_site`; Ashby `workplaceType`; SmartRecruiters `location.remote`; Jibe text | in the feed; SmartRecruiters needs one call per posting |
| `schema_page` | Gatehouse Satcom | URL slug | `jobLocation` | page URL | `datePosted`, often empty | text | in the JSON-LD block |

Kamstrup (HR-ON, JSON) is pending: its service was down on 4 Dec. Workday paging repeats postings past `total`: stop at `total` and deduplicate by `externalPath`.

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
| Database (SQLite) | 1,000–3,000 postings a year; text for IT/CP only, about 5 KB each: 5–15 MB a year | under 100 MB |
| Raw answers | not kept, except the last answer per reader for debugging |  |

Politeness: one request at a time per host, a User-Agent with a contact address, no retries after 403 or 429.

## Decisions taken and what waits

| Question | Decision (4 Dec 2026) |
| --- | --- |
| Titles on SAP Career Site Builder sites | from the job URL |
| Security clearance | label and page filter, general text rule for every company |
| "Went quiet" threshold | 8 weeks without an opening |
| New fields | `ad_language` and `work_mode` now; degree in v2 of the project |
| Hosting | open (D14): likely a separate repo published as a section of the Owner's GitHub Pages site (`<user>.github.io/<repo>`); decided after step 8 |
