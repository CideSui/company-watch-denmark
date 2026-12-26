"""Common HTML, work-mode, and Danish location helpers for readers."""

from __future__ import annotations

import html
import re
from datetime import date
from html.parser import HTMLParser
from typing import Any

from collector.shared.pii import scrub_pii

_BLOCK_TAGS = frozenset(
    {"p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section"}
)
_SKIP_TAGS = frozenset({"script", "style", "noscript"})


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._chunks: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = tag.lower()
        if tag_l in _SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth == 0 and tag_l in _BLOCK_TAGS:
            self._chunks.append("\n")

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.lower()
        if tag_l in _SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if self._skip_depth == 0 and tag_l in _BLOCK_TAGS:
            self._chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._chunks.append(data)

    def get_text(self) -> str:
        raw = "".join(self._chunks)
        lines = [re.sub(r"[ \t\r\f\v]+", " ", line).strip() for line in raw.splitlines()]
        return "\n".join(line for line in lines if line)


def html_to_text(raw_html: str) -> str:
    """Convert HTML or plain text into clean, entity-decoded plain text."""
    if not raw_html:
        return ""
    if "<" not in raw_html and ">" not in raw_html:
        text = html.unescape(raw_html)
        lines = [re.sub(r"[ \t\r\f\v]+", " ", line).strip() for line in text.splitlines()]
        return "\n".join(line for line in lines if line)
    parser = _TextExtractor()
    parser.feed(raw_html)
    parser.close()
    return parser.get_text()


def clean_ad_text(raw_html_or_text: str | None) -> str | None:
    """Convert raw HTML/text to plain text and scrub PII; return None if empty."""
    if not raw_html_or_text:
        return None
    plain = html_to_text(raw_html_or_text)
    if not plain:
        return None
    scrubbed = scrub_pii(plain).strip()
    return scrubbed or None


_HYBRID_RE = re.compile(
    r"\b(?:"
    r"hybrid|work(?:ing)?\s+from\s+home|hjemmearbejde|hjemmearbejdsplads|"
    r"arbejde\s+hjemmefra|home\s+office|remote\s+work\s+up\s+to"
    r")\b",
    re.IGNORECASE,
)
_REMOTE_RE = re.compile(
    r"\b(?:fully\s+remote|100%\s*remote|remote\s+first|work\s+remotely)\b",
    re.IGNORECASE,
)
_ONSITE_RE = re.compile(
    r"\b(?:100%\s*on[- ]?site|full[- ]?time\s+on[- ]?site|fully\s+on[- ]?site|"
    r"on[- ]?site\s+only|working\s+side\s+by\s+side)\b",
    re.IGNORECASE,
)


def infer_work_mode_from_text(text: str | None) -> tuple[str, str | None]:
    """Infer work_mode ('remote'|'hybrid'|'on-site'|'not stated'|'no text') from ad text."""
    if not text or not text.strip():
        return ("no text", None)
    if _HYBRID_RE.search(text):
        return ("hybrid", "text")
    if _REMOTE_RE.search(text):
        return ("remote", "text")
    if _ONSITE_RE.search(text):
        return ("on-site", "text")
    return ("not stated", None)


def is_denmark_country(value: str | None) -> bool:
    """Return True if a country name or code refers to Denmark."""
    if not value:
        return False
    return value.strip().lower() in {"denmark", "danmark", "dk", "dnk"}


