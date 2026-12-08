"""SAP SuccessFactors Career Site Builder sitemap + job page reader."""

from __future__ import annotations

import html
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from urllib.parse import urlparse

from collector.readers.base import FormatChangeError, NormalizedPosting, ReadResult
from collector.readers.common import (
    DANISH_CITIES_MAP,
    clean_ad_text,
    infer_work_mode_from_text,
    lookup_danish_city,
)
from collector.shared.config import CompanyConfig
from collector.shared.http import PoliteFetcher
from collector.shared.title_classifier import is_it_cp_title

_JOB_URL_RE = re.compile(r"/job/([^/]+)/(\d+)/?$")
_TRAILING_DUP_RE = re.compile(r"(?:\s+(?:DK|\d{1,2}))+$", re.IGNORECASE)


class _DescriptionExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self._capture_depth = 0
        self._chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._capture_depth > 0:
            self._capture_depth += 1
            self._chunks.append(f"<{tag}>")
            return
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if attr_map.get("itemprop", "").lower() == "description" or "jobdescription" in attr_map.get(
            "class", ""
        ).lower():
            self._capture_depth = 1

    def handle_endtag(self, tag: str) -> None:
        if self._capture_depth > 0:
            self._capture_depth -= 1
            if self._capture_depth > 0:
                self._chunks.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        if self._capture_depth > 0:
            self._chunks.append(data)

    def handle_entityref(self, name: str) -> None:
        if self._capture_depth > 0:
            self._chunks.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        if self._capture_depth > 0:
            self._chunks.append(f"&#{name};")

    def extracted_html(self) -> str:
        return "".join(self._chunks).strip()


def _extract_city_and_title(slug: str) -> tuple[str | None, str]:
    decoded = html.unescape(urllib.parse.unquote(slug))
    parts = [p for p in decoded.split("-") if p != ""]
    if not parts:
        return None, ""

    # Handle optional leading country prefix like "DK-Ballerup-..."
    if parts[0].upper() == "DK" and len(parts) >= 2:
        parts = parts[1:]

    city: str | None = None
    consumed = 0
    if len(parts) >= 2:
        two_word = lookup_danish_city(f"{parts[0]} {parts[1]}")
        if two_word:
            city = two_word
            consumed = 2
    if city is None:
        one_word = lookup_danish_city(parts[0])
        if one_word:
            city = one_word
            consumed = 1
    # Also handle slugs ending with "-DK" or "-Denmark" when city isn't at start
    if city is None and parts[-1].lower() in {"dk", "denmark", "danmark"}:
        city = ""
        consumed = 0

    if city is None:
        return None, ""

    title_tokens = parts[consumed:]
    raw_title = " ".join(title_tokens)
    raw_title = _TRAILING_DUP_RE.sub("", raw_title).strip()
    raw_title = " ".join(raw_title.split())
    return city, raw_title or decoded.replace("-", " ")


