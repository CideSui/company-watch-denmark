"""General rule-based posting labeller (Data Contract v2).

All rules are general domain, language, and markup patterns — never lookups by
uid, title, or company id against tests/labels_sample.csv.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass

from collector.shared.title_norm import _GENDER_SUFFIX_RE

LABELS_VERSION = "labels-v1.3.0"


@dataclass(frozen=True)
class PostingLabels:
    """Computed Data Contract v5 labels for a single posting."""

    role_family: str
    level: str
    danish: str
    security_clearance: str
    is_unsolicited: bool
    work_mode: str
    work_mode_source: str | None
    ad_language: str
    degree: str = "not mentioned"


# ---------------------------------------------------------------------------
# 1. Unsolicited applications
# ---------------------------------------------------------------------------
_UNSOLICITED_RE = re.compile(
    r"\b(?:"
    r"uopfordret(?:e)?|"
    r"unsolicited(?:\s+application)?|"
    r"open\s+application|"
    r"spontaneous\s+application|"
    r"general\s+application|"
    r"talent\s+pool"
    r")\b",
    re.IGNORECASE,
)


def is_unsolicited(title: str, text: str | None = None) -> bool:
    """Return True if the posting is an unsolicited/open application."""
    if _UNSOLICITED_RE.search(title or ""):
        return True
    # Only check the opening of text when title is very generic, to avoid false positives
    # in boilerplate ("you can also send an unsolicited application").
    if text and re.match(r"^\s*(?:uopfordret|unsolicited|open\s+application)\b", text, re.IGNORECASE):
        return True
    return False


# ---------------------------------------------------------------------------
# 2. Ad language ('da' | 'en' | 'no text')
# ---------------------------------------------------------------------------
_DA_STOP_RE = re.compile(
    r"\b(?:"
    r"og|at|det|en|et|til|af|med|som|på|for|er|har|vi|du|kan|vil|blive|vores|"
    r"arbejde|stilling|ansøgning|erfaring|søger|dig|hos|dansk|kvalifikationer|opgaver"
    r")\b",
    re.IGNORECASE,
)
_EN_STOP_RE = re.compile(
    r"\b(?:"
    r"the|and|to|of|in|for|with|you|we|our|will|are|have|this|your|work|"
    r"experience|team|role|skills|apply|position|requirements|responsibilities|about"
    r")\b",
    re.IGNORECASE,
)


def detect_ad_language(text: str | None) -> str:
    """Detect whether ad text is Danish ('da'), English ('en'), or missing ('no text')."""
    if not text or not text.strip():
        return "no text"
    da_hits = len(_DA_STOP_RE.findall(text))
    en_hits = len(_EN_STOP_RE.findall(text))
    # Weight Danish diacritics lightly to break ties on short ads.
    da_chars = sum(1 for ch in text.lower() if ch in "æøå")
    if da_hits + (1 if da_chars >= 3 else 0) > en_hits:
        return "da"
    return "en"


# ---------------------------------------------------------------------------
# 3. Security clearance ('yes' | 'no' | 'no text')
# ---------------------------------------------------------------------------
_CLEARANCE_RE = re.compile(
    r"\b(?:"
    r"security\s+clear(?:ed|ance)|"
    r"sikkerhedsgodkend(?:t|else|es)|"
    r"nato\s+(?:secret|clearance)|"
    r"secret\s+clearance|"
    r"obtain\s+(?:and\s+maintain\s+)?(?:a\s+)?(?:security\s+)?clearance|"
    r"security\s+vetting"
    r")\b",
    re.IGNORECASE,
)

# Round 6 D: NATO/EU/MISWG residence-period barrier (English & Danish), e.g.:
# "resided in a NATO and/or EU country for the past seven years",
# "stayed within NATO/EU/MISWG countries for the last 7 years",
# "opholdt dig i NATO/EU/MISWG i de sidste 7 år".
_RESIDENCE_VERB_RE = r"(?:reside[sd]?|stay(?:ed)?|live[sd]?|ophold(?:t|e)?|boet)"
_NATO_EU_RE = r"(?:NATO|EU(?:\s*/\s*MISWG)?|MISWG)"
_YEARS_NUM_RE = r"(?:\d+|five|six|seven|eight|nine|ten|fem|seks|syv|otte|ni|ti)\s*(?:\+?\s*)?(?:years?|år)"
_NATO_EU_RESIDENCE_RE = re.compile(
    rf"(?:\b{_RESIDENCE_VERB_RE}\b[^.\n]{{0,120}}\b{_NATO_EU_RE}\b[^.\n]{{0,80}}\b{_YEARS_NUM_RE}\b"
    rf"|\b{_NATO_EU_RE}\b[^.\n]{{0,80}}\b{_RESIDENCE_VERB_RE}\b[^.\n]{{0,80}}\b{_YEARS_NUM_RE}\b"
    rf"|\b{_YEARS_NUM_RE}\b[^.\n]{{0,80}}\b{_NATO_EU_RE}\b[^.\n]{{0,80}}\b{_RESIDENCE_VERB_RE}\b)",
    re.IGNORECASE,
)


def detect_security_clearance(text: str | None) -> str:
    """Detect whether ad text requires/mentions security clearance or NATO/EU residence."""
    if not text or not text.strip():
        return "no text"
    if _CLEARANCE_RE.search(text) or _NATO_EU_RESIDENCE_RE.search(text):
        return "yes"
    return "no"


# ---------------------------------------------------------------------------
# 4. Work mode ('remote' | 'hybrid' | 'on-site' | 'not stated' | 'no text')
# ---------------------------------------------------------------------------
_HYBRID_RE = re.compile(
    r"\b(?:"
    r"hybrid|"
    r"work(?:ing)?\s+from\s+home|"
    r"hjemmearbejde|"
    r"hjemmearbejdsplads|"
    r"arbejde\s+hjemmefra|"
    r"hjemmearbejdsdage|"
    r"home\s+office|"
    r"remote\s+work\s+up\s+to|"
    r"partially\s+remote|"
    r"delvist\s+hjemmearbejde|"
    r"days?\s+(?:a\s+week\s+)?(?:from|at)\s+home|"
    r"fleksib(?:le|el)\s+(?:arbejdsplads|hjemmearbejde|working\s+hours\s+and\s+work\s+from\s+home)"
    r")\b",
    re.IGNORECASE,
)
_REMOTE_RE = re.compile(
    r"\b(?:fully\s+remote|100%\s*remote|remote\s+first|remote-first|work\s+remotely|full\s+remote)\b",
    re.IGNORECASE,
)
_ONSITE_RE = re.compile(
    r"\b(?:"
    r"100%\s*on[- ]?site|"
    r"full[- ]?time\s+on[- ]?site|"
    r"fully\s+on[- ]?site|"
    r"on[- ]?site\s+only|"
    r"on[- ]?site\s+(?:role|position|work)|"
    r"working\s+side\s+by\s+side|"
    r"fysisk\s+fremmøde|"
    r"daglig\s+gang\s+på"
    r")\b",
    re.IGNORECASE,
)


def detect_work_mode(
    text: str | None,
    *,
    feed_work_mode: str | None = None,
    feed_work_mode_source: str | None = None,
) -> tuple[str, str | None]:
    """Determine work_mode, giving feed markup priority over text."""
    if feed_work_mode_source == "feed" and feed_work_mode in {"remote", "hybrid", "on-site"}:
        return (feed_work_mode, "feed")
    if not text or not text.strip():
        return ("no text", None)
    if _HYBRID_RE.search(text):
        return ("hybrid", "text")
    if _REMOTE_RE.search(text):
        return ("remote", "text")
    if _ONSITE_RE.search(text):
        return ("on-site", "text")
    return ("not stated", None)


# ---------------------------------------------------------------------------
# 5. Danish language requirement ('required' | 'plus' | 'not required' | 'not stated' | 'no text')
# ---------------------------------------------------------------------------
# Trap 2: Strip geographic/cultural phrases like "Danish locations" or "Danish defense"
# before checking language requirements.
_DANISH_GEO_PHRASES_RE = re.compile(
    r"\b(?:the\s+)?danish\s+(?:"
    r"locations?|market|defen[cs]e|armed\s+forces|company|companies|culture|"
    r"society|authorities|law|standards?|flag|headquarters|subsidiary|"
    r"customers?|partners?|clients?|team|office|offices|sites?|sites|borders?|"
    r"industry|sector|government|ministry|navy|army|air\s+force|citizenship|"
    r"residents?|residency|tax|payroll|holidays?|benefits?"
    r")\b",
    re.IGNORECASE,
)

_DANISH_NOT_REQUIRED_RE = re.compile(
    r"(?:"
    r"\bno\s+danish\s+(?:is\s+)?required\b|"
    r"\bdanish\s+(?:is\s+)?not\s+(?:a\s+)?requir(?:ed|ement)\b|"
    r"\bnot\s+require[sd]?\s+(?:to\s+speak\s+)?danish\b|"
    r"\bwithout\s+(?:speaking|knowing)\s+danish\b|"
    r"\bdon['’]?t\s+need\s+(?:to\s+speak\s+)?danish\b|"
    r"\bdo\s+not\s+need\s+(?:to\s+speak\s+)?danish\b|"
    r"\bno\s+prior\s+(?:knowledge\s+of\s+)?danish\b|"
    r"\bdansk\s+er\s+ikke\s+et\s+krav\b|"
    r"\bikke\s+et\s+krav\s+at\s+(?:du\s+)?(?:taler|kan)\s+dansk\b"
    r")",
    re.IGNORECASE,
)

_DANISH_PLUS_RE = re.compile(
    r"(?:"
    r"\bdanish\s+(?:language\s+)?(?:is|would\s+be)\s+(?:a\s+plus|an\s+advantage|beneficial|helpful|nice\s+to\s+have|preferred|desirable)\b|"
    r"\bknowledge\s+of\s+danish\s+(?:is|would\s+be)\s+(?:a\s+plus|an\s+advantage|beneficial)\b|"
    r"\bdanish\s+skills?\s+(?:are|is|would\s+be)\s+(?:a\s+plus|an\s+advantage|beneficial|preferred)\b|"
    r"\b(?:advantageous|beneficial|a\s+plus|preferred|bonus)\s+(?:if\s+you\s+speak|to\s+know|with)\s+danish\b|"
    r"\b(?:speak|speaking|know|knowledge\s+of)\s+danish\s+is\s+(?:a\s+plus|an\s+advantage|a\s+bonus)\b|"
    r"\b(?:willing(?:ness)?\s+to\s+learn|open\s+to\s+learning)\s+danish\b|"
    r"\bdansk\s+er\s+en\s+fordel\b|"
    r"\ben\s+fordel\s+men\s+ikke\s+et\s+krav\b"
    r")",
    re.IGNORECASE,
)

_DANISH_REQUIRED_RE = re.compile(
    r"(?:"
    r"\bfluent\s+(?:in\s+)?(?:written\s+and\s+spoken\s+)?(?:english\s+and\s+)?danish\b|"
    r"\bfluency\s+in\s+(?:both\s+)?(?:english\s+and\s+)?danish\b|"
    r"\bproficien(?:t|cy)\s+in\s+(?:both\s+)?(?:english\s+and\s+)?danish\b|"
    r"\bspeak\s+and\s+(?:write|understand)\s+(?:both\s+)?(?:english\s+and\s+)?danish\b|"
    r"\bwritten\s+and\s+(?:spoken|verbal)\s+(?:english\s+and\s+)?danish\b|"
    r"\bcommand\s+of\s+(?:both\s+)?(?:english\s+and\s+)?danish\b|"
    r"\bcommunicate\s+(?:effectively\s+)?in\s+(?:both\s+)?(?:english\s+and\s+)?danish\b|"
    r"\bdanish\s+(?:and\s+english\s+)?(?:is|are)\s+required\b|"
    r"\bdanish\s+(?:language\s+)?skills?\s+(?:are|is)\s+required\b|"
    r"\bmust\s+(?:speak|know|master)\s+danish\b|"
    r"\brequires?\s+(?:fluency\s+in\s+|proficiency\s+in\s+)?danish\b|"
    r"\bfluent\s+danish\b|"
    r"\bstrong\s+danish\b|"
    r"\bdansk\s+i\s+skrift\s+og\s+tale\b|"
    r"\bflydende\s+(?:i\s+)?dansk\b|"
    r"\bbehersker\s+dansk\b"
    r")",
    re.IGNORECASE,
)


def detect_danish(text: str | None, ad_language: str) -> str:
    """Determine Danish language requirement from text and ad_language."""
    if not text or not text.strip():
        return "no text"

    cleaned = _DANISH_GEO_PHRASES_RE.sub(" ", text)

    # Trap 4: Danish-language ads imply Danish is required unless explicitly waived/plus.
    if ad_language == "da":
        if _DANISH_NOT_REQUIRED_RE.search(cleaned):
            return "not required"
        if _DANISH_PLUS_RE.search(cleaned):
            return "plus"
        return "required"

    if _DANISH_NOT_REQUIRED_RE.search(cleaned):
        return "not required"
    if _DANISH_PLUS_RE.search(cleaned):
        return "plus"
    if _DANISH_REQUIRED_RE.search(cleaned):
        return "required"
    return "not stated"


# ---------------------------------------------------------------------------
# 6. Level ('student' | 'intern' | 'graduate' | 'junior' | 'mid' | 'senior' | 'lead' | 'n/a')
# ---------------------------------------------------------------------------
# Trap 1: Residence-period clearance phrases must never trigger senior experience-years rules.
_RESIDENCE_YEARS_RE = re.compile(
    r"(?:"
    r"(?:reside[sd]?|lived|living|resident|domiciled)\s+in\s+(?:denmark|danmark|the\s+eu|nato)[^.\n]{0,80}?\d+\+?\s*years?|"
    r"(?:past|last|previous|consecutive|minimum\s+of)\s+\d+\+?\s*(?:consecutive\s+)?years?[^.\n]{0,80}?(?:denmark|danmark|residen|clearance|sikkerhedsgodkend)|"
    r"\d+\+?\s*(?:consecutive\s+)?years?[^.\n]{0,60}?(?:residen|lived\s+in\s+denmark|boet\s+i\s+danmark|security\s+clearance|sikkerhedsgodkend)"
    r")",
    re.IGNORECASE,
)

# Trap 3: Mentoring/supervising junior staff must never downgrade a senior/lead ad to junior.
_MENTORING_JUNIOR_RE = re.compile(
    r"\b(?:mentor(?:ing)?|coach(?:ing)?|guid(?:e|ing)|supervis(?:e|ing)|support(?:ing)?|lead(?:ing)?|train(?:ing)?|develop(?:ing)?)"
    r"\s+(?:our\s+|more\s+|other\s+)?(?:junior|student|intern|graduate)s?(?:\s+(?:engineers?|developers?|colleagues?|staff|team\s+members?))?\b",
    re.IGNORECASE,
)

_TITLE_INTERN_RE = re.compile(
    r"(?:\b(?:intern|internship|elev|apprentice|thesis|specialestuderende|bachelor\s+project|master\s+thesis)\b|praktikant\b|praktik\b)",
    re.IGNORECASE,
)
_TITLE_STUDENT_RE = re.compile(
    r"(?:\b(?:student\s+worker|student\s+assistant|working\s+student|studiejob|part[- ]?time\s+student|student\s+helper|student)\b|studentermedhjælper\b|studentermedarbejder\b)",
    re.IGNORECASE,
)
_TITLE_GRADUATE_RE = re.compile(
    r"\b(?:graduate\w*|graduat\w*|new\s+grad|nyuddannet)\b",
    re.IGNORECASE,
)
_TITLE_LEAD_RE = re.compile(
    r"\b(?:"
    r"tech\s+lead|team\s+lead|technical\s+lead|segment\s+leader|"
    r"lead\s+(?:engineer|developer|architect|specialist|consultant|scientist|analyst|designer|software|systems|test|qa|hardware|embedded|mechanical)|"
    r"head\s+of|director|vp|vice\s+president|chief\s+\w+|cto|cio|ciso|ceo|"
    r"(?:engineering|it|software|development|test|qa|test\s+systems|department|technical|people|program)\s+manager|"
    r"(?:lead|chief|principal)\s+(?:software|solutions?|solution|enterprise|system|systems|cloud|platform|it|security|data)?\s*(?:architect|arkitekt)"
    r")\b",
    re.IGNORECASE,
)
_TITLE_SENIOR_RE = re.compile(
    r"\b(?:"
    r"senior|sr\.?|advanced|experienced|staff\s+(?:engineer|developer|architect|scientist)|principal|"
    r"(?:software|solutions?|solution|enterprise|system|systems|cloud|platform|it|security|data)\s+(?:architect|arkitekt)|"
    r"systemarkitekt|løsningsarkitekt|it\s+arkitekt"
    r")\b",
    re.IGNORECASE,
)
_TITLE_JUNIOR_RE = re.compile(
    r"\b(?:junior|jr\.?|entry[- ]?level|associate\s+(?:engineer|developer|consultant|analyst|specialist|project\s+manager|manager))\b",
    re.IGNORECASE,
)

_TEXT_SENIOR_YEARS_RE = re.compile(
    r"\b(?:[6-9]|1\d)\+?\s*years?\s+(?:of\s+)?(?:relevant\s+|professional\s+|industry\s+|work\s+|software\s+|engineering\s+)?experience\b"
    r"|\b(?:at\s+least|minimum(?:\s+of)?)\s+(?:[6-9]|1\d)\s*years?\s+(?:of\s+)?experience\b",
    re.IGNORECASE,
)
_TEXT_LEAD_RE = re.compile(
    r"\b(?:direct\s+reports|people\s+management|line\s+manager)\b",
    re.IGNORECASE,
)
_TEXT_INTERN_RE = re.compile(
    r"\b(?:as\s+an?\s+intern|internship\s+(?:position|program|programme)|som\s+praktikant|praktikophold)\b",
    re.IGNORECASE,
)
_TEXT_STUDENT_RE = re.compile(
    r"\b(?:student\s+worker|studentermedhjælper|studiejob|studerende\s+til)\b",
    re.IGNORECASE,
)
_TEXT_GRADUATE_RE = re.compile(
    r"\bgraduate\s+program(?:me)?\b",
    re.IGNORECASE,
)


def detect_level(
    title: str,
    text: str | None,
    *,
    is_unsolicited_flag: bool,
    seniority_hint: str | None = None,
) -> str:
    """Classify seniority level, checking title first, then markup hint and text."""
    if is_unsolicited_flag:
        return "n/a"

    t = title or ""
    # Title-first checks (most specific non-experienced roles first).
    if _TITLE_INTERN_RE.search(t):
        return "intern"
    if _TITLE_STUDENT_RE.search(t):
        return "student"
    if _TITLE_GRADUATE_RE.search(t):
        return "graduate"
    if _TITLE_JUNIOR_RE.search(t):
        return "junior"
    # A3: "Lead" as the first word or last word of a title -> lead (unless senior/junior already matched,
    # e.g. "Lead Data Engineer", "Lead System Engineer", "Technical Defense Systems Lead").
    if re.search(r"^\s*lead\b|\blead\s*$", t, re.IGNORECASE):
        return "lead"
    if _TITLE_SENIOR_RE.search(t):
        return "senior"
    if _TITLE_LEAD_RE.search(t):
        return "lead"

    # Feed markup seniority hint (e.g. Terma filter5, SmartRecruiters experienceLevel).
    hint = (seniority_hint or "").strip().lower()
    if hint:
        if "intern" in hint:
            return "intern"
        if "student" in hint:
            return "student"
        if "graduate" in hint:
            return "graduate"
        if "entry" in hint or "junior" in hint:
            return "junior"
        if "director" in hint or "executive" in hint:
            return "lead"
        # Note: "Mid-Senior Level" in SAP covers both mid and senior, so fall through to text.

    # Text fallback after stripping residence-years (Trap 1) and mentoring-juniors (Trap 3).
    if text and text.strip():
        cleaned = _RESIDENCE_YEARS_RE.sub(" ", text)
        cleaned = _MENTORING_JUNIOR_RE.sub(" ", cleaned)
        if _TEXT_INTERN_RE.search(cleaned):
            return "intern"
        if _TEXT_STUDENT_RE.search(cleaned):
            return "student"
        if _TEXT_GRADUATE_RE.search(cleaned):
            return "graduate"
        if _TEXT_LEAD_RE.search(cleaned):
            return "lead"
        if _TEXT_SENIOR_YEARS_RE.search(cleaned):
            return "senior"

    return "mid"


# ---------------------------------------------------------------------------
# 7. Role family ('software'|'embedded'|'hardware'|'cyber-physical'|'test'|'other IT'|'non-IT')
# ---------------------------------------------------------------------------
def _norm_match(raw: str) -> str:
    s = html.unescape(raw or "").lower().strip()
    s = _GENDER_SUFFIX_RE.sub(" ", s)
    chars: list[str] = []
    for ch in s:
        if ch.isalnum() or (ch in ("+", "#") and chars and chars[-1].isalnum()):
            chars.append(ch)
        else:
            chars.append(" ")
    return " ".join("".join(chars).split())


def _compile_terms(terms: tuple[str, ...]) -> re.Pattern[str]:
    escaped = sorted((re.escape(t) for t in terms), key=len, reverse=True)
    return re.compile(r"(?:^|\s)(?:" + "|".join(escaped) + r")(?=$|\s)")


# Trap 5 & general non-IT exclusions (manufacturing, mechanical, commercial, corporate).
_NON_IT_TITLE_RE = _compile_terms(
    (
        "quality engineer",
        "kvalitetsingeniør",
        "supplier quality",
        "manufacturing quality",
        "process quality",
        "quality assurance specialist",
        "quality specialist",
        "quality manager",
        "business developer",
        "business development",
        "forretningsudvikler",
        "salgsudvikler",
        "sales engineer",
        "sales manager",
        "vp sales",
        "salgspraktikant",
        "regional segment",
        "customer success",
        "marketplace",
        "brand designer",
        "designer",
        "product manager",
        "product marketing",
        "project manager",
        "program manager",
        "contract manager",
        "lean director",
        "teknikker",
        "tekniker",
        "maintenance",
        "treasury",
        "uopfordret",
        "unsolicited",
        "technical sales",
        "pre sales",
        "account executive",
        "account manager",
        "recruiter",
        "talent acquisition",
        "customer support",
        "kundesupport",
        "warehouse",
        "lagerarbejder",
        "supply chain",
        "logistics",
        "logistik",
        "purchasing",
        "procurement",
        "buyer",
        "indkøber",
        "mechanical engineer",
        "mekanisk",
        "structural engineer",
        "manufacturing engineer",
        "production engineer",
        "process engineer",
        "procesingeniør",
        "industritekniker",
        "maskinarbejder",
        "værktøjsmager",
        "industrimaler",
        "overfladebehandler",
        "plastmager",
        "montør",
        "værkstedspraktik",
        "cnc",
        "nc programmør",
        "nc programmer",
        "finance",
        "accountant",
        "controller",
        "økonomi",
        "hr ",
        "human resources",
        "legal",
        "counsel",
        "marketing",
        "communications",
        "kommunikation",
        "chemist",
        "biologist",
        "pharmacist",
        "clinical",
        "regulatory affairs",
        "operator",
        "operatør",
        "technician maintenance",
        "vedligeholdelsestekniker",
    )
)

_EMBEDDED_RE = _compile_terms(
    (
        "embedded",
        "indlejret",
        "indlejrede",
        "firmware",
        "fpga",
        "asic",
        "rtos",
        "microcontroller",
        "dsp",
    )
)

_TEST_RE = _compile_terms(
    (
        "test engineer",
        "testingeniør",
        "test development",
        "test automation",
        "testautomatisering",
        "automation tester",
        "software tester",
        "tester",
        "test systems",
        "test manager",
        "testmanager",
        "testleder",
        "test lead",
        "qa engineer",
        "verification engineer",
        "validation engineer",
        "software quality",
        "qa automation",
    )
)

_HARDWARE_RE = _compile_terms(
    (
        "hardware",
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
    )
)

_CYBER_PHYSICAL_RE = _compile_terms(
    (
        "systems engineer",
        "system engineer",
        "systems engineering",
        "system engineering",
        "system architect",
        "systems architect",
        "defense systems",
        "defence systems",
        "cyber physical",
        "robotics",
        "robotik",
        "automation engineer",
        "automation system",
        "automationsingeniør",
        "plc",
        "control engineer",
        "controls engineer",
        "mechatronics",
        "mekatronik",
        "iot",
        "radar",
        "avionics",
        "navigation",
        "simulation engineer",
        "telemetry",
        "field service engineer",
        "hotline engineer",
        "cts",
    )
)

_SOFTWARE_RE = _compile_terms(
    (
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
        "data engineer",
        "data scientist",
        "dataingeniør",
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
        "php",
        "udvikler",
        "programmør",
        "programmer",
        "programmerer",
        "solution architect",
        "solutions architect",
        "software architect",
        "systemarkitekt",
        "løsningsarkitekt",
        "tech lead",
    )
)

_OTHER_IT_RE = _compile_terms(
    (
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
        "database administrator",
        "dba",
        "network engineer",
        "netværksingeniør",
        "netværkstekniker",
        "information security",
        "informationssikkerhed",
        "cybersecurity",
        "cyber security",
        "cybersikkerhed",
        "security engineer",
        "it security",
        "it sikkerhed",
        "it consultant",
        "it konsulent",
        "it specialist",
        "it technician",
        "it project manager",
        "it manager",
        "it architect",
        "it arkitekt",
        "enterprise architect",
        "erp",
        "sap consultant",
        "business central",
        "finance systems",
        "business systems",
        "configuration management",
        "data analyst",
        "data analysis",
        "dataanalytiker",
        "analytics engineer",
        "bi developer",
        "scrum master",
        "product owner",
        "cloud",
        "support administrator",
        "service owner",
    )
)

_BUSINESS_SYSTEMS_RE = _compile_terms(
    (
        "finance systems",
        "business systems",
        "hr systems",
        "erp systems",
    )
)
_QA_APP_CONTEXT_RE = re.compile(
    r"(?=.*\b(?:qa|quality\s+assurance)\b)(?=.*\b(?:software|application|applications|app|apps|tester)\b)",
    re.IGNORECASE,
)
_STANDALONE_IT_RE = re.compile(r"\b(?:it|digital\s+it)\b")

_FAMILY_MATCHERS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("embedded", _EMBEDDED_RE),
    ("test", _TEST_RE),
    ("hardware", _HARDWARE_RE),
    ("cyber-physical", _CYBER_PHYSICAL_RE),
    ("software", _SOFTWARE_RE),
    ("other IT", _OTHER_IT_RE),
)


_GENERIC_TITLE_RE = re.compile(
    r"\b(?:student\s+worker|student\s+assistant|studentermedhjælper|intern|praktikant|engineer|specialist|consultant|coordinator|analyst)\b",
    re.IGNORECASE,
)


def detect_role_family(title: str, text: str | None) -> str:
    """Classify role_family, checking title first and falling back to text only for generic titles."""
    norm_title = _norm_match(title)
    if not norm_title:
        return "non-IT"

    # A2: Business-systems roles (e.g. "Finance Systems Engineer") -> other IT before cyber-physical.
    if _BUSINESS_SYSTEMS_RE.search(norm_title):
        return "other IT"

    # A2: QA / "quality assurance" paired with software/application/app/tester -> test.
    if _QA_APP_CONTEXT_RE.search(norm_title):
        return "test"

    # Explicit software/QA/IT-systems phrases override generic non-IT exclusions
    # (e.g. "IT Finance & Analytics Graduate" -> other IT, "Software Quality Engineer" -> test).
    has_explicit_sw_qa = bool(
        re.search(
            r"\b(?:software|qa\s+automation|test\s+automation|finance\s+systems|business\s+systems|it\s+security|information\s+security|it)\b",
            norm_title,
        )
    )
    if _NON_IT_TITLE_RE.search(norm_title) and not has_explicit_sw_qa:
        return "non-IT"

    for family, pattern in _FAMILY_MATCHERS:
        if pattern.search(norm_title):
            return family

    # A2: Standalone "IT" or "Digital, IT" in title -> other IT if no more specific family matched.
    if _STANDALONE_IT_RE.search(norm_title):
        return "other IT"

    # Text fallback only when the title itself is generic/ambiguous (never override clear
    # commercial/executive/manufacturing titles from company boilerplate).
    if text and text.strip() and _GENERIC_TITLE_RE.search(norm_title):
        norm_text = _norm_match(text[:2500])
        for family, pattern in _FAMILY_MATCHERS:
            if pattern.search(norm_text):
                return family

    return "non-IT"


_DEGREE_OPT_TAIL_RE = re.compile(
    r"(?:\bis\s+(?:an?\s+)?(?:advantage|plus|bonus|asset|merit)\b|"
    r"\bwould\s+be\s+(?:an?\s+)?(?:advantage|plus|bonus|asset|merit)\b|"
    r"\b(?:is|are)\s+not\s+required\b|"
    r"\bnot\s+a\s+requirement\b|"
    r"\ber\s+en\s+fordel\b|"
    r"\ber\s+et\s+plus\b|"
    r"\ber\s+ikke\s+afgørende\b|"
    r"\b(?:har|med)\s+eventuelt\b|"
    r"\bikke\s+et\s+krav\b|"
    r"\bnice\s+to\s+have\b)",
    re.IGNORECASE,
)

_DEGREE_CONTEXT_RE = re.compile(
    r"\b(?:"
    r"degree|degrees|bachelor(?:'s)?|master(?:'s)?|b\.?sc\.?|m\.?sc\.?|bs\b|ms\b|phd|ph\.d\.?|doctorate|"
    r"diploma|education|educational|academic|university|graduat(?:e|ed|ing)|study(?:ing)?|studies|"
    r"enrolled|pursuing|qualification(?:s)?|background\s+in|trained\s+as|certified|"
    r"uddannelse|uddannet|kandidat|bacheloruddannelse|civilingeniør|diplomingeniør|ingeniør|"
    r"professionsbachelor|erhvervsuddannelse|akademiuddannelse|maskinmester|datamatiker|"
    r"elektroniktekniker|elektronikfagtekniker|produktionsteknolog|automationsteknolog|"
    r"automationstekniker|it[- ]supporter|studerende|studerer|cand\.|hd\b|mba\b|"
    r"faglært|svendebrev|industritekniker|industrimaler|overfladebehandler|"
    r"or\s+equivalent|tilsvarende"
    r")\b",
    re.IGNORECASE,
)

_DEGREE_BOTH_DIRECT_RE = re.compile(
    r"\b(?:"
    r"computer\s+engineering|"
    r"computer\s+and\s+electrical\s+engineering|"
    r"electrical\s+and\s+computer\s+engineering|"
    r"computer\s+&\s+electrical\s+engineering|"
    r"electrical\s+&\s+computer\s+engineering"
    r")\b",
    re.IGNORECASE,
)

_DEGREE_CS_RE = re.compile(
    r"\b(?:"
    r"computer\s+science|datalogi|datateknologi|datamatiker|"
    r"software\s+engineering|software\s+development|softwareudvikl(?:ing|er)|"
    r"information\s+technology|informatics|informatik|"
    r"data\s+science|artificial\s+intelligence|machine\s+learning|"
    r"cyber\s*security|information\s+security|"
    r"it[- ]uddannelse|it[- ]faglig|it[- ]supporter|it[- ]teknolog|it[- ]engineering|"
    r"computer[- ]related|software[- ]related|"
    r"(?:degree|bachelor|master|b\.?sc\.?|m\.?sc\.?|education|background)\s+(?:in|within)\s+(?:[a-z\s,/&()-]{0,40}\b)?it\b"
    r")\b",
    re.IGNORECASE,
)

_DEGREE_MASK_CS_ENG_RE = re.compile(
    r"\b(?:software|data|it|computer|security|cyber\s*security|information)\s+engineering\b",
    re.IGNORECASE,
)

_DEGREE_ENG_RE = re.compile(
    r"\b(?:"
    r"electrical(?:\s+engineering)?|electronics?(?:\s+engineering)?|elektronik(?:ingeniør|tekniker|fagtekniker|teknolog)?|"
    r"mechanical(?:\s+engineering)?|maskiningeniør|maskinteknik|mechatronics?|mekatronik|"
    r"systems\s+engineering|automation(?:\s+engineering|\s+technology|stekniker|steknolog)|"
    r"robotics?\s+engineering|aerospace\s+engineering|materials?\s+(?:science|engineering)|materialeteknik|"
    r"production\s+(?:engineering|technology)|produktionsteknik|produktionsteknolog|"
    r"manufacturing\s+engineering|industrial\s+engineering|"
    r"biomedical\s+engineering|chemical\s+engineering|energy\s+engineering|"
    r"civilingeniør|diplomingeniør|ingeniør(?:uddannelse|baggrund)?|"
    r"maskinmester|elektriker|stærkstrøm|svagstrøm|teknolog|"
    r"engineering\s+(?:degree|background|education|discipline|field|graduate|diploma)|"
    r"(?:degree|bachelor|master|b\.?sc\.?|m\.?sc\.?|phd|education|background|diploma)\s+(?:in|within)\s+(?:[a-z\s,/&()-]{0,60}\b)?engineering\b|"
    r"engineering\s+or\s+(?:a\s+)?(?:related|similar|business|economics|finance|science|computer|physics|mathematics)|"
    r"(?:science|business|economics|finance|physics|mathematics|computer)\s+or\s+engineering\b"
    r")\b",
    re.IGNORECASE,
)

_DEGREE_OTHER_RE = re.compile(
    r"\b(?:"
    r"business(?:\s+administration|\s+studies|\s+management)?|economics|finance|accounting|auditing|"
    r"marketing|sales|commercial|communications?|journalism|supply\s+chain|logistics|"
    r"human\s+resources|hr\b|psychology|law|legal|jura|cand\.merc|cand\.jur|cand\.polit|cand\.scient|cand\.oecon|"
    r"hd\b|mba\b|ha\b|biology|biotechnology|chemistry|pharmacy|pharmaceutical|medicine|medical|life\s+science|physics|mathematics|statistics|"
    r"architecture|design|ux\b|craft|carpenter|plumber|welder|mechanic|machinist|blacksmith|fitter|"
    r"audiolog(?:y|i)|industritekniker|industrimaler|overfladebehandler|faglært|svendebrev|"
    r"relevant\s+(?:university\s+)?(?:degree|education|academic\s+background)|"
    r"university\s+degree|higher\s+education|academic\s+degree|videregående\s+uddannelse|"
    r"bachelor(?:'s)?\s+degree|master(?:'s)?\s+degree|b\.?sc\.?\b|m\.?sc\.?\b|phd\b|ph\.d\.?\b|"
    r"erhvervsuddannelse|handelsuddannelse|kontoruddannelse|økonom|finans"
    r")\b",
    re.IGNORECASE,
)

_DEGREE_DEPT_NOISE_RE = re.compile(
    r"\b(?:software\s+|mechanical\s+|electrical\s+|systems\s+|hardware\s+|product\s+|platform\s+|quality\s+|test\s+)?"
    r"engineering\s+(?:team|department|dept|organization|organisation|org|division|group|unit|function|community|culture|mindset|principles|practices|processes|lifecycle|standards|tools|excellence|leadership|lead|manager|director|vp|head|support|services|environment|hub|center|centre|chapter|guild|teams)\b",
    re.IGNORECASE,
)


def detect_degree(text: str | None, *, title: str | None = None) -> str:
    """Classify the field of education accepted by the posting (Data Contract v5)."""
    if not text or not text.strip():
        return "no text"

    has_cs = False
    has_eng = False
    has_other = False

    # Split into sentences/lines so "advantage"/"plus" qualifiers apply locally.
    chunks = re.split(r"(?:\r?\n+|(?<=[.!?])\s+)", text)
    for raw_chunk in chunks:
        chunk = raw_chunk.strip()
        if not chunk or len(chunk) < 4:
            continue
        if not _DEGREE_CONTEXT_RE.search(chunk):
            continue
        # Ignore chunks that only state a degree is optional / an advantage / not required.
        if _DEGREE_OPT_TAIL_RE.search(chunk):
            # If the chunk says "is an advantage" without also stating a required degree, skip it.
            continue

        cleaned = _DEGREE_DEPT_NOISE_RE.sub(" ", chunk)
        # Skip boilerplate like "Join our engineering team" that merely contained "graduate"/"studies".
        if _DEGREE_BOTH_DIRECT_RE.search(cleaned):
            has_cs = True
            has_eng = True
            continue
        if _DEGREE_CS_RE.search(cleaned):
            has_cs = True
        eng_cleaned = _DEGREE_MASK_CS_ENG_RE.sub(" ", cleaned)
        if _DEGREE_ENG_RE.search(eng_cleaned):
            has_eng = True
        if not has_cs and not has_eng and _DEGREE_OTHER_RE.search(cleaned):
            has_other = True
        elif _DEGREE_OTHER_RE.search(cleaned):
            # Keep track in case chunk only had "other"
            has_other = True

    if has_cs and has_eng:
        return "computer science + engineering"
    if has_cs:
        return "computer science"
    if has_eng:
        return "engineering"
    if has_other:
        return "other"
    return "not mentioned"


def label_posting(
    title: str,
    text: str | None,
    *,
    feed_work_mode: str | None = None,
    feed_work_mode_source: str | None = None,
    seniority_hint: str | None = None,
) -> PostingLabels:
    """Compute all Data Contract v5 labels for a posting."""
    unsolicited_flag = is_unsolicited(title, text)
    ad_lang = detect_ad_language(text)
    work_mode, work_mode_source = detect_work_mode(
        text,
        feed_work_mode=feed_work_mode,
        feed_work_mode_source=feed_work_mode_source,
    )
    danish = detect_danish(text, ad_lang)
    clearance = detect_security_clearance(text)
    degree = detect_degree(text, title=title)
    level = detect_level(
        title,
        text,
        is_unsolicited_flag=unsolicited_flag,
        seniority_hint=seniority_hint,
    )
    role_family = detect_role_family(title, text)
    return PostingLabels(
        role_family=role_family,
        level=level,
        danish=danish,
        security_clearance=clearance,
        is_unsolicited=unsolicited_flag,
        work_mode=work_mode,
        work_mode_source=work_mode_source,
        ad_language=ad_lang,
        degree=degree,
    )
