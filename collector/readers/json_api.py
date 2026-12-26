"""JSON API reader for Recruitee, Ashby, SmartRecruiters, and Jibe."""

from __future__ import annotations

import html
import json
import re
import time
from datetime import datetime, timezone
from typing import Any

from collector.readers.base import FormatChangeError, NormalizedPosting, ReadResult
from collector.readers.common import (
    clean_ad_text,
    extract_apply_deadline,
    extract_employment_type,
    infer_work_mode_from_text,
    is_denmark_country,
    lookup_danish_city,
    sanitize_source_extra,
)
from collector.shared.config import CompanyConfig
from collector.shared.http import PoliteFetcher
from collector.shared.title_classifier import is_it_cp_title

_SR_COMPANY_RE = re.compile(r"/v1/companies/([^/]+)/postings")
_ASHBY_DK_REGIONS = frozenset({"denmark", "danmark", "jutland", "jylland", "zealand", "sjælland", "funen", "fyn"})

VENDOR_FIELD_MAPS: dict[str, dict[str, str]] = {
    "recruitee": {
        "list_key": "offers",
        "id_key": "id",
        "title_key": "title",
        "url_key": "careers_url",
        "date_key": "published_at",
    },
    "ashby": {
        "list_key": "jobs",
        "id_key": "id",
        "title_key": "title",
        "url_key": "jobUrl",
        "date_key": "publishedAt",
    },
    "smartrecruiters": {
        "list_key": "content",
        "id_key": "id",
        "title_key": "name",
        "url_key": "ref",
        "date_key": "releasedDate",
    },
    "jibe": {
        "list_key": "jobs",
        "id_key": "req_id",
        "title_key": "title",
        "url_key": "apply_url",
        "date_key": "posted_date",
    },
    "novonordisk_aem": {
        "list_key": "data.jobs",
        "id_key": "jobId",
        "title_key": "jobTitle",
        "url_key": "jobId",
        "date_key": "",
    },
    "lever": {
        "list_key": "",
        "id_key": "id",
        "title_key": "text",
        "url_key": "hostedUrl",
        "date_key": "createdAt",
    },
}


def _load_json_dict(raw_bytes: bytes, vendor: str) -> dict[str, Any]:
    try:
        data = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise FormatChangeError(f"Unreadable JSON in {vendor}: {exc}") from exc
    if not isinstance(data, dict):
        raise FormatChangeError(f"Expected JSON object in {vendor}")
    return data


