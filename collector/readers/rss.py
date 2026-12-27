"""RSS reader for Teamtailor, TalentSoft, and HR-Manager feeds."""

from __future__ import annotations

import email.utils
import html
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET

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

_TEAMTAILOR_ID_RE = re.compile(r"/jobs/(\d+)")
_FOREIGN_TITLE_RE = re.compile(
    r"\b(?:japan|usa|u\.s\.|united states|china|thailand|bangkok|vietnam|malaysia|"
    r"india|germany|poland|france|spain|brazil|mexico|canada|australia|singapore|"
    r"netherlands|norway|sweden|finland|uk|united kingdom|tokyo|beijing|shanghai)\b",
    re.IGNORECASE,
)
_FOREIGN_WORKPLACE_RE = re.compile(
    r"(?:"
    r"\b(?:based in|located in|office in|workplace in|position in|focus on (?:service in )?the)\s+"
    r"(?:japan|japanese|thailand|bangkok|china|chinese|usa|united states|germany|poland|"
    r"france|uk|united kingdom|spain|norway|sweden|india|australia|asia|southeast asia)\b"
    r"|"
    r"\b(?:japan|japanese|thailand|bangkok)\s+market\b"
    r"|"
    r"(?:^|\n)\s*location\s*:\s*[^\n]{0,80}?\b(?:japan|china|usa|united states|germany|poland|"
    r"france|uk|united kingdom|spain|norway|sweden|india|australia|canada|brazil|singapore)\b"
    r")",
    re.IGNORECASE,
)
_DANISH_WORKPLACE_RE = re.compile(
    r"\b(?:i danmark|in denmark|danish workplace|arbejdssted\s*:?\s*danmark)\b",
    re.IGNORECASE,
)


def _parse_pub_date(raw: str | None) -> str | None:
    if not raw or not raw.strip():
        return None
    try:
        dt = email.utils.parsedate_to_datetime(raw.strip())
    except (TypeError, ValueError):
        return None
    return dt.date().isoformat()


def _extract_talentsoft_city(title: str, text: str | None) -> str:
    for sep in (",", " - ", " – "):
        if sep in title:
            tail = title.rsplit(sep, 1)[-1].strip()
            city = lookup_danish_city(tail)
            if city:
                return city
    return find_danish_city_in_text(text) or ""


def _classify_hrmanager_location(title: str, text: str | None) -> tuple[bool, str, bool]:
    """Return (keep_in_denmark, city, missing_location_warning)."""
    title_dk_city = find_danish_city_in_text(title)
    if _FOREIGN_TITLE_RE.search(title) and not title_dk_city:
        return False, "", False

    dk_city = title_dk_city or find_danish_city_in_text(text)
    has_dk_workplace = bool(dk_city) or bool(_DANISH_WORKPLACE_RE.search(text or ""))

    if _FOREIGN_WORKPLACE_RE.search(text or "") and not has_dk_workplace:
        return False, "", False

    if dk_city:
        return True, dk_city, False
    if has_dk_workplace:
        return True, "", False
    return True, "", True


