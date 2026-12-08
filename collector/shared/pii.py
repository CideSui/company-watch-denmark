"""PII scrubber for job ad text (e-mails and phone numbers only; names stay)."""

from __future__ import annotations

import re

_EMAIL_RE = re.compile(
    r"(?:mailto:)?[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b",
    re.IGNORECASE,
)

# International phone numbers starting with '+', '(+CC)', or '00' (including tel: links).
_INTL_PHONE_RE = re.compile(
    r"(?:tel:)?(?:\(\+\s*\d{1,3}\)|(?:\+\s*|(?<![A-Za-z0-9_])00)\d{1,3})"
    r"(?:[\s.-]*\(\d{1,4}\))?(?:[\s.-]*\d){6,12}(?![A-Za-z0-9_/]|\.\w)",
    re.IGNORECASE,
)

# Phone numbers without '+' when preceded by an explicit phone/tel/mobil keyword.
_CONTEXT_PHONE_RE = re.compile(
    r"(?P<prefix>\b(?:telephone|phone|tel\.?|tlf\.?|mobil|mobile)"
    r"(?:\s+(?:on|at))?\s*:?\s*\[?)"
    r"\+?\d[\d\s().-]{6,16}\d"
    r"(?P<suffix>\]?)",
    re.IGNORECASE,
)

# Phrases like "on 49 6151 86005-0" (seen in Terma HR ads without a '+' prefix)
_ON_INTL_PHONE_RE = re.compile(
    r"(?P<prefix>\bon\s+)\d{1,3}(?:[\s.-]+\d{2,5}){2,3}(?:-\d+)?(?![A-Za-z0-9_/]|\.\w)",
    re.IGNORECASE,
)

# Danish 8-digit forms without +45:
# - 12 34 56 78 or 12-34-56-78
_DK_2X4_SPACE_RE = re.compile(
    r"(?<![A-Za-z0-9_/.=-])\d{2}(?:\s+\d{2}){3}(?![A-Za-z0-9_/]|\.\w)"
)
_DK_2X4_DASH_RE = re.compile(
    r"(?<![A-Za-z0-9_/.=-])\d{2}(?:-\d{2}){3}(?![A-Za-z0-9_/-]|\.\w)"
)
# - 1234 5678 (excluding year pairs like "2026 2027")
_DK_4X2_RE = re.compile(
    r"(?<![A-Za-z0-9_/.=-])(?!20[1-3]\d\s+20[1-3]\d)[2-9]\d{3}\s+\d{4}"
    r"(?![A-Za-z0-9_/]|\.\w)"
)
# - 12345678 (contiguous 8 digits starting 2-9, not inside URLs, anchors, or IDs)
_DK_8_RE = re.compile(
    r"(?<![A-Za-z0-9_/.=-])[2-9]\d{7}(?![A-Za-z0-9_/]|\.\w)"
)


def scrub_pii(text: str) -> str:
    """Remove e-mail addresses and phone numbers while leaving contact names intact."""
    if not text:
        return text

    cleaned = _EMAIL_RE.sub("", text)
    cleaned = _INTL_PHONE_RE.sub("", cleaned)
    cleaned = _CONTEXT_PHONE_RE.sub(lambda m: f"{m.group('prefix')}{m.group('suffix')}", cleaned)
    cleaned = _ON_INTL_PHONE_RE.sub(lambda m: m.group("prefix"), cleaned)
    cleaned = _DK_2X4_SPACE_RE.sub("", cleaned)
    cleaned = _DK_2X4_DASH_RE.sub("", cleaned)
    cleaned = _DK_4X2_RE.sub("", cleaned)
    cleaned = _DK_8_RE.sub("", cleaned)

    # Collapse extra horizontal spaces introduced by removals while keeping line breaks.
    lines = [re.sub(r"[ \t]{2,}", " ", line).strip() for line in cleaned.splitlines()]
    return "\n".join(lines)
