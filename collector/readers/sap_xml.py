"""SAP SuccessFactors classic XML feed reader."""

from __future__ import annotations

import html
import re
import time
import xml.etree.ElementTree as ET

from collector.readers.base import FormatChangeError, NormalizedPosting, ReadResult
from collector.readers.common import (
    clean_ad_text,
    extract_apply_deadline,
    extract_employment_type,
    infer_work_mode_from_text,
    is_denmark_country,
    sanitize_source_extra,
)
from collector.shared.config import CompanyConfig
from collector.shared.http import PoliteFetcher

_DD_MM_YYYY_RE = re.compile(r"^(\d{2})/(\d{2})/(\d{4})$")


def build_feed_url(source: dict) -> str:
    """Build the SAP SuccessFactors classic XML feed URL."""
    host = source["host"]
    company = source["company"]
    return f"https://{host}/career?company={company}&career_ns=job_listing_summary&resultType=XML"


def build_job_url(source: dict, req_id: str) -> str:
    """Build the direct posting URL for a SAP classic job."""
    host = source["host"]
    company = source["company"]
    return (
        f"https://{host}/career?company={company}"
        f"&career_ns=job_listing&navBarLevel=JOB_SEARCH&career_job_req_id={req_id}"
    )


def _read_filter_value(element: ET.Element) -> str:
    value_el = element.find("value")
    if value_el is not None:
        return "".join(value_el.itertext()).strip()
    raw = "".join(element.itertext()).strip()
    lines = [line.strip() for line in raw.splitlines() if line.strip()]
    if len(lines) >= 2:
        return lines[-1]
    return lines[0] if lines else ""


def _parse_posted_date(raw_date: str) -> str | None:
    match = _DD_MM_YYYY_RE.match(raw_date.strip())
    if not match:
        return None
    day, month, year = match.groups()
    return f"{year}-{month}-{day}"


def _extract_city(job_el: ET.Element) -> str:
    for child in job_el:
        if not child.tag.startswith("filter"):
            continue
        label_el = child.find("label")
        if label_el is not None:
            label_text = "".join(label_el.itertext()).strip().lower()
            if label_text in {"city", "posting location"}:
                val = _read_filter_value(child)
                if label_text == "posting location" and "," in val:
                    return val.split(",", 1)[0].strip()
                return val
    return ""


def _extract_seniority_hint(job_el: ET.Element) -> str | None:
    for child in job_el:
        if not child.tag.startswith("filter"):
            continue
        label_el = child.find("label")
        if label_el is not None:
            label_text = "".join(label_el.itertext()).strip().lower()
            if label_text in {"seniority", "seniority level", "career level", "experience level"}:
                val = _read_filter_value(child)
                if val:
                    return val
    return None


def parse_sap_xml(xml_bytes: bytes, company: CompanyConfig) -> tuple[int, list[NormalizedPosting]]:
    """Parse a SAP SuccessFactors classic XML response into NormalizedPostings."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise FormatChangeError(f"Unreadable XML in sap_xml: {exc}") from exc

    root_tag = root.tag.split("}")[-1]
    if root_tag not in {"Jobs", "jobs", "Envelope"} and root.find(".//Job") is None:
        raise FormatChangeError(f"Unexpected root element {root.tag!r} in sap_xml")

    country_field = company.source["country_field"]
    if country_field == "TO_CHECK_IN_ROUND_1":
        raise FormatChangeError(f"{company.id}: country_field placeholder not resolved")

    jobs = root.findall("./Job")
    if not jobs:
        jobs = root.findall(".//Job")

    postings: list[NormalizedPosting] = []
    for job_el in jobs:
        req_el = job_el.find("ReqId")
        if req_el is None:
            raise FormatChangeError("Missing 'ReqId' tag in sap_xml Job")
        req_id = "".join(req_el.itertext()).strip()
        if not req_id:
            raise FormatChangeError("Empty 'ReqId' tag in sap_xml Job")

        title_el = job_el.find("JobTitle")
        if title_el is None:
            raise FormatChangeError("Missing 'JobTitle' tag in sap_xml Job")
        title = html.unescape("".join(title_el.itertext()).strip())
        if not title:
            raise FormatChangeError("Empty 'JobTitle' tag in sap_xml Job")

        desc_el = job_el.find("Job-Description")
        if desc_el is None:
            raise FormatChangeError("Missing 'Job-Description' tag in sap_xml Job")

        country_el = job_el.find(country_field)
        if country_el is None:
            raise FormatChangeError(f"Missing country filter tag '{country_field}' in sap_xml Job")
        country_val = _read_filter_value(country_el)
        if not is_denmark_country(country_val):
            continue

        posted_el = job_el.find("Posted-Date")
        published_date = (
            _parse_posted_date("".join(posted_el.itertext())) if posted_el is not None else None
        )

        text = clean_ad_text("".join(desc_el.itertext()))
        work_mode, work_mode_source = infer_work_mode_from_text(text)
        filters_extra: dict[str, str] = {}
        for child in job_el:
            if child.tag.startswith("filter"):
                lbl_el = child.find("label")
                lbl = "".join(lbl_el.itertext()).strip() if lbl_el is not None else child.tag
                val = _read_filter_value(child)
                if lbl and val:
                    filters_extra[lbl] = val
        emp_feed = filters_extra.get("Part Time / Full Time") or filters_extra.get("Employment Type")

        postings.append(
            NormalizedPosting(
                source_job_id=req_id,
                title=title,
                url=build_job_url(company.source, req_id),
                city=_extract_city(job_el),
                country="Denmark",
                published_date=published_date,
                work_mode=work_mode,
                work_mode_source=work_mode_source,
                text=text,
                seniority_hint=_extract_seniority_hint(job_el),
                source_extra=sanitize_source_extra(filters_extra),
                apply_deadline=extract_apply_deadline(text),
                employment_type=extract_employment_type(title, text, feed_value=emp_feed),
            )
        )

    return len(jobs), postings


def read(company: CompanyConfig, fetcher: PoliteFetcher) -> ReadResult:
    """Fetch and parse a SAP SuccessFactors classic XML feed (1 request)."""
    started = time.monotonic()
    url = build_feed_url(company.source)
    res = fetcher.get(url)
    elapsed = time.monotonic() - started

    if res.status in ("blocked", "error") or res.body is None:
        return ReadResult(
            status="blocked" if res.status == "blocked" else "error",
            requests=1,
            bytes=len(res.body or b""),
            seconds=elapsed,
            http_status=res.http_status,
            error=res.error,
        )

    try:
        raw_count, postings = parse_sap_xml(res.body, company)
    except FormatChangeError as exc:
        return ReadResult(
            status="error",
            requests=1,
            bytes=len(res.body),
            seconds=elapsed,
            http_status=res.http_status,
            error=f"format_change: {exc}",
            primary_raw_body=res.body,
            primary_raw_ext="xml",
        )

    return ReadResult(
        status="complete",
        postings=postings,
        requests=1,
        bytes=len(res.body),
        seconds=elapsed,
        raw_count=raw_count,
        http_status=res.http_status,
        primary_raw_body=res.body,
        primary_raw_ext="xml",
    )
