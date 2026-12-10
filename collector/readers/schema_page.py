"""schema.org JobPosting JSON-LD reader (Gatehouse Satcom / HiTalento)."""

from __future__ import annotations

import html
import json
import re
import time
from typing import Any
from urllib.parse import urljoin, urlparse

from collector.readers.base import FormatChangeError, NormalizedPosting, ReadResult
from collector.readers.common import (
    clean_ad_text,
    extract_apply_deadline,
    extract_employment_type,
    find_danish_city_in_text,
    infer_work_mode_from_text,
    is_denmark_country,
    lookup_danish_city,
    sanitize_source_extra,
)
from collector.shared.config import CompanyConfig
from collector.shared.http import PoliteFetcher

_JSON_LD_RE = re.compile(
    r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)
_CANONICAL_RE = re.compile(
    r'<link[^>]+rel=["\']canonical["\'][^>]+href=["\']([^"\']+)["\']',
    re.IGNORECASE,
)
_OG_URL_RE = re.compile(
    r'<meta[^>]+property=["\']og:url["\'][^>]+content=["\']([^"\']+)["\']',
    re.IGNORECASE,
)
_QUILL_RE = re.compile(
    r'<div[^>]+class=["\'][^"\']*\bquill\b[^"\']*["\'][^>]*>(.*?)</div>',
    re.IGNORECASE | re.DOTALL,
)
_JOB_LINK_RE = re.compile(r'href=["\']([^"\']*?/job/[^"\'#?]+/?)["\']', re.IGNORECASE)
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}")


def _collect_job_postings(obj: Any, out: list[dict[str, Any]]) -> None:
    if isinstance(obj, list):
        for item in obj:
            _collect_job_postings(item, out)
    elif isinstance(obj, dict):
        typ = obj.get("@type")
        if typ == "JobPosting" or (isinstance(typ, list) and "JobPosting" in typ):
            out.append(obj)
        if "@graph" in obj:
            _collect_job_postings(obj["@graph"], out)


def _extract_location(job_location: Any) -> tuple[str, str]:
    loc = job_location[0] if isinstance(job_location, list) and job_location else job_location
    if not isinstance(loc, dict):
        return "", ""
    addr = loc.get("address")
    if isinstance(addr, list) and addr:
        addr = addr[0]
    if not isinstance(addr, dict):
        return "", ""
    city = str(addr.get("addressLocality") or "").strip()
    country = addr.get("addressCountry")
    if isinstance(country, dict):
        country = country.get("name") or ""
    return city, str(country or "").strip()


def parse_schema_job_page(html_text: str, *, page_url: str = "") -> list[NormalizedPosting]:
    """Parse one HTML page containing schema.org JobPosting JSON-LD block(s)."""
    blocks = _JSON_LD_RE.findall(html_text)
    job_postings: list[dict[str, Any]] = []
    for block in blocks:
        stripped = block.strip()
        if not stripped:
            continue
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        _collect_job_postings(parsed, job_postings)

    if not job_postings:
        raise FormatChangeError("Missing 'JobPosting' JSON-LD block in schema_page")

    fallback_url = page_url
    if not fallback_url:
        can_m = _CANONICAL_RE.search(html_text)
        og_m = _OG_URL_RE.search(html_text)
        fallback_url = (can_m.group(1) if can_m else (og_m.group(1) if og_m else "")).strip()

    quill_m = _QUILL_RE.search(html_text)
    quill_text = clean_ad_text(quill_m.group(1)) if quill_m else None

    results: list[NormalizedPosting] = []
    for jp in job_postings:
        title = html.unescape(str(jp.get("title") or "").strip())
        if not title:
            raise FormatChangeError("Missing 'title' in JobPosting JSON-LD")
        if "description" not in jp:
            raise FormatChangeError("Missing 'description' in JobPosting JSON-LD")
        if "jobLocation" not in jp:
            raise FormatChangeError("Missing 'jobLocation' in JobPosting JSON-LD")

        url = str(jp.get("url") or fallback_url).strip()
        if not url:
            raise FormatChangeError("Missing posting 'url' in JobPosting JSON-LD")

        path_parts = [p for p in urlparse(url).path.split("/") if p]
        source_job_id = path_parts[-1] if path_parts else url

        city, country_raw = _extract_location(jp.get("jobLocation"))
        is_dk = is_denmark_country(country_raw) or bool(lookup_danish_city(city))
        if not is_dk:
            continue

        date_posted = str(jp.get("datePosted") or "").strip()
        published_date = date_posted[:10] if _ISO_DATE_RE.match(date_posted) else None

        ld_text = clean_ad_text(str(jp.get("description") or ""))
        text = quill_text if (quill_text and len(quill_text) > len(ld_text or "")) else ld_text
        work_mode, work_mode_source = infer_work_mode_from_text(text)

        emp_raw = str(jp.get("employmentType") or "").strip() or None
        valid_through = str(jp.get("validThrough") or "").strip() or None
        extra = sanitize_source_extra(
            {
                "employmentType": emp_raw,
                "validThrough": valid_through,
                "industry": jp.get("industry"),
                "occupationalCategory": jp.get("occupationalCategory"),
            }
        )
        results.append(
            NormalizedPosting(
                source_job_id=source_job_id,
                title=title,
                url=url,
                city=city,
                country="Denmark",
                published_date=published_date,
                work_mode=work_mode,
                work_mode_source=work_mode_source,
                text=text,
                source_extra=extra,
                apply_deadline=extract_apply_deadline(text, valid_through),
                employment_type=extract_employment_type(title, text, feed_value=emp_raw),
            )
        )

    return results


