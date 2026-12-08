"""Verify every row in tests/labels_sample.csv joins to its fixture file."""

from __future__ import annotations

import csv
import json
import xml.etree.ElementTree as ET
from pathlib import Path

from collector.shared.sample import load_labels_sample

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = REPO_ROOT / "fixtures"
SAMPLE_CSV = REPO_ROOT / "tests" / "labels_sample.csv"


def _extract_keys(fixture_file: str, key_field: str) -> set[str]:
    raw = (FIXTURES_DIR / fixture_file).read_bytes()

    if fixture_file == "sap_xml_terma.xml":
        root = ET.fromstring(raw)
        return {
            el.text.strip()
            for job in root.findall(".//Job")
            if (el := job.find(key_field)) is not None and el.text
        }

    if fixture_file.startswith("rss_"):
        root = ET.fromstring(raw)
        return {
            el.text.strip()
            for item in root.findall(".//item")
            if (el := item.find("link")) is not None and el.text
        }

    data = json.loads(raw.decode("utf-8"))

    if fixture_file == "json_ashby_teton.json":
        return {str(job[key_field]) for job in data.get("jobs", []) if key_field in job}

    if fixture_file == "json_smartrecruiters_beumer.json":
        return {str(job[key_field]) for job in data.get("content", []) if key_field in job}

    if fixture_file == "json_jibe_schneider.json":
        keys: set[str] = set()
        for item in data.get("jobs", []):
            payload = item.get("data", item)
            if payload.get("apply_url") is not None:
                keys.add(str(payload["apply_url"]))
            if payload.get("req_id") is not None:
                keys.add(str(payload["req_id"]))
        return keys

    if fixture_file == "json_recruitee_soundboks.json":
        return {str(job[key_field]) for job in data.get("offers", []) if key_field in job}

    if fixture_file == "workday_list_lego.json":
        return {str(job[key_field]) for job in data.get("jobPostings", []) if key_field in job}

    raise AssertionError(f"Unhandled fixture_file in sample join test: {fixture_file}")


def test_all_154_sample_rows_join_to_fixtures() -> None:
    with SAMPLE_CSV.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))

    assert len(rows) == 154

    key_cache: dict[tuple[str, str], set[str]] = {}
    misses: list[tuple[str, str, str, str]] = []

    for row in rows:
        cache_key = (row["fixture_file"], row["fixture_key_field"])
        if cache_key not in key_cache:
            key_cache[cache_key] = _extract_keys(*cache_key)
        if row["fixture_key"] not in key_cache[cache_key]:
            misses.append(
                (row["id"], row["fixture_file"], row["fixture_key_field"], row["fixture_key"])
            )

    assert not misses, f"Missing fixture_key matches ({len(misses)}): {misses}"


def test_sample_clarifications_danish_no_text_and_unsolicited_level() -> None:
    rows = load_labels_sample(SAMPLE_CSV)
    assert len(rows) == 154
    for row in rows:
        assert row["danish"] != "not stated (no text)"
        if row["is_unsolicited"] == "true":
            assert row["level"] == "n/a"
        else:
            assert row["level"] != "n/a"
