"""Score collector.labels against tests/labels_sample.csv (Round 3 B2)."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from collector.labels import LABELS_VERSION, PostingLabels, label_posting
from collector.readers.base import NormalizedPosting
from collector.readers.common import clean_ad_text
from collector.readers.json_api import parse_json_api
from collector.readers.rss import parse_rss
from collector.readers.sap_xml import parse_sap_xml
from collector.readers.workday import parse_workday_list
from collector.shared.config import CompanyConfig, load_config
from collector.shared.sample import load_labels_sample

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = REPO_ROOT / "fixtures"
SAMPLE_CSV = REPO_ROOT / "tests" / "labels_sample_v2.csv"
COMPANIES_YAML = REPO_ROOT / "companies.yaml"

TARGET_THRESHOLDS: dict[str, float] = {
    "role_family": 0.90,
    "level": 0.90,
    "danish": 0.90,
    "security_clearance": 1.00,
    "work_mode": 0.90,
    "ad_language": 0.90,
    "is_unsolicited": 1.00,
    "degree": 0.90,
}

LABEL_FIELDS: tuple[str, ...] = (
    "role_family",
    "level",
    "danish",
    "security_clearance",
    "work_mode",
    "ad_language",
    "is_unsolicited",
    "degree",
)


@dataclass(frozen=True)
class Disagreement:
    """Single mismatch between sample ground truth and rule output."""

    sample_id: str
    company: str
    title: str
    field: str
    sample_value: str
    rule_value: str


@dataclass(frozen=True)
class SampleScoreReport:
    """Aggregated scoring results across all sample rows."""

    total: int
    correct: dict[str, int]
    accuracy: dict[str, float]
    disagreements: list[Disagreement]


def _load_fixture_index(
    company_map: dict[str, CompanyConfig],
    rows: list[dict[str, str]],
) -> dict[tuple[str, str], NormalizedPosting]:
    """Parse each referenced 4 Dec fixture once and index postings by sample key."""
    index: dict[tuple[str, str], NormalizedPosting] = {}
    parsed_files: set[tuple[str, str]] = set()

    for row in rows:
        company_id = row["company"]
        fixture_file = row["fixture_file"]
        cache_key = (company_id, fixture_file)
        if cache_key in parsed_files:
            continue
        parsed_files.add(cache_key)

        company = company_map[company_id]
        raw = (FIXTURES_DIR / fixture_file).read_bytes()

        if company.reader == "sap_xml":
            _, postings = parse_sap_xml(raw, company)
        elif company.reader == "rss":
            _, postings, _ = parse_rss(raw, company)
            # Some sample rows (e.g. SKOV Japan roles) are filtered out by Denmark filtering;
            # keep a raw <item> fallback so all 154 sample rows can still be scored.
            root = ET.fromstring(raw)
            for item in root.findall(".//item"):
                link_el = item.find("link")
                title_el = item.find("title")
                desc_el = item.find("description")
                link_val = (link_el.text or "").strip() if link_el is not None else ""
                if link_val and (fixture_file, link_val) not in index:
                    raw_desc = "".join(desc_el.itertext()) if desc_el is not None else ""
                    index[(fixture_file, link_val)] = NormalizedPosting(
                        source_job_id=link_val,
                        title=(title_el.text or "").strip() if title_el is not None else "",
                        url=link_val,
                        city="",
                        country="",
                        published_date=None,
                        work_mode="no text",
                        work_mode_source=None,
                        text=clean_ad_text(raw_desc),
                    )
        elif company.reader == "json_api":
            _, postings = parse_json_api(raw, company)
        elif company.reader == "workday":
            _, _, items = parse_workday_list(
                raw,
                host=company.source["host"],
                site=company.source["sites"][0],
                require_total=False,
            )
            postings = [
                NormalizedPosting(
                    source_job_id=it["source_job_id"],
                    title=it["title"],
                    url=it["url"],
                    city=it["city"],
                    country="Denmark",
                    published_date=None,
                    work_mode="no text",
                    work_mode_source=None,
                    text=None,
                    external_path=it["external_path"],
                    text_pending=True,
                )
                for it in items
            ]
        else:
            raise ValueError(f"Unsupported reader in sample fixture: {company.reader}")

        for p in postings:
            index[(fixture_file, p.source_job_id)] = p
            index[(fixture_file, p.url)] = p
            if p.external_path:
                index[(fixture_file, p.external_path)] = p

    return index


def _predicted_dict(labels: PostingLabels) -> dict[str, str]:
    return {
        "role_family": labels.role_family,
        "level": labels.level,
        "danish": labels.danish,
        "security_clearance": labels.security_clearance,
        "work_mode": labels.work_mode,
        "ad_language": labels.ad_language,
        "is_unsolicited": "true" if labels.is_unsolicited else "false",
        "degree": labels.degree,
    }


def evaluate_sample(
    sample_csv: Path = SAMPLE_CSV,
    companies_yaml: Path = COMPANIES_YAML,
) -> SampleScoreReport:
    """Evaluate collector.labels against every row in tests/labels_sample.csv."""
    cfg = load_config(companies_yaml)
    company_map: dict[str, CompanyConfig] = {}
    for c in cfg.companies:
        company_map[c.id.lower()] = c
        company_map[c.name.lower()] = c
        company_map[c.id.replace("-", " ").lower()] = c
    rows = load_labels_sample(sample_csv)
    normalized_rows = []
    for r in rows:
        key = r["company"].lower()
        if key not in company_map:
            matches = [c for c in cfg.companies if c.name.lower().startswith(key) or c.id.startswith(key.replace(" ", "-"))]
            if len(matches) == 1:
                company_map[key] = matches[0]
        normalized_rows.append({**r, "company": key})
    posting_index = _load_fixture_index(company_map, normalized_rows)

    correct = {field: 0 for field in LABEL_FIELDS}
    disagreements: list[Disagreement] = []

    for row in rows:
        posting = posting_index.get((row["fixture_file"], row["fixture_key"]))
        if posting is None:
            raise KeyError(
                f"Sample row {row['id']} ({row['fixture_file']} / {row['fixture_key']}) not found"
            )
        predicted = label_posting(
            posting.title,
            posting.text,
            feed_work_mode=posting.work_mode,
            feed_work_mode_source=posting.work_mode_source,
            seniority_hint=posting.seniority_hint,
        )
        pred_map = _predicted_dict(predicted)
        for field in LABEL_FIELDS:
            expected = row[field]
            got = pred_map[field]
            if got == expected:
                correct[field] += 1
            else:
                disagreements.append(
                    Disagreement(
                        sample_id=row["id"],
                        company=row["company"],
                        title=posting.title,
                        field=field,
                        sample_value=expected,
                        rule_value=got,
                    )
                )

    total = len(rows)
    accuracy = {field: correct[field] / total for field in LABEL_FIELDS}
    return SampleScoreReport(
        total=total,
        correct=correct,
        accuracy=accuracy,
        disagreements=disagreements,
    )


def format_report(report: SampleScoreReport) -> str:
    """Render a human-readable score table and disagreement list."""
    lines = [
        f"Labels version: {LABELS_VERSION} (n={report.total})",
        "",
        f"{'Field':<20} {'Correct':>9} {'Accuracy':>9} {'Target':>9} {'Status':>8}",
        "-" * 60,
    ]
    for field in LABEL_FIELDS:
        acc = report.accuracy[field]
        target = TARGET_THRESHOLDS[field]
        status = "PASS" if acc >= target else "MISS"
        lines.append(
            f"{field:<20} {report.correct[field]:>4}/{report.total:<4} {acc * 100:>8.1f}% "
            f"{target * 100:>8.0f}% {status:>8}"
        )
    lines.append("")
    lines.append(f"Total disagreements: {len(report.disagreements)}")
    for d in report.disagreements:
        lines.append(
            f"  {d.sample_id} | {d.company} | {d.field} | "
            f"sample={d.sample_value} | rule={d.rule_value} | {d.title}"
        )
    return "\n".join(lines)


def main() -> int:
    report = evaluate_sample()
    print(format_report(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
