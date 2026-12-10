"""Shared types and errors for all Company Watch Denmark readers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal


class FormatChangeError(ValueError):
    """Raised loudly when an expected vendor field or tag is missing."""


@dataclass(frozen=True)
class NormalizedPosting:
    """Normalized posting record returned by every reader before DB/label storage."""

    source_job_id: str
    title: str
    url: str
    city: str
    country: str
    published_date: str | None
    work_mode: str
    work_mode_source: str | None
    text: str | None
    external_path: str | None = None
    text_pending: bool = False
    seniority_hint: str | None = None
    source_extra: dict[str, Any] | None = None
    apply_deadline: str | None = None
    employment_type: str = "unknown"
    cities: list[str] | None = None
    employer_name: str | None = None


@dataclass
class ReadResult:
    """Result of reading one company's career source."""

    status: Literal["complete", "incomplete", "blocked", "error"]
    postings: list[NormalizedPosting] = field(default_factory=list)
    requests: int = 0
    bytes: int = 0
    seconds: float = 0.0
    warnings: list[str] = field(default_factory=list)
    raw_count: int = 0
    http_status: int | None = None
    error: str | None = None
    detail_fetches_eligible: int = 0
    detail_fetches_performed: int = 0
    primary_raw_body: bytes | None = None
    primary_raw_ext: str = ""