def _parse_iso_date(raw: Any) -> str | None:
    if not raw or not isinstance(raw, str):
        return None
    s = raw.strip()
    if len(s) >= 10 and re.match(r"^\d{4}-\d{2}-\d{2}", s):
        return s[:10]
    for fmt in ("%B %d, %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _require_keys(obj: dict[str, Any], keys: tuple[str, ...], vendor: str) -> None:
    for key in keys:
        if key not in obj or obj[key] is None or (isinstance(obj[key], str) and not obj[key].strip()):
            raise FormatChangeError(f"Missing required field '{key}' in {vendor}")


def _parse_recruitee(data: dict[str, Any]) -> tuple[int, list[NormalizedPosting]]:
    offers = data.get("offers")
    if not isinstance(offers, list):
        raise FormatChangeError("Missing 'offers' list in recruitee")

    postings: list[NormalizedPosting] = []
    for offer in offers:
        if not isinstance(offer, dict):
            raise FormatChangeError("Non-object item in recruitee 'offers'")
        _require_keys(offer, ("id", "title", "careers_url"), "recruitee")
        if "description" not in offer:
            raise FormatChangeError("Missing required field 'description' in recruitee")

        if not (
            is_denmark_country(offer.get("country_code"))
            or is_denmark_country(offer.get("country"))
        ):
            continue

        text = clean_ad_text(
            "\n".join(filter(None, [offer.get("description"), offer.get("requirements")]))
        )

        if offer.get("hybrid") is True:
            work_mode, work_mode_source = "hybrid", "feed"
        elif offer.get("remote") is True:
            work_mode, work_mode_source = "remote", "feed"
        elif offer.get("on_site") is True:
            work_mode, work_mode_source = "on-site", "feed"
        else:
            work_mode, work_mode_source = infer_work_mode_from_text(text)

        exp_hint = str(offer.get("experience_code") or "").strip() or None
        title_s = html.unescape(str(offer["title"]).strip())
        extra = sanitize_source_extra(
            {
                "department": offer.get("department"),
                "category": offer.get("category"),
                "employment_type_code": offer.get("employment_type_code"),
                "experience_code": offer.get("experience_code"),
                "tags": offer.get("tags"),
                "close_at": offer.get("close_at"),
                "location": offer.get("location"),
            }
        )
        postings.append(
            NormalizedPosting(
                source_job_id=str(offer["id"]),
                title=title_s,
                url=str(offer["careers_url"]).strip(),
                city=str(offer.get("city") or "").strip(),
                country="Denmark",
                published_date=_parse_iso_date(offer.get("published_at")),
                work_mode=work_mode,
                work_mode_source=work_mode_source,
                text=text,
                seniority_hint=exp_hint,
                source_extra=extra,
                apply_deadline=extract_apply_deadline(text, str(offer.get("close_at") or "") or None),
                employment_type=extract_employment_type(
                    title_s, text, feed_value=str(offer.get("employment_type_code") or "") or None
                ),
            )
        )
    return len(offers), postings


def _ashby_is_denmark(job: dict[str, Any]) -> tuple[bool, str]:
    postal = ((job.get("address") or {}).get("postalAddress") or {})
    country = str(postal.get("addressCountry") or "").strip()
    locality = str(postal.get("addressLocality") or "").strip()
    loc_str = str(job.get("location") or "").strip()

    if is_denmark_country(country):
        city = locality or ("" if is_denmark_country(loc_str) else loc_str)
        return True, city

    loc_lower = loc_str.lower()
    if loc_lower in _ASHBY_DK_REGIONS or lookup_danish_city(loc_lower):
        city = "" if loc_lower in _ASHBY_DK_REGIONS else (lookup_danish_city(loc_lower) or loc_str)
        return True, city

    for sec in job.get("secondaryLocations") or []:
        if not isinstance(sec, dict):
            continue
        sec_postal = ((sec.get("address") or {}).get("postalAddress") or {})
        sec_loc = str(sec.get("location") or "").strip()
        if is_denmark_country(sec_postal.get("addressCountry")) or is_denmark_country(sec_loc):
            city = str(sec_postal.get("addressLocality") or "") or (
                "" if loc_lower in _ASHBY_DK_REGIONS else loc_str
            )
            return True, city

    return False, ""


def _parse_ashby(data: dict[str, Any]) -> tuple[int, list[NormalizedPosting]]:
    jobs = data.get("jobs")
    if not isinstance(jobs, list):
        raise FormatChangeError("Missing 'jobs' list in ashby")

    postings: list[NormalizedPosting] = []
    for job in jobs:
        if not isinstance(job, dict):
            raise FormatChangeError("Non-object item in ashby 'jobs'")
        _require_keys(job, ("id", "title", "jobUrl"), "ashby")
        if "descriptionPlain" not in job and "descriptionHtml" not in job:
            raise FormatChangeError("Missing 'descriptionPlain'/'descriptionHtml' in ashby")

        is_dk, city = _ashby_is_denmark(job)
        if not is_dk:
            continue

        text = clean_ad_text(job.get("descriptionPlain") or job.get("descriptionHtml"))
        wp = str(job.get("workplaceType") or "").strip()
        if wp == "Remote":
            work_mode, work_mode_source = "remote", "feed"
        elif wp == "Hybrid":
            work_mode, work_mode_source = "hybrid", "feed"
        elif wp == "OnSite":
            work_mode, work_mode_source = "on-site", "feed"
        else:
            work_mode, work_mode_source = infer_work_mode_from_text(text)

        title_s = html.unescape(str(job["title"]).strip())
        extra = sanitize_source_extra(
            {
                "department": job.get("department"),
                "team": job.get("team"),
                "employmentType": job.get("employmentType"),
                "workplaceType": job.get("workplaceType"),
                "location": job.get("location"),
                "secondaryLocations": job.get("secondaryLocations"),
            }
        )
        postings.append(
            NormalizedPosting(
                source_job_id=str(job["id"]),
                title=title_s,
                url=str(job["jobUrl"]).strip(),
                city=city,
                country="Denmark",
                published_date=_parse_iso_date(job.get("publishedAt")),
                work_mode=work_mode,
                work_mode_source=work_mode_source,
                text=text,
                source_extra=extra,
                apply_deadline=extract_apply_deadline(text),
                employment_type=extract_employment_type(
                    title_s, text, feed_value=str(job.get("employmentType") or "") or None
                ),
            )
        )
    return len(jobs), postings


def _extract_sr_text(detail_bytes: bytes) -> tuple[str | None, str | None]:
    data = _load_json_dict(detail_bytes, "smartrecruiters_detail")
    posting_url = str(data.get("postingUrl") or "").strip() or None
    sections = ((data.get("jobAd") or {}).get("sections") or {})
    if not isinstance(sections, dict):
        return None, posting_url
    parts: list[str] = []
    for key in ("companyDescription", "jobDescription", "qualifications", "additionalInformation"):
        sec = sections.get(key)
        if isinstance(sec, dict) and sec.get("text"):
            parts.append(str(sec["text"]))
    return clean_ad_text("\n".join(parts)), posting_url


def _parse_smartrecruiters_list(
    data: dict[str, Any], source_url: str
) -> tuple[int, list[dict[str, Any]]]:
    content = data.get("content")
    if not isinstance(content, list):
        raise FormatChangeError("Missing 'content' list in smartrecruiters")

    total_found = int(data.get("totalFound") or len(content))
    comp_match = _SR_COMPANY_RE.search(source_url)
    default_comp = comp_match.group(1) if comp_match else ""

    items: list[dict[str, Any]] = []
    for item in content:
        if not isinstance(item, dict):
            raise FormatChangeError("Non-object item in smartrecruiters 'content'")
        _require_keys(item, ("id", "name"), "smartrecruiters")
        loc = item.get("location")
        if not isinstance(loc, dict):
            raise FormatChangeError("Missing 'location' object in smartrecruiters")

        if not is_denmark_country(loc.get("country")):
            continue

        job_id = str(item["id"])
        ref = str(item.get("ref") or "").strip()
        if not ref and default_comp:
            ref = f"https://api.smartrecruiters.com/v1/companies/{default_comp}/postings/{job_id}"
        comp_slug = default_comp
        if ref:
            m = _SR_COMPANY_RE.search(ref)
            if m:
                comp_slug = m.group(1)

        exp_obj = item.get("experienceLevel")
        exp_hint = None
        if isinstance(exp_obj, dict):
            exp_hint = str(exp_obj.get("label") or exp_obj.get("id") or "").strip() or None
        items.append(
            {
                "source_job_id": job_id,
                "title": html.unescape(str(item["name"]).strip()),
                "url": (
                    f"https://jobs.smartrecruiters.com/{comp_slug}/{job_id}"
                    if comp_slug
                    else ref
                ),
                "ref": ref,
                "city": str(loc.get("city") or "").strip(),
                "published_date": _parse_iso_date(item.get("releasedDate")),
                "remote": loc.get("remote") is True,
                "hybrid": loc.get("hybrid") is True,
                "seniority_hint": exp_hint,
            }
        )

    return total_found, items


def _parse_jibe(data: dict[str, Any]) -> tuple[int, list[NormalizedPosting]]:
    jobs = data.get("jobs")
    if not isinstance(jobs, list):
        raise FormatChangeError("Missing 'jobs' list in jibe")

    postings: list[NormalizedPosting] = []
    for item in jobs:
        if not isinstance(item, dict) or not isinstance(item.get("data"), dict):
            raise FormatChangeError("Missing 'data' object in jibe job entry")
        payload = item["data"]
        _require_keys(payload, ("req_id", "title"), "jibe")
        if "description" not in payload:
            raise FormatChangeError("Missing required field 'description' in jibe")

        if not (
            is_denmark_country(payload.get("country"))
            or is_denmark_country(payload.get("country_code"))
        ):
            continue

        req_id = str(payload["req_id"]).strip()
        text = clean_ad_text(
            "\n".join(
                filter(
                    None,
                    [
                        payload.get("description"),
                        payload.get("responsibilities"),
                        payload.get("qualifications"),
                    ],
                )
            )
        )
        work_mode, work_mode_source = infer_work_mode_from_text(text)

        title_s = html.unescape(str(payload["title"]).strip())
        extra = sanitize_source_extra(
            {
                "categories": payload.get("categories"),
                "department": payload.get("department"),
                "employment_type": payload.get("employment_type"),
                "location_name": payload.get("location_name"),
                "tags": payload.get("tags"),
            }
        )
        postings.append(
            NormalizedPosting(
                source_job_id=req_id,
                title=title_s,
                url=f"https://careers.se.com/jobs/{req_id}",
                city=str(payload.get("city") or "").strip(),
                country="Denmark",
                published_date=_parse_iso_date(payload.get("posted_date")),
                work_mode=work_mode,
                work_mode_source=work_mode_source,
                text=text,
                external_path=str(payload.get("apply_url") or "") or None,
                source_extra=extra,
                apply_deadline=extract_apply_deadline(text),
                employment_type=extract_employment_type(
                    title_s, text, feed_value=str(payload.get("employment_type") or "") or None
                ),
            )
        )
    return len(jobs), postings


def _parse_novonordisk_aem(data: dict[str, Any]) -> tuple[int, list[NormalizedPosting]]:
    inner = data.get("data")
    if not isinstance(inner, dict) or not isinstance(inner.get("jobs"), list):
        raise FormatChangeError("Missing 'data.jobs' list in novonordisk_aem")
    jobs = inner["jobs"]
    total = int(inner.get("totalMatches") or len(jobs))
    postings: list[NormalizedPosting] = []
    for job in jobs:
        if not isinstance(job, dict):
            raise FormatChangeError("Non-object item in novonordisk_aem 'data.jobs'")
        _require_keys(job, ("jobId", "jobTitle"), "novonordisk_aem")
        country_obj = job.get("jobCountry") or {}
        country_val = (
            country_obj.get("value") or country_obj.get("label")
            if isinstance(country_obj, dict)
            else str(country_obj)
        )
        if not is_denmark_country(country_val):
            continue
        job_id = str(job["jobId"]).strip()
        city_obj = job.get("jobCity") or {}
        city = (
            str(city_obj.get("value") or city_obj.get("label") or "").strip()
            if isinstance(city_obj, dict)
            else ""
        )
        title_s = html.unescape(str(job["jobTitle"]).strip())
        extra = sanitize_source_extra(
            {
                "jobLocationLabel": job.get("jobLocationLabel"),
                "jobCategory": job.get("jobCategory"),
                "jobSubCategory": job.get("jobSubCategory"),
                "jobState": job.get("jobState"),
                "jobCity": job.get("jobCity"),
            }
        )
        postings.append(
            NormalizedPosting(
                source_job_id=job_id,
                title=title_s,
                url=f"https://www.novonordisk.com/careers/find-a-job/job-ad.{job_id}.html",
                city=city,
                country="Denmark",
                published_date=None,
                work_mode="no text",
                work_mode_source=None,
                text=None,
                source_extra=extra,
                employment_type=extract_employment_type(title_s, None),
            )
        )
    return total, postings


def _parse_lever(items: list[Any]) -> tuple[int, list[NormalizedPosting]]:
    postings: list[NormalizedPosting] = []
    for item in items:
        if not isinstance(item, dict):
            raise FormatChangeError("Non-object item in lever list")
        _require_keys(item, ("id", "text", "hostedUrl"), "lever")

        cats = item.get("categories") if isinstance(item.get("categories"), dict) else {}
        country_val = str(item.get("country") or "").strip()
        all_locs = cats.get("allLocations") if isinstance(cats.get("allLocations"), list) else []
        primary_loc = str(cats.get("location") or "").strip()

        is_dk = is_denmark_country(country_val)
        if not is_dk:
            for loc_str in [primary_loc, *[str(x) for x in all_locs]]:
                if "denmark" in loc_str.lower() or "copenhagen" in loc_str.lower() or lookup_danish_city(loc_str):
                    is_dk = True
                    break
        if not is_dk:
            continue

        text_parts: list[str] = []
        if item.get("descriptionPlain"):
            text_parts.append(str(item["descriptionPlain"]))
        for lst in item.get("lists") or []:
            if isinstance(lst, dict):
                if lst.get("text"):
                    text_parts.append(str(lst["text"]))
                if lst.get("content"):
                    text_parts.append(str(lst["content"]))
        if item.get("additionalPlain"):
            text_parts.append(str(item["additionalPlain"]))
        text = clean_ad_text("\n\n".join(text_parts))

        wm_raw = str(item.get("workplaceType") or "").strip().lower()
        if wm_raw == "remote":
            work_mode, work_mode_source = "remote", "feed"
        elif wm_raw == "hybrid":
            work_mode, work_mode_source = "hybrid", "feed"
        elif wm_raw in {"onsite", "on-site", "on_site"}:
            work_mode, work_mode_source = "on-site", "feed"
        else:
            work_mode, work_mode_source = infer_work_mode_from_text(text)

        pub_date: str | None = None
        created_at = item.get("createdAt")
        if isinstance(created_at, (int, float)) and created_at > 0:
            pub_date = datetime.fromtimestamp(created_at / 1000.0, timezone.utc).date().isoformat()

        city = ""
        for cand in [primary_loc, *[str(x) for x in all_locs]]:
            if not cand:
                continue
            cleaned_cand = re.sub(r"\s+office$", "", cand.strip(), flags=re.IGNORECASE)
            dk_city = lookup_danish_city(cleaned_cand)
            if dk_city:
                city = dk_city
                break
        if not city and primary_loc:
            city = re.sub(r"\s+office$", "", primary_loc, flags=re.IGNORECASE).strip()

        title_s = html.unescape(str(item["text"]).strip())
        extra = sanitize_source_extra(
            {
                "team": cats.get("team"),
                "department": cats.get("department"),
                "commitment": cats.get("commitment"),
                "allLocations": all_locs,
                "workplaceType": item.get("workplaceType"),
            }
        )
        postings.append(
            NormalizedPosting(
                source_job_id=str(item["id"]).strip(),
                title=title_s,
                url=str(item["hostedUrl"]).strip(),
                city=city,
                country="Denmark",
                published_date=pub_date,
                work_mode=work_mode,
                work_mode_source=work_mode_source,
                text=text,
                source_extra=extra,
                apply_deadline=extract_apply_deadline(text),
                employment_type=extract_employment_type(
                    title_s, text, feed_value=str(cats.get("commitment") or "") or None
                ),
            )
        )
    return len(items), postings


def parse_json_api(
    json_bytes: bytes, company: CompanyConfig
) -> tuple[int, list[NormalizedPosting]]:
    """Parse a single JSON API fixture/response for non-detail-fetching vendors."""
    if company.vendor == "lever":
        try:
            raw_list = json.loads(json_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise FormatChangeError(f"Unreadable JSON in lever: {exc}") from exc
        if not isinstance(raw_list, list):
            raise FormatChangeError("Expected JSON list in lever")
        return _parse_lever(raw_list)
    data = _load_json_dict(json_bytes, company.vendor)
    if company.vendor == "recruitee":
        return _parse_recruitee(data)
    if company.vendor == "ashby":
        return _parse_ashby(data)
    if company.vendor == "jibe":
        return _parse_jibe(data)
    if company.vendor == "novonordisk_aem":
        return _parse_novonordisk_aem(data)
    if company.vendor == "smartrecruiters":
        total, items = _parse_smartrecruiters_list(data, company.source["url"])
        postings = [
            NormalizedPosting(
                source_job_id=it["source_job_id"],
                title=it["title"],
                url=it["url"],
                city=it["city"],
                country="Denmark",
                published_date=it["published_date"],
                work_mode="remote" if it["remote"] else ("hybrid" if it["hybrid"] else "no text"),
                work_mode_source="feed" if (it["remote"] or it["hybrid"]) else None,
                text=None,
                seniority_hint=it.get("seniority_hint"),
            )
            for it in items
        ]
        return total, postings
    raise FormatChangeError(f"Unsupported json_api vendor: {company.vendor}")


def _extract_novonordisk_html_text(html_bytes: bytes) -> str | None:
    """Extract clean ad text from a Novo Nordisk job-ad.<id>.html page."""
    raw_html = html_bytes.decode("utf-8", errors="replace")
    # Narrow to main job-ad container if present, otherwise full body
    m = re.search(
        r"<main\b[^>]*>(.*?)</main>",
        raw_html,
        re.IGNORECASE | re.DOTALL,
    )
    chunk = m.group(1) if m else raw_html
    return clean_ad_text(chunk)


def read(
    company: CompanyConfig,
    fetcher: PoliteFetcher,
    *,
    max_detail_fetches: int | None = None,
    known_text_ids: set[str] | None = None,
    priority_detail_ids: set[str] | None = None,
) -> ReadResult:
    """Fetch and parse a JSON API source (plus C3 detail calls for SmartRecruiters & Novo Nordisk)."""
    started = time.monotonic()
    url = company.source["url"]
    res = fetcher.get(url, headers={"Accept": "application/json"})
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

    if company.vendor not in {"smartrecruiters", "novonordisk_aem"}:
        try:
            raw_count, postings = parse_json_api(res.body, company)
        except FormatChangeError as exc:
            return ReadResult(
                status="error",
                requests=total_requests,
                bytes=total_bytes,
                seconds=time.monotonic() - started,
                http_status=res.http_status,
                error=f"format_change: {exc}",
                primary_raw_body=res.body,
                primary_raw_ext="json",
            )
        return ReadResult(
            status="complete",
            postings=postings,
            requests=total_requests,
            bytes=total_bytes,
            seconds=time.monotonic() - started,
            warnings=warnings,
            raw_count=raw_count,
            http_status=res.http_status,
            primary_raw_body=res.body,
            primary_raw_ext="json",
        )

    if company.vendor == "novonordisk_aem":
        try:
            raw_count, list_postings = parse_json_api(res.body, company)
        except FormatChangeError as exc:
            return ReadResult(
                status="error",
                requests=total_requests,
                bytes=total_bytes,
                seconds=time.monotonic() - started,
                http_status=res.http_status,
                error=f"format_change: {exc}",
                primary_raw_body=res.body,
                primary_raw_ext="json",
            )

        known_ids = known_text_ids or set()
        priority_ids = priority_detail_ids or set()
        it_items = [
            p
            for p in list_postings
            if is_it_cp_title(p.title) and p.source_job_id not in known_ids
        ]
        detail_eligible = len(it_items)
        ordered_it = sorted(
            it_items,
            key=lambda p: (0 if p.source_job_id in priority_ids else 1),
        )
        fetch_ids: set[str] = set()
        for p in ordered_it:
            if max_detail_fetches is None or len(fetch_ids) < max_detail_fetches:
                fetch_ids.add(p.source_job_id)

        detail_performed = 0
        out_postings: list[NormalizedPosting] = []
        for p in list_postings:
            text = p.text
            work_mode = p.work_mode
            work_mode_source = p.work_mode_source
            text_pending = False
            deadline = p.apply_deadline
            emp_type = p.employment_type

            if is_it_cp_title(p.title) and p.source_job_id not in known_ids:
                if p.source_job_id in fetch_ids:
                    d_res = fetcher.get(p.url)
                    total_requests += 1
                    total_bytes += len(d_res.body or b"")
                    detail_performed += 1
                    if d_res.status == "ok" and d_res.body is not None:
                        parsed_text = _extract_novonordisk_html_text(d_res.body)
                        if parsed_text:
                            text = parsed_text
                            work_mode, work_mode_source = infer_work_mode_from_text(text)
                            deadline = extract_apply_deadline(text)
                            emp_type = extract_employment_type(p.title, text)
                        else:
                            warnings.append(f"{company.id}: empty text on {p.source_job_id}")
                            text_pending = True
                    else:
                        warnings.append(
                            f"{company.id}: detail fetch failed ({d_res.http_status}) for {p.source_job_id}"
                        )
                        text_pending = True
                else:
                    text_pending = True

            out_postings.append(
                NormalizedPosting(
                    source_job_id=p.source_job_id,
                    title=p.title,
                    url=p.url,
                    city=p.city,
                    country=p.country,
                    published_date=p.published_date,
                    work_mode=work_mode,
                    work_mode_source=work_mode_source,
                    text=text,
                    text_pending=text_pending,
                    source_extra=p.source_extra,
                    apply_deadline=deadline,
                    employment_type=emp_type,
                )
            )

        return ReadResult(
            status="complete",
            postings=out_postings,
            requests=total_requests,
            bytes=total_bytes,
            seconds=time.monotonic() - started,
            warnings=warnings,
            raw_count=raw_count,
            http_status=res.http_status,
            detail_fetches_eligible=detail_eligible,
            detail_fetches_performed=detail_performed,
            primary_raw_body=res.body,
            primary_raw_ext="json",
        )

    # SmartRecruiters: optional detail fetch for IT/CP titles (C3)
    try:
        data = _load_json_dict(res.body, "smartrecruiters")
        raw_count, items = _parse_smartrecruiters_list(data, url)
    except FormatChangeError as exc:
        return ReadResult(
            status="error",
            requests=total_requests,
            bytes=total_bytes,
            seconds=time.monotonic() - started,
            http_status=res.http_status,
            error=f"format_change: {exc}",
            primary_raw_body=res.body,
            primary_raw_ext="json",
        )

    known_ids = known_text_ids or set()
    priority_ids = priority_detail_ids or set()
    it_items = [
        it
        for it in items
        if is_it_cp_title(it["title"]) and it["ref"] and it["source_job_id"] not in known_ids
    ]
    detail_eligible = len(it_items)
    ordered_it = sorted(
        it_items,
        key=lambda it: (0 if it["source_job_id"] in priority_ids else 1),
    )
    fetch_ids: set[str] = set()
    for it in ordered_it:
        if max_detail_fetches is None or len(fetch_ids) < max_detail_fetches:
            fetch_ids.add(it["source_job_id"])

    detail_performed = 0
    postings: list[NormalizedPosting] = []

    for it in items:
        job_id = it["source_job_id"]
        text: str | None = None
        posting_url = it["url"]
        text_pending = False
        if it["remote"]:
            work_mode, work_mode_source = "remote", "feed"
        elif it["hybrid"]:
            work_mode, work_mode_source = "hybrid", "feed"
        else:
            work_mode, work_mode_source = "no text", None

        if is_it_cp_title(it["title"]) and it["ref"] and job_id not in known_ids:
            if job_id in fetch_ids:
                d_res = fetcher.get(it["ref"], headers={"Accept": "application/json"})
                total_requests += 1
                total_bytes += len(d_res.body or b"")
                detail_performed += 1
                if d_res.status == "ok" and d_res.body is not None:
                    try:
                        parsed_text, canonical_url = _extract_sr_text(d_res.body)
                        text = parsed_text
                        if canonical_url:
                            posting_url = canonical_url
                        if work_mode_source is None:
                            work_mode, work_mode_source = infer_work_mode_from_text(text)
                    except FormatChangeError as exc:
                        warnings.append(f"{company.id}: detail {job_id}: {exc}")
                        text_pending = True
                else:
                    warnings.append(
                        f"{company.id}: detail fetch failed ({d_res.http_status}) for {job_id}"
                    )
                    text_pending = True
            else:
                text_pending = True

        postings.append(
            NormalizedPosting(
                source_job_id=job_id,
                title=it["title"],
                url=posting_url,
                city=it["city"],
                country="Denmark",
                published_date=it["published_date"],
                work_mode=work_mode,
                work_mode_source=work_mode_source,
                text=text,
                text_pending=text_pending,
                seniority_hint=it.get("seniority_hint"),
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
        http_status=res.http_status,
        detail_fetches_eligible=detail_eligible,
        detail_fetches_performed=detail_performed,
        primary_raw_body=res.body,
        primary_raw_ext="json",
    )
