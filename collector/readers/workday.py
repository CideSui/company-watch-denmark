"""Workday JSON API reader (POST /wday/cxs/<tenant>/<site>/jobs + detail GET)."""

from __future__ import annotations

import html
import json
import re
import time
from typing import Any

from collector.readers.base import FormatChangeError, NormalizedPosting, ReadResult
from collector.readers.common import (
    clean_ad_text,
    extract_apply_deadline,
    extract_employment_type,
    infer_work_mode_from_text,
    is_denmark_country,
    is_foreign_based_in_title,
    lookup_danish_city,
    sanitize_source_extra,
)
from collector.shared.config import CompanyConfig
from collector.shared.http import PoliteFetcher
from collector.shared.title_classifier import is_it_cp_title

_R_NUMBER_RE = re.compile(r"^R-?\d[\w-]*$", re.IGNORECASE)
_REQ_ID_RE = re.compile(r"^(?:\d{5,}|[A-Z]{1,5}-?\d{4,})$")
_MULTI_LOC_RE = re.compile(r"^\d+\s+locations?$", re.IGNORECASE)
_PAGE_LIMIT = 20
_MAX_PAGES_PER_SITE = 15


def _extract_source_job_id(bullet_fields: Any, external_path: str) -> str:
    if isinstance(bullet_fields, list):
        for field in bullet_fields:
            if isinstance(field, str) and _R_NUMBER_RE.match(field.strip()):
                return field.strip()
        for field in bullet_fields:
            if isinstance(field, str) and _REQ_ID_RE.match(field.strip()):
                return field.strip()
    return external_path


def _extract_city_from_bullets_or_path(
    bullet_fields: Any, external_path: str, locations_text: str | None
) -> tuple[str, bool]:
    """Return (city_display, is_denmark_by_city_or_text)."""
    loc_text_clean = (locations_text or "").strip()
    loc_lower = loc_text_clean.lower()
    if is_denmark_country(loc_text_clean) or re.match(r"^(?:denmark|danmark)\b", loc_lower):
        is_dk = True
    elif loc_text_clean and lookup_danish_city(loc_text_clean):
        is_dk = True
    else:
        is_dk = False

    candidates: list[str] = []
    if loc_text_clean:
        # Handle "Denmark - Herlev" or "Denmark, Tinglev, 6360"
        for part in re.split(r"[,/|-]", loc_text_clean):
            p = part.strip()
            if p and not is_denmark_country(p) and not p.isdigit():
                candidates.append(p)
    if isinstance(bullet_fields, list):
        for field in bullet_fields:
            if not isinstance(field, str):
                continue
            s = field.strip()
            if _R_NUMBER_RE.match(s) or _REQ_ID_RE.match(s):
                continue
            candidates.append(s)

    path_parts = [p for p in external_path.split("/") if p]
    if len(path_parts) >= 2 and path_parts[0].lower() == "job":
        candidates.append(path_parts[1].replace("-", " "))

    for cand in candidates:
        tokens = cand.split()
        for n in (2, 1):
            if len(tokens) >= n:
                matched = lookup_danish_city(" ".join(tokens[:n]))
                if matched:
                    # Prefer explicit city/building label like "Billund Project House"
                    city_label = cand if len(cand) <= 40 and not cand.isdigit() else matched
                    return city_label, True

    if is_dk:
        for cand in candidates:
            if cand and not cand.isdigit():
                return cand, True
        return "", True

    return "", False