_NKT_JOB_RE = re.compile(r'<li\s+class="nkt-job"([^>]*)>(.*?)</li>', re.IGNORECASE | re.DOTALL)
_ATTR_RE = re.compile(r'([\w-]+)="([^"]*)"')
_JOBPOSTID_RE = re.compile(r"jobpostid=(\d+)")


def parse_robotic_careers_html(html_text: str) -> list[NormalizedPosting]:
    """Parse robotic-careers.com listing HTML (<li class='nkt-job'>) into NormalizedPostings."""
    blocks = _NKT_JOB_RE.findall(html_text or "")
    if not blocks:
        raise FormatChangeError("Missing '<li class=\"nkt-job\">' items in robotic_careers_html")

    postings: list[NormalizedPosting] = []
    for attr_str, body in blocks:
        attrs = dict(_ATTR_RE.findall(attr_str))
        href_m = re.search(r'class="nkt-job__link"[^>]*href="([^"]+)"', body, re.IGNORECASE)
        comp_m = re.search(r'class="nkt-job__company"[^>]*>(.*?)</span>', body, re.IGNORECASE | re.DOTALL)
        title_m = re.search(r'class="nkt-job__title"[^>]*>(.*?)</span>', body, re.IGNORECASE | re.DOTALL)
        desc_m = re.search(r'class="nkt-job__desc"[^>]*>(.*?)</span>', body, re.IGNORECASE | re.DOTALL)

        url = html.unescape(href_m.group(1).strip()) if href_m else ""
        title = html.unescape(clean_ad_text(title_m.group(1)) or "").strip() if title_m else ""
        if not url or not title:
            raise FormatChangeError("Missing 'url' or 'title' in nkt-job item")

        id_m = _JOBPOSTID_RE.search(url)
        source_job_id = id_m.group(1) if id_m else url
        employer = html.unescape(clean_ad_text(comp_m.group(1)) or "").strip() if comp_m else None
        text = clean_ad_text(desc_m.group(1)) if desc_m else None
        search_txt = html.unescape(attrs.get("data-search", ""))
        city = find_danish_city_in_text(search_txt) or find_danish_city_in_text(text) or ""
        work_mode, work_mode_source = infer_work_mode_from_text(text)

        raw_dl = attrs.get("data-deadline", "")
        deadline = extract_apply_deadline(text, raw_dl if raw_dl and raw_dl != "0" else None)
        emp_type = extract_employment_type(title, text, feed_value=attrs.get("data-types"))
        extra = sanitize_source_extra(
            {
                "employer": employer,
                "categories": attrs.get("data-categories"),
                "types": attrs.get("data-types"),
                "language": attrs.get("data-language"),
                "search": search_txt,
            }
        )
        postings.append(
            NormalizedPosting(
                source_job_id=source_job_id,
                title=title,
                url=url,
                city=city,
                country="Denmark",
                published_date=None,
                work_mode=work_mode,
                work_mode_source=work_mode_source,
                text=text,
                source_extra=extra,
                apply_deadline=deadline,
                employment_type=emp_type,
                employer_name=employer,
            )
        )
    return postings


