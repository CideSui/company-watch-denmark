"""Common HTML, work-mode, and Danish location helpers for readers."""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser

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
