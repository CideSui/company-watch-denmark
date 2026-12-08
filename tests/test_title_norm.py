"""Unit tests for collector.shared.title_norm."""

from __future__ import annotations

from collector.shared.title_norm import title_norm


def test_lowercasing_punctuation_and_spaces() -> None:
    assert title_norm("  Software   Engineer (C++ / Embedded-Linux)! ") == (
        "software engineer c++ embedded linux"
    )
    assert title_norm("Backend Developer C# (m/f/d) - Copenhagen") == (
        "backend developer c#"
    )


def test_html_entities_decoded() -> None:
    assert title_norm("R&amp;D Engineer &ndash; Power Electronics") == (
        "r d engineer power electronics"
    )


def test_strips_comma_and_compound_city_suffixes() -> None:
    assert title_norm("Advanced Systems Engineer, Lystrup") == "advanced systems engineer"
    assert (
        title_norm("Contract Manager, Program Excellence (PrX), Soeborg or Lystrup")
        == "contract manager program excellence prx"
    )
    assert title_norm("SW Engineer - Backend Developer, Aalborg or Broendby") == (
        "sw engineer backend developer"
    )


def test_same_role_with_different_city_suffixes_matches() -> None:
    a = title_norm("Firmware Engineer, Lystrup")
    b = title_norm("Firmware Engineer - Copenhagen")
    c = title_norm("Firmware Engineer (Aarhus)")
    assert a == b == c == "firmware engineer"


def test_strips_bare_trailing_city_with_long_title() -> None:
    assert (
        title_norm("Warehouse Assistants - dag- og aftenhold Lystrup")
        == "warehouse assistants dag og aftenhold"
    )


def test_preserves_titles_without_location_suffix() -> None:
    assert title_norm("Senior Test Engineer") == "senior test engineer"
    assert title_norm("Engineer II, Electronics Hardware Design") == (
        "engineer ii electronics hardware design"
    )