# Normalized lowercase Danish city/town spellings -> canonical display name.
DANISH_CITIES_MAP: dict[str, str] = {
    "aabenraa": "Aabenraa",
    "aabybro": "Aabybro",
    "aalborg": "Aalborg",
    "ålborg": "Aalborg",
    "aarhus": "Aarhus",
    "århus": "Aarhus",
    "albertslund": "Albertslund",
    "allerød": "Allerød",
    "alleroed": "Allerød",
    "allerod": "Allerød",
    "amager": "Amager",
    "assens": "Assens",
    "bagsværd": "Bagsværd",
    "bagsvaerd": "Bagsværd",
    "bagsvard": "Bagsværd",
    "ballerup": "Ballerup",
    "billund": "Billund",
    "birkerød": "Birkerød",
    "birkeroed": "Birkerød",
    "bjerringbro": "Bjerringbro",
    "brabrand": "Brabrand",
    "brande": "Brande",
    "brøndby": "Brøndby",
    "broendby": "Brøndby",
    "brondby": "Brøndby",
    "brønderslev": "Brønderslev",
    "broenderslev": "Brønderslev",
    "brønshøj": "Brønshøj",
    "broenshoej": "Brønshøj",
    "bronshoj": "Brønshøj",
    "copenhagen": "Copenhagen",
    "københavn": "Copenhagen",
    "koebenhavn": "Copenhagen",
    "kobenhavn": "Copenhagen",
    "dragør": "Dragør",
    "dragoer": "Dragør",
    "esbjerg": "Esbjerg",
    "espergærde": "Espergærde",
    "espergaerde": "Espergærde",
    "espergarde": "Espergærde",
    "faaborg": "Faaborg",
    "farum": "Farum",
    "favrskov": "Favrskov",
    "fredericia": "Fredericia",
    "frederiksberg": "Frederiksberg",
    "frederikshavn": "Frederikshavn",
    "frederikssund": "Frederikssund",
    "gentofte": "Gentofte",
    "give": "Give",
    "glostrup": "Glostrup",
    "glyngøre": "Glyngøre",
    "glyngoere": "Glyngøre",
    "glyngore": "Glyngøre",
    "grenaa": "Grenaa",
    "grenå": "Grenaa",
    "greve": "Greve",
    "grindsted": "Grindsted",
    "gråsten": "Gråsten",
    "graasten": "Gråsten",
    "grasten": "Gråsten",
    "guderup": "Guderup",
    "haderslev": "Haderslev",
    "hadsten": "Hadsten",
    "hedensted": "Hedensted",
    "hellerup": "Hellerup",
    "helsingør": "Helsingør",
    "helsingoer": "Helsingør",
    "herlev": "Herlev",
    "herning": "Herning",
    "hillerød": "Hillerød",
    "hilleroed": "Hillerød",
    "hillerod": "Hillerød",
    "hinnerup": "Hinnerup",
    "hjørring": "Hjørring",
    "hjoerring": "Hjørring",
    "hobro": "Hobro",
    "holbæk": "Holbæk",
    "holbaek": "Holbæk",
    "holeby": "Holeby",
    "holstebro": "Holstebro",
    "horsens": "Horsens",
    "humlebæk": "Humlebæk",
    "humlebaek": "Humlebæk",
    "humlebak": "Humlebæk",
    "hvidovre": "Hvidovre",
    "højbjerg": "Højbjerg",
    "hoejbjerg": "Højbjerg",
    "høje taastrup": "Høje Taastrup",
    "hoje taastrup": "Høje Taastrup",
    "hoeje taastrup": "Høje Taastrup",
    "hørsholm": "Hørsholm",
    "hoersholm": "Hørsholm",
    "horsholm": "Hørsholm",
    "ikast": "Ikast",
    "ishøj": "Ishøj",
    "ishoej": "Ishøj",
    "juelsminde": "Juelsminde",
    "kalundborg": "Kalundborg",
    "kastrup": "Kastrup",
    "kerteminde": "Kerteminde",
    "kolding": "Kolding",
    "kongens lyngby": "Kongens Lyngby",
    "kgs lyngby": "Kongens Lyngby",
    "køge": "Køge",
    "koege": "Køge",
    "koge": "Køge",
    "langeskov": "Langeskov",
    "lem": "Lem",
    "lemvig": "Lemvig",
    "lindø": "Lindø",
    "lindo": "Lindø",
    "lynge": "Lynge",
    "lyngby": "Lyngby",
    "lystrup": "Lystrup",
    "mariager": "Mariager",
    "maribo": "Maribo",
    "middelfart": "Middelfart",
    "munkebo": "Munkebo",
    "måløv": "Måløv",
    "maaloev": "Måløv",
    "malov": "Måløv",
    "nakskov": "Nakskov",
    "nordborg": "Nordborg",
    "nyborg": "Nyborg",
    "nykøbing mors": "Nykøbing Mors",
    "næstved": "Næstved",
    "naestved": "Næstved",
    "nørresundby": "Nørresundby",
    "noerresundby": "Nørresundby",
    "norresundby": "Nørresundby",
    "odder": "Odder",
    "odense": "Odense",
    "padborg": "Padborg",
    "pandrup": "Pandrup",
    "præstø": "Præstø",
    "praesto": "Præstø",
    "praestoe": "Præstø",
    "randers": "Randers",
    "ringkøbing": "Ringkøbing",
    "ringkoebing": "Ringkøbing",
    "ringsted": "Ringsted",
    "risskov": "Risskov",
    "roskilde": "Roskilde",
    "rødovre": "Rødovre",
    "roedovre": "Rødovre",
    "rønne": "Rønne",
    "silkeborg": "Silkeborg",
    "skagen": "Skagen",
    "skanderborg": "Skanderborg",
    "skive": "Skive",
    "skjern": "Skjern",
    "slagelse": "Slagelse",
    "smørum": "Smørum",
    "smoerum": "Smørum",
    "smorum": "Smørum",
    "sorø": "Sorø",
    "soroe": "Sorø",
    "stenløse": "Stenløse",
    "stenloese": "Stenløse",
    "struer": "Struer",
    "støvring": "Støvring",
    "stoevring": "Støvring",
    "sundeved": "Sundeved",
    "sunds": "Sunds",
    "svendborg": "Svendborg",
    "svenstrup": "Svenstrup",
    "søborg": "Søborg",
    "soeborg": "Søborg",
    "soborg": "Søborg",
    "sønderborg": "Sønderborg",
    "soenderborg": "Sønderborg",
    "sonderborg": "Sønderborg",
    "taastrup": "Taastrup",
    "tarm": "Tarm",
    "thisted": "Thisted",
    "tilst": "Tilst",
    "tinglev": "Tinglev",
    "tønder": "Tønder",
    "toender": "Tønder",
    "valby": "Valby",
    "vallensbæk": "Vallensbæk",
    "varde": "Varde",
    "vejen": "Vejen",
    "vejle": "Vejle",
    "viborg": "Viborg",
    "viby": "Viby",
    "videbæk": "Videbæk",
    "videbaek": "Videbæk",
    "vojens": "Vojens",
    "vordingborg": "Vordingborg",
    "ørestad": "Ørestad",
    "oerestad": "Ørestad",
}