def read(company: CompanyConfig, fetcher: PoliteFetcher) -> ReadResult:
    """Fetch a schema_page listing and parse JobPosting JSON-LD from it or its job links."""
    started = time.monotonic()
    listing_url = company.source["listing"]
    res = fetcher.get(listing_url)
    total_requests = 1
    total_bytes = len(res.body or b"")
    warnings: list[str] = []

    if res.status in ("blocked", "error") or res.body is None:
        return ReadResult(
            status="blocked" if res.status == "blocked" else "error",
            requests=total_requests,
            bytes=total_bytes,
            seconds=time.monotonic() - started,
            http_status=res.http_status,
            error=res.error,
        )

    html_text = res.text

    if company.vendor == "robotic_careers_html":
        try:
            postings = parse_robotic_careers_html(html_text)
        except FormatChangeError as exc:
            return ReadResult(
                status="error",
                requests=total_requests,
                bytes=total_bytes,
                seconds=time.monotonic() - started,
                http_status=res.http_status,
                error=f"format_change: {exc}",
                primary_raw_body=res.body,
                primary_raw_ext="html",
            )
        return ReadResult(
            status="complete",
            postings=postings,
            requests=total_requests,
            bytes=total_bytes,
            seconds=time.monotonic() - started,
            raw_count=len(postings),
            http_status=res.http_status,
            primary_raw_body=res.body,
            primary_raw_ext="html",
        )

    # If the listing URL itself embeds JobPosting JSON-LD, parse directly.
    if _JSON_LD_RE.search(html_text):
        try:
            postings = parse_schema_job_page(html_text, page_url=listing_url)
            return ReadResult(
                status="complete",
                postings=postings,
                requests=total_requests,
                bytes=total_bytes,
                seconds=time.monotonic() - started,
                raw_count=len(postings),
                http_status=res.http_status,
                primary_raw_body=res.body,
                primary_raw_ext="html",
            )
        except FormatChangeError:
            pass

    listing_host = urlparse(listing_url).netloc.lower()
    seen_urls: set[str] = set()
    job_urls: list[str] = []
    for raw_href in _JOB_LINK_RE.findall(html_text):
        abs_url = urljoin(listing_url, html.unescape(raw_href))
        if urlparse(abs_url).netloc.lower() != listing_host:
            continue
        if abs_url not in seen_urls:
            seen_urls.add(abs_url)
            job_urls.append(abs_url)

    if not job_urls:
        if "<html" not in html_text.lower():
            return ReadResult(
                status="error",
                requests=total_requests,
                bytes=total_bytes,
                seconds=time.monotonic() - started,
                http_status=res.http_status,
                error="format_change: unreadable listing HTML in schema_page",
                primary_raw_body=res.body,
                primary_raw_ext="html",
            )
        return ReadResult(
            status="complete",
            postings=[],
            requests=total_requests,
            bytes=total_bytes,
            seconds=time.monotonic() - started,
            raw_count=0,
            http_status=res.http_status,
            primary_raw_body=res.body,
            primary_raw_ext="html",
        )

    postings: list[NormalizedPosting] = []
    for job_url in job_urls:
        j_res = fetcher.get(job_url)
        total_requests += 1
        total_bytes += len(j_res.body or b"")
        if j_res.status in ("blocked", "error") or j_res.body is None:
            warnings.append(f"{company.id}: job page {job_url} failed ({j_res.http_status})")
            continue
        try:
            postings.extend(parse_schema_job_page(j_res.text, page_url=job_url))
        except FormatChangeError as exc:
            warnings.append(f"{company.id}: {job_url}: {exc}")

    return ReadResult(
        status="complete",
        postings=postings,
        requests=total_requests,
        bytes=total_bytes,
        seconds=time.monotonic() - started,
        warnings=warnings,
        raw_count=len(job_urls),
        http_status=res.http_status,
        primary_raw_body=res.body,
        primary_raw_ext="html",
    )
