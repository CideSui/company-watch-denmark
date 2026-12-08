# Company Watch Denmark — fixtures, 4 Dec 2026

One real response per way of reading (and per JSON vendor), saved unchanged, byte for byte, from the public endpoints. Use them to write and test parsers before any live call. Checksums: SHA256SUMS.txt.

Saved with the Claude desktop app's built-in browser on 4 Dec 2026; times are UTC (when the file was written to disk, within about a minute of the request).

| File | Reader | Company | Request | Saved (UTC) | Content check |
| --- | --- | --- | --- | --- | --- |
| sap_xml_terma.xml | SAP XML | Terma | GET https://career5.successfactors.eu/career?company=termaas&career_ns=job_listing_summary&resultType=XML | 19:43 | 102 <Job> elements; tags JobTitle, Job-Description, ReqId, Posted-Date (DD/MM/YYYY), filter1/4/5/6 = full time, country, seniority, city. No job URL: build it from ReqId |
| sap_sitemap_ambu.xml | SAP sitemap + pages | Ambu | GET https://jobs.ambu.com/sitemap.xml | 19:44 | 157 job URLs; every lastmod is 2026-11-28 (freshness to be tested in the dry run) |
| sap_page_ambu.html | SAP sitemap + pages | Ambu | GET https://jobs.ambu.com/job/Ballerup-Embedded-Software-Developer-%28Embedded-Linux%29-1/1460162033/ | 19:44 | one job page (Embedded Software Developer, Ballerup) |
| workday_list_lego.json | Workday API | LEGO | POST https://lego.wd103.myworkdayjobs.com/wday/cxs/lego/LEGO_External/jobs, body {"appliedFacets":{},"limit":20,"offset":0,"searchText":""} | 19:44 | first page of 20; "total" field; paging past total repeats jobs |
| workday_job_lego.json | Workday API | LEGO | GET https://lego.wd103.myworkdayjobs.com/wday/cxs/lego/LEGO_External/job/Billund-Project-House/Software-Engineer--C---BLE-Native-_0000040330 | 19:46 | one job detail (Software Engineer C++/BLE/Native) |
| rss_teamtailor_wsa.xml | RSS | WS Audiology | GET https://careersemea.wsa.com/jobs.rss | 19:46 | 62 items; location in tt:locations |
| rss_talentsoft_force.xml | RSS | FORCE Technology | GET https://forcetechnology-career.talent-soft.com/handlers/offerRss.ashx?LCID=2057&Rss_JobCountry=68 | 19:47 | 3 items (Denmark filter); location only in the title |
| rss_hrmanager_skov.xml | RSS | SKOV | GET https://api.hr-manager.net/JobPortal.svc/skov/PositionList/rss/?protype=RecruitmentProject&incads=True&uiculture=en | 19:48 | 8 items |
| json_recruitee_soundboks.json | JSON API | SOUNDBOKS | GET https://careers.soundboks.com/api/offers/ | 19:47 | 4 offers; published_at, salary fields |
| json_ashby_teton.json | JSON API | Teton.ai | GET https://api.ashbyhq.com/posting-api/job-board/teton | 19:48 | 39 jobs, all countries; publishedAt, descriptionPlain |
| json_smartrecruiters_beumer.json | JSON API | BEUMER Group | GET https://api.smartrecruiters.com/v1/companies/BEUMERGroup1/postings?limit=100&country=dk | 19:48 | 14 Danish postings; releasedDate. Descriptions need one more call per posting |
| json_jibe_schneider.json | JSON API | Schneider Electric | GET https://careers.se.com/api/jobs?location=Denmark&limit=100 | 19:48 | 18 jobs (location search, includes some outside Denmark: filter by country) |
| schemaorg_page_gatehouse.html | schema.org on page | Gatehouse Satcom | GET https://career.hitalento.com/gatehouse-satcom/job/senior-system-administrator/ | 19:48 | one JobPosting block; datePosted is empty |

Notes
- robots.txt: career5.successfactors.eu (Terma, Novo Nordisk, Bang & Olufsen) and HR-Manager disallow bots. Collected under the Owner's documented exception (decisions D10 and D13): one request per 3 days, contact in the User-Agent, stop if blocked.
- Not covered: Kamstrup (HR-ON was down for maintenance on 4 Dec).