def lookup_danish_city(token: str | None) -> str | None:
    """Return canonical Danish city name if token matches a known Danish city."""
    if not token:
        return None
    cleaned = re.sub(r"[^\w\s]", " ", token.lower()).strip()
    cleaned = " ".join(cleaned.split())
    return DANISH_CITIES_MAP.get(cleaned)


_AMBIGUOUS_FREE_TEXT_CITIES = frozenset({"give", "lem", "tarm", "sunds"})


def find_danish_city_in_text(text: str | None) -> str | None:
    """Find the first known Danish city mentioned as a whole word in text."""
    if not text:
        return None
    lowered = text.lower()
    for key in sorted(DANISH_CITIES_MAP, key=len, reverse=True):
        if key in _AMBIGUOUS_FREE_TEXT_CITIES:
            continue
        if re.search(rf"(?<!\w){re.escape(key)}(?!\w)", lowered):
            return DANISH_CITIES_MAP[key]
    return None


# ---------------------------------------------------------------------------
# Data Contract v3 helpers: regions, cities, foreign "based in", source_extra,
# apply_deadline, and employment_type.
# ---------------------------------------------------------------------------
DANISH_CITY_TO_REGION: dict[str, str] = {
    # Hovedstaden
    "Albertslund": "Hovedstaden",
    "Allerød": "Hovedstaden",
    "Amager": "Hovedstaden",
    "Bagsværd": "Hovedstaden",
    "Ballerup": "Hovedstaden",
    "Birkerød": "Hovedstaden",
    "Brøndby": "Hovedstaden",
    "Brønshøj": "Hovedstaden",
    "Copenhagen": "Hovedstaden",
    "Dragør": "Hovedstaden",
    "Farum": "Hovedstaden",
    "Frederiksberg": "Hovedstaden",
    "Frederikssund": "Hovedstaden",
    "Gentofte": "Hovedstaden",
    "Glostrup": "Hovedstaden",
    "Hellerup": "Hovedstaden",
    "Helsingør": "Hovedstaden",
    "Herlev": "Hovedstaden",
    "Hillerød": "Hovedstaden",
    "Hvidovre": "Hovedstaden",
    "Høje Taastrup": "Hovedstaden",
    "Hørsholm": "Hovedstaden",
    "Ishøj": "Hovedstaden",
    "Kastrup": "Hovedstaden",
    "Kongens Lyngby": "Hovedstaden",
    "Lyngby": "Hovedstaden",
    "Lynge": "Hovedstaden",
    "Måløv": "Hovedstaden",
    "Rødovre": "Hovedstaden",
    "Rønne": "Hovedstaden",
    "Smørum": "Hovedstaden",
    "Stenløse": "Hovedstaden",
    "Søborg": "Hovedstaden",
    "Taastrup": "Hovedstaden",
    "Espergærde": "Hovedstaden",
    "Humlebæk": "Hovedstaden",
    "Valby": "Hovedstaden",
    "Vallensbæk": "Hovedstaden",
    "Ørestad": "Hovedstaden",
    # Sjælland
    "Greve": "Sjælland",
    "Holbæk": "Sjælland",
    "Holeby": "Sjælland",
    "Kalundborg": "Sjælland",
    "Køge": "Sjælland",
    "Maribo": "Sjælland",
    "Nakskov": "Sjælland",
    "Næstved": "Sjælland",
    "Præstø": "Sjælland",
    "Ringsted": "Sjælland",
    "Roskilde": "Sjælland",
    "Slagelse": "Sjælland",
    "Sorø": "Sjælland",
    "Vordingborg": "Sjælland",
    # Syddanmark
    "Aabenraa": "Syddanmark",
    "Assens": "Syddanmark",
    "Billund": "Syddanmark",
    "Esbjerg": "Syddanmark",
    "Faaborg": "Syddanmark",
    "Fredericia": "Syddanmark",
    "Grindsted": "Syddanmark",
    "Gråsten": "Syddanmark",
    "Guderup": "Syddanmark",
    "Haderslev": "Syddanmark",
    "Kerteminde": "Syddanmark",
    "Kolding": "Syddanmark",
    "Langeskov": "Syddanmark",
    "Lindø": "Syddanmark",
    "Middelfart": "Syddanmark",
    "Munkebo": "Syddanmark",
    "Nordborg": "Syddanmark",
    "Nyborg": "Syddanmark",
    "Odense": "Syddanmark",
    "Padborg": "Syddanmark",
    "Svendborg": "Syddanmark",
    "Sønderborg": "Syddanmark",
    "Tinglev": "Syddanmark",
    "Tønder": "Syddanmark",
    "Varde": "Syddanmark",
    "Vejen": "Syddanmark",
    "Vejle": "Syddanmark",
    "Vojens": "Syddanmark",
    # Midtjylland
    "Aarhus": "Midtjylland",
    "Bjerringbro": "Midtjylland",
    "Brabrand": "Midtjylland",
    "Brande": "Midtjylland",
    "Favrskov": "Midtjylland",
    "Give": "Midtjylland",
    "Glyngøre": "Midtjylland",
    "Grenaa": "Midtjylland",
    "Hadsten": "Midtjylland",
    "Hedensted": "Midtjylland",
    "Herning": "Midtjylland",
    "Hinnerup": "Midtjylland",
    "Holstebro": "Midtjylland",
    "Horsens": "Midtjylland",
    "Højbjerg": "Midtjylland",
    "Ikast": "Midtjylland",
    "Juelsminde": "Midtjylland",
    "Lem": "Midtjylland",
    "Lemvig": "Midtjylland",
    "Lystrup": "Midtjylland",
    "Odder": "Midtjylland",
    "Randers": "Midtjylland",
    "Ringkøbing": "Midtjylland",
    "Risskov": "Midtjylland",
    "Silkeborg": "Midtjylland",
    "Skanderborg": "Midtjylland",
    "Skive": "Midtjylland",
    "Skjern": "Midtjylland",
    "Struer": "Midtjylland",
    "Sunds": "Midtjylland",
    "Tarm": "Midtjylland",
    "Tilst": "Midtjylland",
    "Viborg": "Midtjylland",
    "Viby": "Midtjylland",
    "Videbæk": "Midtjylland",
    # Nordjylland
    "Aabybro": "Nordjylland",
    "Aalborg": "Nordjylland",
    "Brønderslev": "Nordjylland",
    "Frederikshavn": "Nordjylland",
    "Hjørring": "Nordjylland",
    "Hobro": "Nordjylland",
    "Mariager": "Nordjylland",
    "Nykøbing Mors": "Nordjylland",
    "Nørresundby": "Nordjylland",
    "Pandrup": "Nordjylland",
    "Skagen": "Nordjylland",
    "Støvring": "Nordjylland",
    "Sundeved": "Syddanmark",
    "Svenstrup": "Nordjylland",
    "Thisted": "Nordjylland",
}