def parse_sap_sitemap_urls(
    xml_bytes: bytes, *, brand_filter: str | None = None
) -> tuple[int, list[dict[str, str]]]:
    """Parse a SAP CSB sitemap XML into raw job count and Danish candidate dicts."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise FormatChangeError(f"Unreadable XML in sap_sitemap: {exc}") from exc

    local_root = root.tag.split("}")[-1].lower()
    if local_root not in {"urlset", "sitemapindex"}:
        raise FormatChangeError(f"Unexpected root element {root.tag!r} in sap_sitemap")

    locs = [el.text.strip() for el in root.findall(".//{*}loc") if el.text and el.text.strip()]
    job_urls = [u for u in locs if "/job/" in u]
    if brand_filter:
        job_urls = [u for u in job_urls if brand_filter in u]

    danish_candidates: list[dict[str, str]] = []
    for url in job_urls:
        path = urlparse(url).path
        match = _JOB_URL_RE.search(path)
        if not match:
            raise FormatChangeError(f"Job URL does not match /job/<slug>/<id>: {url}")
        slug, job_id = match.groups()
        city, title = _extract_city_and_title(slug)
        if city is None:
            continue
        danish_candidates.append(
            {
                "source_job_id": job_id,
                "title": title,
                "url": url,
                "city": city,
            }
        )

    return len(job_urls), danish_candidates


def parse_sap_job_page(html_text: str) -> str:
    """Extract scrubbed job description text from a SAP CSB job HTML page."""
    parser = _DescriptionExtractor()
    parser.feed(html_text)
    parser.close()
    raw_inner = parser.extracted_html()
    if not raw_inner:
        raise FormatChangeError("Missing itemprop='description' block on sap_sitemap job page")
    cleaned = clean_ad_text(raw_inner)
    if not cleaned:
        raise FormatChangeError("Empty itemprop='description' block on sap_sitemap job page")
    return cleaned


def read(
    company: CompanyConfig,
    fetcher: PoliteFetcher,
    *,
    max_detail_fetches: int | None = None,
    cached_primary: tuple[int | None, bytes] | None = None,
    known_text_ids: set[str] | None = None,
    priority_detail_ids: set[str] | None = None,
) -> ReadResult:
    """Fetch SAP CSB sitemap.xml and fetch IT/CP job pages (capped by max_detail_fetches)."""
    started = time.monotonic()
    sitemap_url = f"https://{company.source['host']}/sitemap.xml"

    total_requests = 0
    total_bytes = 0
    warnings: list[str] = []

    if cached_primary is not None:
        http_status, raw_body = cached_primary
    else:
        res = fetcher.get(sitemap_url)
        total_requests += 1
        total_bytes += len(res.body or b"")
        http_status = res.http_status
        if res.status in ("blocked", "error") or res.body is None:
            return ReadResult(
                status="blocked" if res.status == "blocked" else "error",
                requests=total_requests,
                bytes=total_bytes,
                seconds=time.monotonic() - started,
                http_status=http_status,
                error=res.error,
            )
        raw_body = res.body

    try:
        root = ET.fromstring(raw_body)
    except ET.ParseError as exc:
        return ReadResult(
            status="error",
            requests=total_requests,
            bytes=total_bytes,
            seconds=time.monotonic() - started,
            http_status=http_status,
            error=f"format_change: unreadable sitemap XML: {exc}",
            primary_raw_body=raw_body,
            primary_raw_ext="xml",
        )

    raw_count = 0
    candidates: list[dict[str, str]] = []
    local_root = root.tag.split("}")[-1].lower()

    try:
        if local_root == "sitemapindex":
            child_locs = [
                el.text.strip() for el in root.findall(".//{*}loc") if el.text and el.text.strip()
            ]
            for child_url in child_locs[:10]:
                child_res = fetcher.get(child_url)
                total_requests += 1
                total_bytes += len(child_res.body or b"")
                if child_res.status in ("blocked", "error") or child_res.body is None:
                    return ReadResult(
                        status="blocked" if child_res.status == "blocked" else "error",
                        requests=total_requests,
                        bytes=total_bytes,
                        seconds=time.monotonic() - started,
                        http_status=child_res.http_status,
                        error=child_res.error,
                        primary_raw_body=raw_body,
                        primary_raw_ext="xml",
                    )
                c_raw, c_cand = parse_sap_sitemap_urls(
                    child_res.body, brand_filter=company.brand_filter
                )
                raw_count += c_raw
                candidates.extend(c_cand)
        else:
            raw_count, candidates = parse_sap_sitemap_urls(
                raw_body, brand_filter=company.brand_filter
            )
    except FormatChangeError as exc:
        return ReadResult(
            status="error",
            requests=total_requests,
            bytes=total_bytes,
            seconds=time.monotonic() - started,
            http_status=http_status,
            error=f"format_change: {exc}",
            primary_raw_body=raw_body,
            primary_raw_ext="xml",
        )

    # Deduplicate by source_job_id while preserving order
    seen_ids: set[str] = set()
    unique_candidates: list[dict[str, str]] = []
    for item in candidates:
        if item["source_job_id"] not in seen_ids:
            seen_ids.add(item["source_job_id"])
            unique_candidates.append(item)

    known_ids = known_text_ids or set()
    priority_ids = priority_detail_ids or set()
    detail_eligible = 0
    detail_performed = 0

    # Determine which IT/CP candidates get fetched this run (priority_ids oldest-first, then new)
    it_candidates = [
        item
        for item in unique_candidates
        if is_it_cp_title(item["title"]) and item["source_job_id"] not in known_ids
    ]
    detail_eligible = len(it_candidates)
    ordered_to_fetch = sorted(
        it_candidates,
        key=lambda it: (0 if it["source_job_id"] in priority_ids else 1),
    )
    fetch_ids: set[str] = set()
    for it in ordered_to_fetch:
        if max_detail_fetches is None or len(fetch_ids) < max_detail_fetches:
            fetch_ids.add(it["source_job_id"])

    postings: list[NormalizedPosting] = []

    for item in unique_candidates:
        job_id = item["source_job_id"]
        text: str | None = None
        work_mode = "no text"
        work_mode_source: str | None = None
        text_pending = False

        if is_it_cp_title(item["title"]) and job_id not in known_ids:
            if job_id in fetch_ids:
                detail_res = fetcher.get(item["url"])
                total_requests += 1
                total_bytes += len(detail_res.body or b"")
                detail_performed += 1
                if detail_res.status == "ok" and detail_res.body is not None:
                    try:
                        text = parse_sap_job_page(detail_res.text)
                        work_mode, work_mode_source = infer_work_mode_from_text(text)
                    except FormatChangeError as exc:
                        warnings.append(f"{company.id}: detail {job_id}: {exc}")
                        text_pending = True
                else:
                    warnings.append(
                        f"{company.id}: detail fetch failed ({detail_res.http_status}) for {job_id}"
                    )
                    text_pending = True
            else:
                text_pending = True

        postings.append(
            NormalizedPosting(
                source_job_id=job_id,
                title=item["title"],
                url=item["url"],
                city=item["city"],
                country="Denmark",
                published_date=None,
                work_mode=work_mode,
                work_mode_source=work_mode_source,
                text=text,
                text_pending=text_pending,
            )
        )

    return ReadResult(
        status="complete",
        postings=postings,
        requests=total_requests,
        bytes=total_bytes,
        seconds=time.monotonic() - started,
        warnings=warnings,
        raw_count=raw_count,
        http_status=http_status,
        detail_fetches_eligible=detail_eligible,
        detail_fetches_performed=detail_performed,
        primary_raw_body=raw_body,
        primary_raw_ext="xml",
    )
