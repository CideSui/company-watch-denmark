"""Load and validate companies.yaml against Data Contract v2."""

from __future__ import annotations

import re
import warnings
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ALLOWED_READERS: frozenset[str] = frozenset(
    {"sap_xml", "sap_sitemap", "workday", "rss", "json_api", "schema_page"}
)

ROBOTS_EXCEPTION_VENDORS: frozenset[str] = frozenset(
    {"successfactors_classic", "hr_manager"}
)

READER_ALLOWED_VENDORS: dict[str, frozenset[str]] = {
    "sap_xml": frozenset({"successfactors_classic"}),
    "sap_sitemap": frozenset({"successfactors_csb"}),
    "workday": frozenset({"workday"}),
    "rss": frozenset({"teamtailor", "talentsoft", "hr_manager"}),
    "json_api": frozenset({"recruitee", "ashby", "smartrecruiters", "jibe", "novonordisk_aem", "lever"}),
    "schema_page": frozenset({"hitalento", "robotic_careers_html"}),
}

REQUIRED_SOURCE_FIELDS: dict[str, tuple[str, ...]] = {
    "sap_xml": ("host", "company", "country_field"),
    "sap_sitemap": ("host",),
    "workday": ("host", "tenant", "sites"),
    "rss": ("feed",),
    "json_api": ("url",),
    "schema_page": ("listing",),
}

_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_PLACEHOLDER_PATTERNS = ("to_check_in_round_1", "fix in round 1")


class ConfigError(ValueError):
    """Raised when companies.yaml fails schema or contract validation."""


@dataclass(frozen=True)
class CompanyConfig:
    """Validated watchlist entry for one company."""

    id: str
    name: str
    important: bool
    reader: str
    vendor: str
    source: dict[str, Any]
    robots_exception: bool = False
    group: str = "A"
    brand_filter: str | None = None
    evidence_url: str | None = None
    careers_url: str | None = None
    source_kind: str = "company"


