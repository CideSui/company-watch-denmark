"""Unit tests for collector.shared.pii."""

from __future__ import annotations

from collector.shared.pii import scrub_pii


def test_removes_emails_and_keeps_contact_names() -> None:
    raw = "Please contact Ms. Raluca Moise by email at ta.space@terma.com or mailto:AKLI@terma.com."
    out = scrub_pii(raw)
    assert "ta.space@terma.com" not in out
    assert "AKLI@terma.com" not in out
    assert "Ms. Raluca Moise" in out


def test_removes_danish_plus45_and_8_digit_phones() -> None:
    raw = (
        "Contact Martin Zacho at +45 27770136, +45 60 21 78 26, "
        "0045 21 26 95 16, tlf. 2899 1134, 12-34-56-78, or 21269516."
    )
    out = scrub_pii(raw)
    for num in ("27770136", "60 21 78 26", "21 26 95 16", "2899 1134", "12-34-56-78", "21269516"):
        assert num not in out
    assert "Martin Zacho" in out


def test_removes_international_phones() -> None:
    raw = (
        "Call Mr. Michael Thorsfelt, mobile + 66 614 123 456, "
        "telephone [+49 6151 860050] or on 49 6151 86005-0, (+45) 21 26 95 16, or +1 (555) 234-5678."
    )
    out = scrub_pii(raw)
    for num in ("614 123 456", "860050", "86005-0", "21 26 95 16", "234-5678"):
        assert num not in out
    assert "Mr. Michael Thorsfelt" in out


def test_preserves_non_pii_numbers_dates_and_urls() -> None:
    raw = (
        "Shift 13.30-23.15, posted 2026-12-04, intake 2026 2027.\n"
        "Requires 7 years in NATO. ID 744000164237209.\n"
        "https://25291867.fs1.hubspotusercontent-eu1.net/img.png"
    )
    assert scrub_pii(raw) == raw