def parse_rss(
    xml_bytes: bytes, company: CompanyConfig
) -> tuple[int, list[NormalizedPosting], list[str]]:
    """Parse an RSS feed for teamtailor, talentsoft, or hr_manager."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise FormatChangeError(f"Unreadable XML in rss ({company.vendor}): {exc}") from exc

    channel = root.find("channel")
    if root.tag.split("}")[-1].lower() != "rss" and channel is None:
        raise FormatChangeError(f"Missing 'rss/channel' root in rss ({company.vendor})")

    items = root.findall(".//item")
    postings: list[NormalizedPosting] = []
    warnings: list[str] = []

    for item in items:
        title_el = item.find("title")
        link_el = item.find("link")
        desc_el = item.find("description")
        if title_el is None or link_el is None or desc_el is None:
            missing = [
                name
                for name, el in (("title", title_el), ("link", link_el), ("description", desc_el))
                if el is None
            ]
            raise FormatChangeError(f"Missing RSS item tag(s): {', '.join(missing)}")

        title = html.unescape((title_el.text or "").strip())
        link = (link_el.text or "").strip()
        if not title or not link:
            raise FormatChangeError("Empty 'title' or 'link' in RSS item")

        text = clean_ad_text(desc_el.text or "")
        pub_date = _parse_pub_date(item.findtext("pubDate"))
        vendor = company.vendor

        if vendor == "teamtailor":
            id_match = _TEAMTAILOR_ID_RE.search(link)
            if id_match:
                source_job_id = id_match.group(1)
            else:
                guid = (item.findtext("guid") or "").strip()
                if not guid:
                    raise FormatChangeError(f"Missing Teamtailor job id in link/guid: {link}")
                source_job_id = guid

            locations = item.findall(".//{*}location")
            dk_cities: list[str] = []
            has_dk = False
            for loc in locations:
                country_el = loc.find("{*}country")
                city_el = loc.find("{*}city")
                if country_el is not None and is_denmark_country(country_el.text):
                    has_dk = True
                    if city_el is not None and city_el.text and city_el.text.strip():
                        dk_cities.append(city_el.text.strip())
            if not has_dk:
                continue

            city = dk_cities[0] if dk_cities else ""
            remote_raw = (
                item.findtext("remoteStatus") or item.findtext("{*}remoteStatus") or ""
            ).strip().lower()
            if remote_raw == "hybrid":
                work_mode, work_mode_source = "hybrid", "feed"
            elif remote_raw in {"remote", "fully", "full"}:
                work_mode, work_mode_source = "remote", "feed"
            elif remote_raw in {"onsite", "on-site", "on_site"}:
                work_mode, work_mode_source = "on-site", "feed"
            else:
                work_mode, work_mode_source = infer_work_mode_from_text(text)

        elif vendor == "talentsoft":
            query = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)
            id_vals = query.get("idOffre") or query.get("idoffre")
            if not id_vals or not id_vals[0].strip():
                raise FormatChangeError(f"Missing 'idOffre' in TalentSoft link: {link}")
            source_job_id = id_vals[0].strip()
            city = _extract_talentsoft_city(title, text)
            work_mode, work_mode_source = infer_work_mode_from_text(text)

        elif vendor == "hr_manager":
            query = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)
            proj_vals = query.get("ProjectId") or query.get("projectid")
            if not proj_vals or not proj_vals[0].strip():
                raise FormatChangeError(f"Missing 'ProjectId' in HR-Manager link: {link}")
            source_job_id = proj_vals[0].strip()

            keep, city, warn_no_loc = _classify_hrmanager_location(title, text)
            if not keep:
                continue
            if not city and company.source.get("single_site_city"):
                city = str(company.source["single_site_city"]).strip()
                warn_no_loc = False
            if warn_no_loc:
                warnings.append(
                    f"{company.id}: posting {source_job_id} ({title!r}) has no location in text; kept with empty city"
                )
            work_mode, work_mode_source = infer_work_mode_from_text(text)

        else:
            raise FormatChangeError(f"Unsupported RSS vendor: {vendor}")

        categories = [c.text.strip() for c in item.findall("category") if c.text and c.text.strip()]
        dept_txt = (item.findtext("{*}department") or "").strip() or None
        remote_txt = (item.findtext("remoteStatus") or item.findtext("{*}remoteStatus") or "").strip() or None
        rss_extra = sanitize_source_extra(
            {
                "categories": categories,
                "department": dept_txt,
                "remoteStatus": remote_txt,
                "pubDate": (item.findtext("pubDate") or "").strip() or None,
            }
        )
        postings.append(
            NormalizedPosting(
                source_job_id=source_job_id,
                title=title,
                url=link,
                city=city,
                country="Denmark",
                published_date=pub_date,
                work_mode=work_mode,
                work_mode_source=work_mode_source,
                text=text,
                source_extra=rss_extra,
                apply_deadline=extract_apply_deadline(text),
                employment_type=extract_employment_type(title, text),
            )
        )

    return len(items), postings, warnings


def _hrmanager_take_param(feed_url: str) -> int:
    """Return the 'take' query parameter for an HR-Manager RSS URL (supplier default: 25)."""
    query = urllib.parse.parse_qs(urllib.parse.urlparse(feed_url).query)
    raw = (query.get("take") or query.get("Take") or ["25"])[0]
    try:
        val = int(raw)
        return val if val > 0 else 25
    except (TypeError, ValueError):
        return 25


def read(company: CompanyConfig, fetcher: PoliteFetcher) -> ReadResult:
    """Fetch and parse an RSS feed (1 request)."""
    started = time.monotonic()
    feed_url = company.source["feed"]
    res = fetcher.get(feed_url)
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
        raw_count, postings, warnings = parse_rss(res.body, company)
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

    if company.vendor == "hr_manager":
        take = _hrmanager_take_param(feed_url)
        if raw_count >= take:
            return ReadResult(
                status="incomplete",
                postings=postings,
                requests=1,
                bytes=len(res.body),
                seconds=elapsed,
                warnings=warnings,
                raw_count=raw_count,
                http_status=res.http_status,
                error="possibly_truncated",
                primary_raw_body=res.body,
                primary_raw_ext="xml",
            )

    return ReadResult(
        status="complete",
        postings=postings,
        requests=1,
        bytes=len(res.body),
        seconds=elapsed,
        warnings=warnings,
        raw_count=raw_count,
        http_status=res.http_status,
        primary_raw_body=res.body,
        primary_raw_ext="xml",
    )