def parse_workday_list(
    json_bytes: bytes,
    *,
    host: str,
    site: str,
    require_total: bool = True,
) -> tuple[int, list[dict[str, Any]], list[dict[str, Any]]]:
    """Parse one Workday jobs list JSON response."""
    try:
        data = json.loads(json_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise FormatChangeError(f"Unreadable JSON in workday list: {exc}") from exc

    if not isinstance(data, dict) or "jobPostings" not in data or not isinstance(
        data["jobPostings"], list
    ):
        raise FormatChangeError("Missing 'jobPostings' list in workday response")

    if require_total and "total" not in data:
        raise FormatChangeError("Missing 'total' field in workday response")

    total = int(data.get("total") or 0)
    facets = data.get("facets") if isinstance(data.get("facets"), list) else []

    items: list[dict[str, Any]] = []
    for raw in data["jobPostings"]:
        if not isinstance(raw, dict):
            raise FormatChangeError("Non-object entry in workday 'jobPostings'")
        if "title" not in raw or not str(raw["title"]).strip():
            raise FormatChangeError("Missing 'title' in workday jobPosting")
        if "externalPath" not in raw or not str(raw["externalPath"]).strip():
            raise FormatChangeError("Missing 'externalPath' in workday jobPosting")

        ext_path = str(raw["externalPath"]).strip()
        bullets = raw.get("bulletFields")
        loc_text = raw.get("locationsText")
        source_job_id = _extract_source_job_id(bullets, ext_path)
        city, is_dk = _extract_city_from_bullets_or_path(bullets, ext_path, loc_text)
        needs_loc_detail = bool(loc_text and _MULTI_LOC_RE.match(str(loc_text).strip()))

        items.append(
            {
                "source_job_id": source_job_id,
                "title": html.unescape(str(raw["title"]).strip()),
                "external_path": ext_path,
                "url": f"https://{host}/{site}{ext_path}",
                "city": city,
                "locations_text": str(loc_text).strip() if loc_text else "",
                "is_denmark": is_dk,
                "needs_location_detail": needs_loc_detail,
                "source_extra": sanitize_source_extra(
                    {
                        "bulletFields": bullets,
                        "locationsText": loc_text,
                        "postedOn": raw.get("postedOn"),
                    }
                ),
            }
        )

    return total, facets, items


def parse_workday_detail(json_bytes: bytes) -> dict[str, Any]:
    """Parse a Workday job detail JSON response."""
    try:
        data = json.loads(json_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise FormatChangeError(f"Unreadable JSON in workday detail: {exc}") from exc

    info = data.get("jobPostingInfo") if isinstance(data, dict) else None
    if not isinstance(info, dict):
        raise FormatChangeError("Missing 'jobPostingInfo' in workday detail")

    if "title" not in info or not str(info["title"]).strip():
        raise FormatChangeError("Missing 'title' in workday jobPostingInfo")
    if "jobDescription" not in info:
        raise FormatChangeError("Missing 'jobDescription' in workday jobPostingInfo")

    country = ""
    if isinstance(info.get("country"), dict):
        country = str(info["country"].get("descriptor") or "")
    if not country and isinstance(info.get("jobRequisitionLocation"), dict):
        req_country = info["jobRequisitionLocation"].get("country")
        if isinstance(req_country, dict):
            country = str(req_country.get("descriptor") or "")

    additional_countries: list[str] = []
    additional_cities: list[str] = []
    for loc in info.get("additionalLocations") or []:
        if isinstance(loc, str):
            additional_cities.append(loc)
        elif isinstance(loc, dict):
            if loc.get("descriptor"):
                additional_cities.append(str(loc["descriptor"]))
            c_obj = loc.get("country")
            if isinstance(c_obj, dict) and c_obj.get("descriptor"):
                additional_countries.append(str(c_obj["descriptor"]))

    text = clean_ad_text(str(info.get("jobDescription") or ""))
    work_mode, work_mode_source = infer_work_mode_from_text(text)

    source_job_id = str(
        info.get("jobReqId") or info.get("externalPath") or info.get("jobPostingId") or ""
    ).strip()

    return {
        "source_job_id": source_job_id,
        "title": html.unescape(str(info["title"]).strip()),
        "city": str(info.get("location") or "").strip(),
        "country": country.strip(),
        "additional_cities": additional_cities,
        "additional_countries": additional_countries,
        "text": text,
        "work_mode": work_mode,
        "work_mode_source": work_mode_source,
        "source_extra": sanitize_source_extra(
            {
                "timeType": info.get("timeType"),
                "jobReqId": info.get("jobReqId"),
                "location": info.get("location"),
                "additionalLocations": info.get("additionalLocations"),
                "startDate": info.get("startDate"),
            }
        ),
        "time_type": str(info.get("timeType") or "").strip() or None,
    }


def _find_facet_count_by_id(facets: list[dict[str, Any]], target_id: str) -> int | None:
    """Return the facet's reported count for target_id if present in facets."""
    for facet in facets:
        if not isinstance(facet, dict):
            continue
        for val in facet.get("values") or []:
            if not isinstance(val, dict):
                continue
            if str(val.get("id") or "") == target_id and val.get("count") is not None:
                return int(val["count"])
            nested = val.get("values") or []
            if nested:
                found = _find_facet_count_by_id([{"values": nested}], target_id)
                if found is not None:
                    return found
    return None


def _find_facet_ids(
    facets: list[dict[str, Any]],
    *,
    descriptor_targets: set[str],
    param_hints: set[str] | None = None,
) -> tuple[str, list[str], int] | None:
    """Search Workday facet tree (including nested values) for matching descriptors."""
    for facet in facets:
        if not isinstance(facet, dict):
            continue
        param = str(facet.get("facetParameter") or "")
        if param_hints and param.lower() not in param_hints:
            # Also recurse into nested facet lists if present
            pass
        values = facet.get("values") or []
        for val in values:
            if not isinstance(val, dict):
                continue
            desc = str(val.get("descriptor") or "").strip().lower()
            if desc in descriptor_targets and val.get("id"):
                return param, [str(val["id"])], int(val.get("count") or 0)
            nested = val.get("values") or []
            if nested:
                nested_param = str(val.get("facetParameter") or param)
                hit = _find_facet_ids(
                    [{"facetParameter": nested_param, "values": nested}],
                    descriptor_targets=descriptor_targets,
                    param_hints=param_hints,
                )
                if hit:
                    return hit
    return None


def _resolve_configured_filter(
    raw_filter: Any, facets: list[dict[str, Any]]
) -> tuple[dict[str, list[str]], str]:
    """Turn source.filter (dict or str) into (appliedFacets, searchText)."""
    if not raw_filter:
        return {}, ""
    if isinstance(raw_filter, dict):
        applied = {
            str(k): [str(v)] if not isinstance(v, list) else [str(x) for x in v]
            for k, v in raw_filter.items()
            if k != "searchText"
        }
        return applied, str(raw_filter.get("searchText") or "")

    text = str(raw_filter).strip()
    if "=" in text:
        applied: dict[str, list[str]] = {}
        for part in re.split(r"[;&]", text):
            if "=" not in part:
                continue
            k, v = part.split("=", 1)
            applied.setdefault(k.strip(), []).extend(
                [x.strip() for x in v.split(",") if x.strip()]
            )
        if applied:
            return applied, ""

    # Try matching descriptor directly against facets
    hit = _find_facet_ids(facets, descriptor_targets={text.lower()})
    if hit:
        return {hit[0]: hit[1]}, ""

    return {}, text


def read(
    company: CompanyConfig,
    fetcher: PoliteFetcher,
    *,
    max_detail_fetches: int | None = None,
    known_text_ids: set[str] | None = None,
    priority_detail_ids: set[str] | None = None,
) -> ReadResult:
    """Read all Workday sites for a company, stopping at total and deduplicating by externalPath."""
    started = time.monotonic()
    host = company.source["host"]
    tenant = company.source["tenant"]
    sites: list[str] = list(company.source["sites"])
    configured_filter = company.source.get("filter")

    total_requests = 0
    total_bytes = 0
    warnings: list[str] = []
    raw_total = 0
    first_status: int | None = None
    first_raw_body: bytes | None = None

    seen_paths: set[str] = set()
    danish_items: list[dict[str, Any]] = []

    for site in sites:
        site_used_dk_facet = False
        list_url = f"https://{host}/wday/cxs/{tenant}/{site}/jobs"
        applied_facets: dict[str, list[str]] = {}
        search_text = ""

        expected_dk_facet_id: str | None = None
        if isinstance(configured_filter, dict):
            applied_facets, search_text = _resolve_configured_filter(configured_filter, [])
            for vals in applied_facets.values():
                if "49ab063f422741e2aef271de00efeac8" in vals:
                    site_used_dk_facet = True
                    expected_dk_facet_id = "49ab063f422741e2aef271de00efeac8"

        res0 = fetcher.post(
            list_url,
            headers={"Accept": "application/json", "Content-Type": "application/json"},
            json_body={
                "appliedFacets": applied_facets,
                "limit": _PAGE_LIMIT,
                "offset": 0,
                "searchText": search_text,
            },
        )
        total_requests += 1
        total_bytes += len(res0.body or b"")
        if first_status is None:
            first_status = res0.http_status
        if first_raw_body is None and res0.body is not None:
            first_raw_body = res0.body

        if res0.status in ("blocked", "error") or res0.body is None:
            return ReadResult(
                status="blocked" if res0.status == "blocked" else "error",
                requests=total_requests,
                bytes=total_bytes,
                seconds=time.monotonic() - started,
                http_status=res0.http_status,
                error=res0.error,
            )

        try:
            site_total, facets, page_items = parse_workday_list(
                res0.body, host=host, site=site, require_total=True
            )
        except FormatChangeError as exc:
            return ReadResult(
                status="error",
                requests=total_requests,
                bytes=total_bytes,
                seconds=time.monotonic() - started,
                http_status=res0.http_status,
                error=f"format_change: {exc}",
                primary_raw_body=first_raw_body,
                primary_raw_ext="json",
            )

        # If string filter was configured and not yet resolved, resolve via facets or searchText
        if isinstance(configured_filter, str) and not applied_facets and not search_text:
            applied_facets, search_text = _resolve_configured_filter(configured_filter, facets)
            if applied_facets or search_text:
                res0_f = fetcher.post(
                    list_url,
                    headers={"Accept": "application/json", "Content-Type": "application/json"},
                    json_body={
                        "appliedFacets": applied_facets,
                        "limit": _PAGE_LIMIT,
                        "offset": 0,
                        "searchText": search_text,
                    },
                )
                total_requests += 1
                total_bytes += len(res0_f.body or b"")
                if res0_f.status == "ok" and res0_f.body is not None:
                    site_total, facets, page_items = parse_workday_list(
                        res0_f.body, host=host, site=site, require_total=True
                    )
                    first_raw_body = res0_f.body

        # If unfiltered site has > 1 page, auto-narrow to Denmark facet when available
        elif not configured_filter and site_total > len(page_items):
            dk_hit = _find_facet_ids(
                facets,
                descriptor_targets={"denmark", "danmark"},
                param_hints={"location", "locations", "locationcountry", "countries"},
            )
            if dk_hit:
                param, ids, dk_count = dk_hit
                site_used_dk_facet = True
                if dk_count == 0:
                    page_items = []
                    site_total = 0
                else:
                    applied_facets = {param: ids}
                    res_dk = fetcher.post(
                        list_url,
                        headers={"Accept": "application/json", "Content-Type": "application/json"},
                        json_body={
                            "appliedFacets": applied_facets,
                            "limit": _PAGE_LIMIT,
                            "offset": 0,
                            "searchText": "",
                        },
                    )
                    total_requests += 1
                    total_bytes += len(res_dk.body or b"")
                    if res_dk.status == "ok" and res_dk.body is not None:
                        site_total, facets, page_items = parse_workday_list(
                            res_dk.body, host=host, site=site, require_total=True
                        )
                        expected_dk_facet_id = ids[0] if ids else None

        # A3 safety check: if a Denmark facet is active and total > facet's own count,
        # the server ignored the filter — fail loudly as error and collect nothing.
        if site_used_dk_facet and expected_dk_facet_id and not getattr(fetcher, "skip_facet_total_check", False):
            facet_dk_count = _find_facet_count_by_id(facets, expected_dk_facet_id)
            if facet_dk_count is not None and site_total > facet_dk_count:
                return ReadResult(
                    status="error",
                    requests=total_requests,
                    bytes=total_bytes,
                    seconds=time.monotonic() - started,
                    http_status=first_status,
                    error=f"format_change: Denmark facet ignored (total={site_total} > facet_count={facet_dk_count})",
                    primary_raw_body=first_raw_body,
                    primary_raw_ext="json",
                )

        raw_total += site_total
        site_items = list(page_items)
        offset = len(page_items)
        pages = 1

        while offset < site_total and page_items and pages < _MAX_PAGES_PER_SITE:
            res_p = fetcher.post(
                list_url,
                headers={"Accept": "application/json", "Content-Type": "application/json"},
                json_body={
                    "appliedFacets": applied_facets,
                    "limit": _PAGE_LIMIT,
                    "offset": offset,
                    "searchText": search_text,
                },
            )
            total_requests += 1
            total_bytes += len(res_p.body or b"")
            pages += 1
            if res_p.status in ("blocked", "error") or res_p.body is None:
                warnings.append(
                    f"{company.id}: paging offset={offset} failed ({res_p.http_status})"
                )
                break
            _, _, page_items = parse_workday_list(
                res_p.body, host=host, site=site, require_total=False
            )
            if not page_items:
                break
            site_items.extend(page_items)
            offset += len(page_items)

        if offset < site_total and pages >= _MAX_PAGES_PER_SITE:
            warnings.append(
                f"{company.id}: stopped paging {site} at {pages} pages (total={site_total})"
            )

        for item in site_items:
            ext_path = item["external_path"]
            if ext_path in seen_paths:
                continue
            seen_paths.add(ext_path)

            if is_foreign_based_in_title(item["title"]):
                warnings.append(
                    f"{company.id}: dropped foreign 'based in' title {item['title']!r}"
                )
                continue

            loc_txt = item["locations_text"]
            dk_by_filter = bool(configured_filter and "bronshoj" in str(configured_filter).lower())
            # A Denmark facet only confirms items whose locationsText is empty (e.g. LEGO list);
            # if locationsText is present, it must match Denmark or a Danish city/postcode.
            dk_by_facet = site_used_dk_facet and not loc_txt

            if item["is_denmark"] or dk_by_filter or dk_by_facet:
                item["site"] = site
                danish_items.append(item)
            elif item["needs_location_detail"]:
                item["site"] = site
                item["verify_denmark_via_detail"] = True
                danish_items.append(item)
            else:
                warnings.append(
                    f"{company.id}: dropped non-DK/unknown Workday location "
                    f"{loc_txt!r} ({item['source_job_id']})"
                )

    known_ids = known_text_ids or set()
    priority_ids = priority_detail_ids or set()
    # Both IT/CP text fetches and multi-location Denmark checks count toward max_detail_fetches.
    detail_candidates = [
        it
        for it in danish_items
        if it.get("verify_denmark_via_detail")
        or (is_it_cp_title(it["title"]) and it["source_job_id"] not in known_ids)
    ]
    detail_eligible = sum(
        1
        for it in danish_items
        if is_it_cp_title(it["title"]) and it["source_job_id"] not in known_ids
    )
    ordered_candidates = sorted(
        detail_candidates,
        key=lambda it: (
            0 if it.get("verify_denmark_via_detail") else 1,
            0 if it["source_job_id"] in priority_ids else 1,
        ),
    )
    fetch_ids: set[str] = set()
    for it in ordered_candidates:
        if max_detail_fetches is None or len(fetch_ids) < max_detail_fetches:
            fetch_ids.add(it["source_job_id"])

    detail_performed = 0
    postings: list[NormalizedPosting] = []

    for item in danish_items:
        site = item["site"]
        job_id = item["source_job_id"]
        verify_dk = bool(item.get("verify_denmark_via_detail"))
        wants_text = is_it_cp_title(item["title"]) and job_id not in known_ids

        text: str | None = None
        work_mode = "no text"
        work_mode_source: str | None = None
        city = item["city"]
        include_posting = not verify_dk
        text_pending = False

        should_fetch_detail = (wants_text or verify_dk) and (job_id in fetch_ids)

        extra_payload = dict(item.get("source_extra") or {})
        time_type: str | None = None
        if should_fetch_detail:
            detail_url = f"https://{host}/wday/cxs/{tenant}/{site}{item['external_path']}"
            d_res = fetcher.get(detail_url, headers={"Accept": "application/json"})
            total_requests += 1
            total_bytes += len(d_res.body or b"")
            detail_performed += 1
            if d_res.status == "ok" and d_res.body is not None:
                try:
                    detail = parse_workday_detail(d_res.body)
                    if verify_dk:
                        all_c = [detail["country"], *detail["additional_countries"]]
                        all_cities = [detail["city"], *detail["additional_cities"]]
                        include_posting = any(is_denmark_country(c) for c in all_c) or any(
                            lookup_danish_city(c) for c in all_cities
                        )
                        if not include_posting:
                            warnings.append(
                                f"{company.id}: detail confirmed non-DK for {job_id}"
                            )
                    if detail["city"] and not city:
                        city = detail["city"]
                    if detail.get("source_extra"):
                        extra_payload.update(detail["source_extra"])
                    time_type = detail.get("time_type")
                    if wants_text:
                        text = detail["text"]
                        work_mode = detail["work_mode"]
                        work_mode_source = detail["work_mode_source"]
                except FormatChangeError as exc:
                    warnings.append(f"{company.id}: detail {job_id}: {exc}")
                    if verify_dk:
                        include_posting = False
                    if wants_text:
                        text_pending = True
            else:
                warnings.append(
                    f"{company.id}: detail fetch failed ({d_res.http_status}) for {job_id}"
                )
                if verify_dk:
                    include_posting = False
                if wants_text:
                    text_pending = True
        elif verify_dk:
            warnings.append(
                f"{company.id}: dropped unverified multi-location {job_id} (detail cap reached)"
            )
            include_posting = False
        elif wants_text:
            text_pending = True

        if not include_posting:
            continue

        postings.append(
            NormalizedPosting(
                source_job_id=job_id,
                title=item["title"],
                url=item["url"],
                city=city,
                country="Denmark",
                published_date=None,
                work_mode=work_mode,
                work_mode_source=work_mode_source,
                text=text,
                external_path=item["external_path"],
                text_pending=text_pending,
                source_extra=sanitize_source_extra(extra_payload),
                apply_deadline=extract_apply_deadline(text),
                employment_type=extract_employment_type(item["title"], text, feed_value=time_type),
            )
        )

    return ReadResult(
        status="complete",
        postings=postings,
        requests=total_requests,
        bytes=total_bytes,
        seconds=time.monotonic() - started,
        warnings=warnings,
        raw_count=raw_total,
        http_status=first_status,
        detail_fetches_eligible=detail_eligible,
        detail_fetches_performed=detail_performed,
        primary_raw_body=first_raw_body,
        primary_raw_ext="json",
    )
