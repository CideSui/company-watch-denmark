"""Stable job-title normalization for 30-day repost detection."""

from __future__ import annotations

import html
import re

_LOCATIONS: frozenset[str] = frozenset(
    {
        "kongens lyngby",
        "kgs lyngby",
        "høje taastrup",
        "hoje taastrup",
        "hoeje taastrup",
        "aarhus",
        "århus",
        "aalborg",
        "ålborg",
        "odense",
        "copenhagen",
        "københavn",
        "koebenhavn",
        "kobenhavn",
        "kbh",
        "ballerup",
        "lystrup",
        "søborg",
        "soeborg",
        "soborg",
        "grenaa",
        "grenå",
        "brøndby",
        "broendby",
        "brondby",
        "brønshøj",
        "broenshoej",
        "bronshoj",
        "billund",
        "herlev",
        "kolding",
        "guderup",
        "nordborg",
        "silkeborg",
        "viborg",
        "horsens",
        "vejle",
        "randers",
        "esbjerg",
        "roskilde",
        "hørsholm",
        "hoersholm",
        "horsholm",
        "lyngby",
        "glostrup",
        "taastrup",
        "skive",
        "glyngøre",
        "glyngoere",
        "ikast",
        "brande",
        "skanderborg",
        "hadsten",
        "hedensted",
        "vejen",
        "sønderborg",
        "soenderborg",
        "sonderborg",
        "hillerød",
        "hilleroed",
        "hillerod",
        "allerød",
        "alleroed",
        "allerod",
        "bagsværd",
        "bagsvaerd",
        "gentofte",
        "hellerup",
        "valby",
        "ørestad",
        "oerestad",
        "amager",
        "frederiksberg",
        "kalundborg",
        "måløv",
        "maaloev",
        "malov",
        "smørum",
        "smoerum",
        "stenløse",
        "stenloese",
        "farum",
        "birkerød",
        "birkeroed",
        "humlebæk",
        "humlebaek",
        "fredericia",
        "middelfart",
        "svendborg",
        "næstved",
        "naestved",
        "slagelse",
        "køge",
        "koege",
        "ringsted",
        "holstebro",
        "herning",
        "struer",
        "thisted",
        "hjørring",
        "hjoerring",
        "frederikshavn",
        "hobro",
        "støvring",
        "stoevring",
        "pandrup",
        "aabybro",
        "svenstrup",
        "nørresundby",
        "noerresundby",
        "jutland",
        "jylland",
        "zealand",
        "sjælland",
        "sjaelland",
        "funen",
        "fyn",
        "denmark",
        "danmark",
        "dk",
    }
)

_GENDER_SUFFIX_RE = re.compile(
    r"(?:\(|\[|\b)(?:"
    r"m\s*/\s*f\s*/\s*[dxw]|m\s*/\s*w\s*/\s*[dx]|f\s*/\s*m\s*/\s*[dx]|"
    r"m\s*/\s*f|f\s*/\s*m|m\s*/\s*k|k\s*/\s*m|m\s*/\s*w|w\s*/\s*m|"
    r"m\s*/\s*v|h\s*/\s*f|"
    r"all\s+genders|alla\s+kön|alle\s+køn|alle\s+kjønn|she\s*/\s*he\s*/\s*they"
    r")(?:\)|\]|\b)",
    re.IGNORECASE,
)
_TRAILING_PARENS_RE = re.compile(r"\s*\(([^()]*)\)\s*$")
_TRAILING_SEP_RE = re.compile(r"^(.*?)\s*(?:,|–|—|/|\||-|\bin\b|\bi\b)\s*([^,–—/|]+)$")
_LOC_CONNECTORS_RE = re.compile(r"\s*(?:,|/|&|\bor\b|\beller\b|\band\b|\bog\b)\s*")


def _is_location_phrase(fragment: str) -> bool:
    """Return True if fragment is composed exclusively of known location names."""
    cleaned = re.sub(r"[^\w\s]", " ", fragment.lower()).strip()
    if not cleaned:
        return False
    parts = [p.strip() for p in _LOC_CONNECTORS_RE.split(cleaned) if p.strip()]
    if not parts:
        return False
    for part in parts:
        if part in _LOCATIONS:
            continue
        words = part.split()
        if not words or not all(w in _LOCATIONS for w in words):
            return False
    return True


def _strip_location_suffixes(text: str) -> str:
    """Iteratively remove trailing city/region/country suffixes."""
    current = text.strip()
    while current:
        paren_match = _TRAILING_PARENS_RE.search(current)
        if paren_match and _is_location_phrase(paren_match.group(1)):
            prefix = current[: paren_match.start()].strip()
            if prefix:
                current = prefix
                continue

        sep_match = _TRAILING_SEP_RE.match(current)
        if sep_match:
            head, tail = sep_match.group(1).strip(), sep_match.group(2).strip()
            if head and _is_location_phrase(tail):
                current = head
                continue

        words = current.split()
        if len(words) >= 3:
            last_two = " ".join(words[-2:])
            if last_two in _LOCATIONS:
                current = " ".join(words[:-2])
                continue
            if words[-1] in _LOCATIONS:
                current = " ".join(words[:-1])
                continue
        break
    return current


def title_norm(title: str) -> str:
    """Normalize a job title for stable repost comparison.

    Lowercases, unescapes HTML entities, strips gender and trailing location
    suffixes, preserves '+' and '#' on tech names (C++, C#), replaces other
    punctuation with spaces, and collapses whitespace.
    """
    if not title:
        return ""
    text = html.unescape(title).lower().strip()
    text = _GENDER_SUFFIX_RE.sub(" ", text)
    text = _strip_location_suffixes(text)
    cleaned_chars: list[str] = []
    for ch in text:
        if (ch.isalnum() and ch != "_") or (
            ch in ("+", "#")
            and cleaned_chars
            and (cleaned_chars[-1].isalnum() or cleaned_chars[-1] == "+")
        ):
            cleaned_chars.append(ch)
        else:
            cleaned_chars.append(" ")
    return " ".join("".join(cleaned_chars).split())