@dataclass
class ConfigLoadResult:
    """Result of loading companies.yaml."""

    companies: list[CompanyConfig] = field(default_factory=list)
    pending: list[dict[str, Any]] = field(default_factory=list)
    candidates: list[dict[str, Any]] = field(default_factory=list)
    group_c: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _require_non_empty_str(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{label} must be a non-empty string")
    return value.strip()


def _check_placeholders(company_id: str, obj: Any, prefix: str, out: list[str]) -> None:
    if isinstance(obj, str):
        lowered = obj.lower()
        if any(pat in lowered for pat in _PLACEHOLDER_PATTERNS):
            msg = f"{company_id}: {prefix} has Round 1 placeholder: {obj}"
            out.append(msg)
            warnings.warn(msg, UserWarning, stacklevel=3)
    elif isinstance(obj, dict):
        for key, val in obj.items():
            _check_placeholders(company_id, val, f"{prefix}.{key}", out)
    elif isinstance(obj, list):
        for idx, val in enumerate(obj):
            _check_placeholders(company_id, val, f"{prefix}[{idx}]", out)


def _validate_source(company_id: str, reader: str, source: Any) -> dict[str, Any]:
    if not isinstance(source, dict):
        raise ConfigError(f"{company_id}: 'source' must be a mapping")

    for req_key in REQUIRED_SOURCE_FIELDS[reader]:
        if req_key not in source:
            raise ConfigError(
                f"{company_id}: missing required source field '{req_key}' for reader '{reader}'"
            )
        val = source[req_key]
        if reader == "workday" and req_key == "sites":
            if not isinstance(val, list) or not val or not all(
                isinstance(item, str) and item.strip() for item in val
            ):
                raise ConfigError(
                    f"{company_id}: source.sites must be a non-empty list of strings"
                )
        else:
            _require_non_empty_str(val, f"{company_id}: source.{req_key}")

    if reader == "workday" and "filter" in source:
        flt = source["filter"]
        if isinstance(flt, dict):
            if not flt:
                raise ConfigError(f"{company_id}: source.filter mapping must be non-empty")
        else:
            _require_non_empty_str(flt, f"{company_id}: source.filter")

    return dict(source)


def _validate_company(entry: Any, seen_ids: set[str], warnings_out: list[str]) -> CompanyConfig:
    if not isinstance(entry, dict):
        raise ConfigError("Each company entry must be a mapping")

    company_id = _require_non_empty_str(entry.get("id"), "company.id")
    if not _SLUG_RE.match(company_id):
        raise ConfigError(f"{company_id}: id must be a lower-case slug")
    if company_id in seen_ids:
        raise ConfigError(f"Duplicate company id: {company_id}")
    seen_ids.add(company_id)

    name = _require_non_empty_str(entry.get("name"), f"{company_id}: name")

    important = entry.get("important")
    if not isinstance(important, bool):
        raise ConfigError(f"{company_id}: 'important' must be a boolean")

    reader = _require_non_empty_str(entry.get("reader"), f"{company_id}: reader")
    if reader not in ALLOWED_READERS:
        raise ConfigError(
            f"{company_id}: unknown reader '{reader}' (allowed: {sorted(ALLOWED_READERS)})"
        )

    vendor = _require_non_empty_str(entry.get("vendor"), f"{company_id}: vendor")
    allowed_vendors = READER_ALLOWED_VENDORS[reader]
    if vendor not in allowed_vendors:
        raise ConfigError(
            f"{company_id}: invalid vendor '{vendor}' for reader '{reader}' "
            f"(allowed: {sorted(allowed_vendors)})"
        )

    robots_exception = entry.get("robots_exception", False)
    if not isinstance(robots_exception, bool):
        raise ConfigError(f"{company_id}: 'robots_exception' must be a boolean")
    if robots_exception and vendor not in ROBOTS_EXCEPTION_VENDORS:
        raise ConfigError(
            f"{company_id}: robots_exception=true is only allowed for "
            f"{sorted(ROBOTS_EXCEPTION_VENDORS)}, got '{vendor}'"
        )

    group = entry.get("group", "A")
    if group not in ("A", "C"):
        raise ConfigError(f"{company_id}: 'group' must be 'A' or 'C', got {group!r}")

    source = _validate_source(company_id, reader, entry.get("source"))

    brand_filter = entry.get("brand_filter") or source.get("brand_filter")
    if brand_filter is not None:
        brand_filter = _require_non_empty_str(brand_filter, f"{company_id}: brand_filter")

    for key, val in entry.items():
        if key == "source":
            _check_placeholders(company_id, val, "source", warnings_out)
        else:
            _check_placeholders(company_id, val, key, warnings_out)

    evidence_url = entry.get("evidence_url")
    careers_url = entry.get("careers_url")
    if careers_url is not None:
        careers_url = _require_non_empty_str(careers_url, f"{company_id}: careers_url")
    source_kind = entry.get("source_kind", "company")
    if source_kind not in ("company", "portal"):
        raise ConfigError(f"{company_id}: 'source_kind' must be 'company' or 'portal'")

    return CompanyConfig(
        id=company_id,
        name=name,
        important=important,
        reader=reader,
        vendor=vendor,
        source=source,
        robots_exception=robots_exception,
        group=group,
        brand_filter=brand_filter,
        evidence_url=str(evidence_url) if evidence_url is not None else None,
        careers_url=careers_url,
        source_kind=source_kind,
    )


def load_config(path: str | Path) -> ConfigLoadResult:
    """Load and validate companies.yaml, returning active companies, pending, and warnings."""
    config_path = Path(path)
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ConfigError("Root of companies.yaml must be a mapping")

    raw_companies = raw.get("companies")
    if not isinstance(raw_companies, list):
        raise ConfigError("'companies' must be a list")

    raw_pending = raw.get("pending", [])
    if raw_pending is None:
        raw_pending = []
    if not isinstance(raw_pending, list):
        raise ConfigError("'pending' must be a list when present")

    seen_ids: set[str] = set()
    result = ConfigLoadResult()

    for entry in raw_companies:
        result.companies.append(_validate_company(entry, seen_ids, result.warnings))

    for pending_entry in raw_pending:
        if not isinstance(pending_entry, dict):
            raise ConfigError("Each pending entry must be a mapping")
        pending_id = _require_non_empty_str(pending_entry.get("id"), "pending.id")
        if pending_id in seen_ids:
            raise ConfigError(f"Duplicate company id in pending: {pending_id}")
        seen_ids.add(pending_id)
        result.pending.append(dict(pending_entry))

    for list_key, target_list in (
        ("candidates", result.candidates),
        ("group_c", result.group_c),
    ):
        raw_extra = raw.get(list_key) or []
        if not isinstance(raw_extra, list):
            raise ConfigError(f"'{list_key}' must be a list when present")
        for item in raw_extra:
            if not isinstance(item, dict):
                raise ConfigError(f"Each {list_key} entry must be a mapping")
            target_list.append(dict(item))

    return result
