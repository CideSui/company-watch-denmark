"""Tests for companies.yaml loading and schema validation."""

from __future__ import annotations

import warnings
from pathlib import Path

import pytest
import yaml

from collector.shared.config import ConfigError, load_config

REPO_ROOT = Path(__file__).resolve().parent.parent


def _write_yaml(tmp_path: Path, payload: dict) -> Path:
    path = tmp_path / "companies.yaml"
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return path


def _valid_company(**overrides) -> dict:
    base = {
        "id": "acme",
        "name": "Acme ApS",
        "important": False,
        "reader": "rss",
        "vendor": "teamtailor",
        "source": {"feed": "https://acme.example/jobs.rss"},
    }
    base.update(overrides)
    return base


def test_real_companies_yaml_loads_32_sources_and_candidates_group_c() -> None:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        result = load_config(REPO_ROOT / "companies.yaml")

    assert len(result.companies) == 32
    assert sum(1 for c in result.companies if c.source_kind == "company") == 31
    assert sum(1 for c in result.companies if c.source_kind == "portal") == 1
    assert sum(1 for c in result.companies if c.important) == 12
    assert result.pending == []
    assert len(result.candidates) == 8
    assert len(result.group_c) == 14
    assert result.warnings == []
    assert caught == []


def test_round1_placeholder_emits_warning(tmp_path: Path) -> None:
    path = _write_yaml(
        tmp_path,
        {
            "companies": [
                _valid_company(
                    reader="sap_xml",
                    vendor="successfactors_classic",
                    robots_exception=True,
                    source={
                        "host": "career5.successfactors.eu",
                        "company": "bangolufse",
                        "country_field": "TO_CHECK_IN_ROUND_1",
                    },
                )
            ]
        },
    )
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        result = load_config(path)

    assert len(result.warnings) == 1
    assert "TO_CHECK_IN_ROUND_1" in result.warnings[0]
    assert len(caught) == 1


def test_duplicate_id_fails(tmp_path: Path) -> None:
    path = _write_yaml(tmp_path, {"companies": [_valid_company(), _valid_company()]})
    with pytest.raises(ConfigError, match="Duplicate company id"):
        load_config(path)


def test_unknown_reader_fails(tmp_path: Path) -> None:
    path = _write_yaml(tmp_path, {"companies": [_valid_company(reader="graphql")]})
    with pytest.raises(ConfigError, match="unknown reader"):
        load_config(path)


@pytest.mark.parametrize(
    ("reader", "vendor", "source", "missing_key"),
    [
        ("sap_xml", "successfactors_classic", {"host": "h", "company": "c"}, "country_field"),
        ("sap_sitemap", "successfactors_csb", {}, "host"),
        ("workday", "workday", {"host": "h", "tenant": "t"}, "sites"),
        ("rss", "teamtailor", {}, "feed"),
        ("json_api", "recruitee", {}, "url"),
        ("schema_page", "hitalento", {}, "listing"),
    ],
)
def test_missing_required_source_field_fails(
    tmp_path: Path, reader: str, vendor: str, source: dict, missing_key: str
) -> None:
    path = _write_yaml(
        tmp_path,
        {"companies": [_valid_company(reader=reader, vendor=vendor, source=source)]},
    )
    with pytest.raises(ConfigError, match=missing_key):
        load_config(path)


@pytest.mark.parametrize("vendor", ["teamtailor", "talentsoft"])
def test_robots_exception_disallowed_vendor_fails(tmp_path: Path, vendor: str) -> None:
    path = _write_yaml(
        tmp_path,
        {
            "companies": [
                _valid_company(
                    reader="rss",
                    vendor=vendor,
                    robots_exception=True,
                    source={"feed": "https://example.com/jobs.rss"},
                )
            ]
        },
    )
    with pytest.raises(ConfigError, match="robots_exception"):
        load_config(path)


@pytest.mark.parametrize(
    ("reader", "vendor", "source"),
    [
        (
            "sap_xml",
            "successfactors_classic",
            {"host": "career5.successfactors.eu", "company": "termaas", "country_field": "filter4"},
        ),
        (
            "rss",
            "hr_manager",
            {"feed": "https://api.hr-manager.net/JobPortal.svc/skov/PositionList/rss/"},
        ),
    ],
)
def test_robots_exception_allowed_vendors(
    tmp_path: Path, reader: str, vendor: str, source: dict
) -> None:
    path = _write_yaml(
        tmp_path,
        {
            "companies": [
                _valid_company(
                    reader=reader,
                    vendor=vendor,
                    robots_exception=True,
                    source=source,
                )
            ]
        },
    )
    result = load_config(path)
    assert len(result.companies) == 1
    assert result.companies[0].robots_exception is True