def _find_all_danish_cities(text: str | None) -> list[str]:
    if not text:
        return []
    lowered = text.lower()
    found: list[str] = []
    seen: set[str] = set()
    for key in sorted(DANISH_CITIES_MAP, key=len, reverse=True):
        if key in _AMBIGUOUS_FREE_TEXT_CITIES:
            continue
        if re.search(rf"(?<!\w){re.escape(key)}(?!\w)", lowered):
            canon = DANISH_CITIES_MAP[key]
            if canon not in seen:
                seen.add(canon)
                found.append(canon)
    return found


def normalize_city_and_region(
    raw_city: str | None,
    *,
    title: str | None = None,
    text: str | None = None,
    extra_cities: list[str] | None = None,
) -> tuple[str, str, list[str]]:
    """Return (city_norm, region, cities_list) for a Danish posting."""
    ordered: list[str] = []
    seen: set[str] = set()

    def _add(cand: str | None) -> None:
        if not cand:
            return
        canon = lookup_danish_city(cand)
        if not canon:
            # Handle strings like "Copenhagen N", "Søborg or Lystrup", "Billund Project House"
            for part in re.split(r"[,/|]|\bor\b|\band\b|\bog\b", cand, flags=re.IGNORECASE):
                p = part.strip()
                if not p:
                    continue
                direct = lookup_danish_city(p)
                if direct and direct not in seen:
                    seen.add(direct)
                    ordered.append(direct)
                else:
                    toks = p.split()
                    for n in (2, 1):
                        if len(toks) >= n:
                            m = lookup_danish_city(" ".join(toks[:n]))
                            if m and m not in seen:
                                seen.add(m)
                                ordered.append(m)
                                break
            return
        if canon not in seen:
            seen.add(canon)
            ordered.append(canon)

    _add(raw_city)
    for c in extra_cities or []:
        _add(c)
    for c in _find_all_danish_cities(title):
        if c not in seen:
            seen.add(c)
            ordered.append(c)
    if text:
        for c in _find_all_danish_cities(text[:1500]):
            if c not in seen:
                seen.add(c)
                ordered.append(c)

    city_norm = ordered[0] if ordered else (raw_city or "").strip()
    region = DANISH_CITY_TO_REGION.get(city_norm, "unknown")
    return city_norm, region, ordered


