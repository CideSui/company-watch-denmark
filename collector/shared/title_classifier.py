"""Cheap title-only IT / Cyber-Physical check for C3 detail-fetch filtering.

Merged from CideSui/nordic-jobs-pipeline (title_rules_v1.json title-v1.3.0 and
JobClassifier.normalizeTitle) and extended to cover all 6 IT/CP role families in
Data Contract v2 (software, embedded, hardware, cyber-physical, test, other IT).
"""

from __future__ import annotations

import html
import re

from collector.shared.title_norm import _GENDER_SUFFIX_RE

_NON_IT_EXCLUSIONS: tuple[str, ...] = (
    # From nordic-jobs-pipeline title_rules_v1.json
    "business developer",
    "business development",
    "affärsutvecklare",
    "verksamhetsutvecklare",
    "fastighetsutvecklare",
    "organisationsutvecklare",
    "kvalitetsutvecklare",
    "produktutvecklare",
    "forretningsutvikler",
    "forretningsudvikler",
    "salgsudvikler",
    "sales engineer",
    "technical sales",
    "pre sales",
    "sales support",
    "säljsupport",
    "account executive",
    "account manager",
    "recruiter",
    "talent acquisition",
    "customer support",
    "kundsupport",
    "kundtjänst",
    "chattsupport",
    "säljare",
    "teknisk säljare",
    "real estate developer",
    "property developer",
    "curriculum developer",
    "systemtekniker cctv",
    "tågledningssystem",
    "utbilda dig",
    "betald utbildning",
    "garanterad anställning",
    "jobbgaranti",
    "utdann deg",
    "betalt utdanning",
    "lønnet utdanning",
    "betalt uddannelse",
    "uddannelse med jobgaranti",
    "utvikler deg",
    "purchasing developer",
    # Danish manufacturing / non-IT exclusions per Data Contract v2
    "nc programmør",
    "nc programmer",
    "cnc",
    "industritekniker",
    "maskinarbejder",
    "værktøjsmager",
    "industrimaler",
    "overfladebehandler",
    "plastmager",
    "lagerarbejder",
    "warehouse assistant",
    "montør",
    "værkstedspraktik",
    "quality engineer",
    "kvalitetsingeniør",
)

_IT_CP_TERMS: tuple[str, ...] = (
    # Software / Data / AI (title_rules_v1.json + Data Contract v2)
    "software",
    "backend",
    "back end",
    "frontend",
    "front end",
    "fullstack",
    "full stack",
    "devops",
    "devsecops",
    "devex",
    "site reliability",
    "sre",
    "platform engineer",
    "platform architect",
    "cloud engineer",
    "cloud architect",
    "cloud",
    "data engineer",
    "data scientist",
    "data analyst",
    "data analysis",
    "dataingeniør",
    "dataanalytiker",
    "machine learning",
    "ml engineer",
    "ai engineer",
    "ai architect",
    "ai research",
    "web developer",
    "webudvikler",
    "mobile developer",
    "ios developer",
    "android developer",
    "java",
    "python",
    "c++",
    "c#",
    "dotnet",
    "golang",
    "rust",
    "react",
    "angular",
    "node",
    "php",
    "udvikler",
    "utvecklare",
    "utvikler",
    "programmør",
    "programmer",
    "programmerare",
    "programmerer",
    "solution architect",
    "solutions architect",
    "enterprise architect",
    "it architect",
    "it arkitekt",
    "systemarkitekt",
    "løsningsarkitekt",
    "scrum master",
    "tech lead",
    "product owner",
    "analytics engineer",
    "bi developer",
    # Embedded
    "embedded",
    "indlejret",
    "indlejrede",
    "inbyggda system",
    "inbyggd mjukvara",
    "innebygde systemer",
    "firmware",
    "fpga",
    "asic",
    "dsp",
    "rtos",
    "microcontroller",
    # Hardware (electronics, RF, power electronics, acoustics)
    "hardware",
    "hårdvara",
    "hårdvaru",
    "electronics",
    "elektronik",
    "elektronikingeniør",
    "elektroniktekniker",
    "electrical design",
    "electrical power",
    "power electronics",
    "rf engineer",
    "rf design",
    "pcb",
    "acoustic",
    "acoustics",
    "audio engineer",
    "battery",
    "imaging engineer",
    "sensor",
    # Cyber-physical (systems engineering, robotics, automation, control)
    "systems engineer",
    "system engineer",
    "systems engineering",
    "system engineering",
    "cyber physical",
    "robotics",
    "robotik",
    "automation engineer",
    "automation system",
    "automationsingeniør",
    "automasjonsingeniør",
    "plc",
    "control engineer",
    "controls engineer",
    "mechatronics",
    "mekatronik",
    "iot",
    "field service engineer",
    "hotline engineer",
    "cts",
    # Test (software testing, QA, test automation, verification)
    "test engineer",
    "testingeniør",
    "testingenjör",
    "test automation",
    "testautomatisering",
    "testautomatiserare",
    "automation tester",
    "test systems",
    "test manager",
    "testmanager",
    "testledare",
    "testleder",
    "software tester",
    "mjukvarutestare",
    "qa engineer",
    "verification engineer",
    "validation engineer",
    # Other IT (IT ops, databases, infosec, business systems)
    "it operations",
    "it support",
    "it supporter",
    "supporttekniker",
    "helpdesk",
    "help desk",
    "servicedesk",
    "service desk",
    "brugerstøtte",
    "system administrator",
    "sysadmin",
    "systemadministrator",
    "systemadministratör",
    "database administrator",
    "dba",
    "network engineer",
    "netværksingeniør",
    "netværkstekniker",
    "information security",
    "informationssikkerhed",
    "informationssäkerhet",
    "cybersecurity",
    "cyber security",
    "cybersikkerhed",
    "cybersäkerhet",
    "security engineer",
    "it security",
    "it sikkerhed",
    "it consultant",
    "it konsulent",
    "it specialist",
    "it technician",
    "it project manager",
    "it manager",
    "erp",
    "sap consultant",
    "business central",
    "finance systems",
    "business systems",
    "configuration management",
    "support administrator",
    "service owner",
)


def _normalize_for_match(raw_title: str) -> str:
    text = html.unescape(raw_title or "").lower().strip()
    text = _GENDER_SUFFIX_RE.sub(" ", text)
    chars: list[str] = []
    for ch in text:
        if ch.isalnum() or (ch in ("+", "#") and chars and chars[-1].isalnum()):
            chars.append(ch)
        else:
            chars.append(" ")
    return " ".join("".join(chars).split())


def _compile_phrase_pattern(terms: tuple[str, ...]) -> re.Pattern[str]:
    escaped = sorted((re.escape(t) for t in terms), key=len, reverse=True)
    # Use whitespace/start/end boundaries so tokens like c++ and c# match cleanly.
    return re.compile(r"(?:^|\s)(?:" + "|".join(escaped) + r")(?=$|\s)")


_EXCLUSION_RE = _compile_phrase_pattern(_NON_IT_EXCLUSIONS)
_IT_CP_RE = _compile_phrase_pattern(_IT_CP_TERMS)


def is_it_cp_title(raw_title: str) -> bool:
    """Return True if raw_title looks like an IT or cyber-physical role (C3 gate)."""
    norm = _normalize_for_match(raw_title)
    if not norm:
        return False
    if _EXCLUSION_RE.search(norm):
        return False
    return bool(_IT_CP_RE.search(norm))