_BASED_IN_RE = re.compile(
    r"\bbased\s+in\s+(?:the\s+)?([A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ\s.-]{1,40}?)(?=$|[,;|/()]|\s+[-–—])",
    re.IGNORECASE,
)


def is_foreign_based_in_title(title: str | None) -> bool:
    """Return True when a title states 'based in <non-Danish place>' (Round 5 B1)."""
    if not title:
        return False
    for match in _BASED_IN_RE.finditer(title):
        place = match.group(1).strip()
        if not place:
            continue
        if is_denmark_country(place) or lookup_danish_city(place):
            continue
        return True
    return False


_CONTACT_PERSON_KEYS = frozenset(
    {
        "contact",
        "contacts",
        "contactperson",
        "contact_person",
        "contactname",
        "contact_name",
        "contactemail",
        "contact_email",
        "contactphone",
        "contact_phone",
        "recruiter",
        "recruiter_name",
        "hiringmanager",
        "hiring_manager",
        "email",
        "e-mail",
        "phone",
        "telephone",
        "mobile",
        "tlf",
    }
)
_DUPLICATE_HTML_KEYS = frozenset(
    {
        "description",
        "descriptionhtml",
        "descriptionplain",
        "jobdescription",
        "job-description",
        "requirements",
        "qualifications",
        "responsibilities",
        "additionalinformation",
    }
)


def _sanitize_value(val: Any) -> Any:
    if isinstance(val, str):
        return scrub_pii(val)
    if isinstance(val, list):
        return [_sanitize_value(v) for v in val]
    if isinstance(val, dict):
        out: dict[str, Any] = {}
        for k, v in val.items():
            kl = str(k).strip().lower()
            if kl in _CONTACT_PERSON_KEYS or kl in _DUPLICATE_HTML_KEYS:
                continue
            cleaned_v = _sanitize_value(v)
            if cleaned_v not in (None, "", [], {}):
                out[str(k)] = cleaned_v
        return out
    return val


def sanitize_source_extra(raw: dict[str, Any] | None) -> dict[str, Any] | None:
    """Drop contact-person and duplicate-HTML keys and scrub PII from source_extra."""
    if not raw or not isinstance(raw, dict):
        return None
    cleaned = _sanitize_value(raw)
    return cleaned if isinstance(cleaned, dict) and cleaned else None


_MONTH_MAP = {
    "jan": 1, "january": 1, "januar": 1,
    "feb": 2, "february": 2, "februar": 2,
    "mar": 3, "march": 3, "marts": 3,
    "apr": 4, "april": 4,
    "may": 5, "maj": 5,
    "jun": 6, "june": 6, "juni": 6,
    "jul": 7, "july": 7, "juli": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "okt": 10, "oktober": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

_DEADLINE_CONTEXT_RE = re.compile(
    r"(?:ansøgningsfrist|application\s+deadline|apply\s+(?:before|by)|deadline|senest|closing\s+date)"
    r"[^\n]{0,60}",
    re.IGNORECASE,
)
_ISO_DATE_RE = re.compile(r"\b(202\d)-(\d{2})-(\d{2})\b")
_DMY_NUM_RE = re.compile(r"\b(\d{1,2})[./-](\d{1,2})[./-](202\d)\b")
_DMY_WORD_RE = re.compile(
    r"\b(\d{1,2})\.?\s+([A-Za-z]+)(?:\s+(202\d))?\b",
    re.IGNORECASE,
)
_MDY_WORD_RE = re.compile(
    r"\b([A-Za-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(202\d))?\b",
    re.IGNORECASE,
)


def _parse_date_snippet(snippet: str, *, default_year: int = 2027) -> str | None:
    if m := _ISO_DATE_RE.search(snippet):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            return date(y, mo, d).isoformat()
        except ValueError:
            return None
    if m := _DMY_NUM_RE.search(snippet):
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            return date(y, mo, d).isoformat()
        except ValueError:
            return None
    if m := _DMY_WORD_RE.search(snippet):
        mo = _MONTH_MAP.get(m.group(2).lower())
        if mo:
            d = int(m.group(1))
            y = int(m.group(3) or default_year)
            try:
                return date(y, mo, d).isoformat()
            except ValueError:
                return None
    if m := _MDY_WORD_RE.search(snippet):
        mo = _MONTH_MAP.get(m.group(1).lower())
        if mo:
            d = int(m.group(2))
            y = int(m.group(3) or default_year)
            try:
                return date(y, mo, d).isoformat()
            except ValueError:
                return None
    return None


def extract_apply_deadline(
    text: str | None,
    feed_deadline: str | None = None,
) -> str | None:
    """Extract ISO apply_deadline from feed field or ad text."""
    if feed_deadline:
        parsed = _parse_date_snippet(feed_deadline)
        if parsed:
            return parsed
    if not text:
        return None
    for match in _DEADLINE_CONTEXT_RE.finditer(text):
        parsed = _parse_date_snippet(match.group(0))
        if parsed:
            return parsed
    return None


def extract_employment_type(
    title: str,
    text: str | None,
    *,
    feed_value: str | None = None,
) -> str:
    """Infer employment_type ('full-time'|'part-time'|'temporary'|'student'|'unknown')."""
    combined_feed = (feed_value or "").lower()
    t_lower = (title or "").lower()
    if any(k in t_lower for k in ("student", "studiejob", "studentermedhjælper", "studentermedarbejder")):
        return "student"
    if any(k in combined_feed for k in ("student", "studie")):
        return "student"
    if any(k in combined_feed for k in ("part_time", "part-time", "part time", "deltid")):
        return "part-time"
    if any(k in combined_feed for k in ("temp", "temporary", "fixed", "maternity", "vikar", "tidsbegrænset")):
        return "temporary"
    if any(k in combined_feed for k in ("full_time", "full-time", "full time", "fuldtid", "permanent")):
        return "full-time"

    if any(k in t_lower for k in ("maternity cover", "barselsvikar", "vikariat", "temporary", "fixed-term")):
        return "temporary"
    if any(k in t_lower for k in ("part-time", "part time", "deltid")):
        return "part-time"

    if text:
        body = text.lower()
        if re.search(r"\b(?:student\s+worker|studentermedhjælper|studiejob|\d{1,2}\s*[-–]\s*\d{1,2}\s*(?:hours|timer)\s*(?:per|a|om)\s*(?:week|ugen))\b", body):
            if "student" in t_lower or "studerende" in body or "student" in body:
                return "student"
        if re.search(r"\b(?:maternity\s+cover|barselsvikar|temporary\s+(?:position|contract)|tidsbegrænset|fixed[- ]term)\b", body):
            return "temporary"
        if re.search(r"\b(?:part[- ]time|deltid)\b", body):
            return "part-time"
        if re.search(r"\b(?:full[- ]time|fuldtid|37\s*(?:hours|timer))\b", body):
            return "full-time"
    return "unknown"
