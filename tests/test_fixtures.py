"""Verify every fixture file against fixtures/SHA256SUMS.txt."""

from __future__ import annotations

import hashlib
from pathlib import Path

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"

ORIGINAL_2026_12_04_SHA256: dict[str, str] = {
    "json_ashby_teton.json": "309fd6c1f31d6d159fe6f6e8619e5333ef7d617dac09af270992a9c5df022cbf",
    "json_jibe_schneider.json": "3dc00448054f179d967dcd88f863eefcf365c543615922ce3e64b3da2540d708",
    "json_recruitee_soundboks.json": "bc6fbce2c85a318aa5cb99d0c0187b85d2ae54b878dd7ccb917e76d1d46ca2e1",
    "json_smartrecruiters_beumer.json": "c1094816d46079556bd3496109976de2814fbef9cd0a37c87ce192dd8b7e6734",
    "rss_hrmanager_skov.xml": "8e70384db75e5801753bd0abe26704cdcde4d2ee0e555fd80ecc7fbb92b998c3",
    "rss_talentsoft_force.xml": "1c67f90ad84e03c0e8a4f510075dc5fa54ccf430eb25f87b03abe7a18cb0a353",
    "rss_teamtailor_wsa.xml": "d71e64e699e09ccbcf53b08c6c2decf29e5a7dc710a60230cf02d4e175f10af6",
    "sap_page_ambu.html": "2b43740be62bbaf3d66a14e176ace829af8dfc10967d9fac90c4a72c07d7fe4e",
    "sap_sitemap_ambu.xml": "70a738a64b3bfb8fad2cd63a0ebff4198d521efcecd5d942ba57cbb1ee02b935",
    "sap_xml_terma.xml": "246cb3c7b45e654068c4f845b1ee5674f1d3d505b89763807ad52f21ac3f4528",
    "schemaorg_page_gatehouse.html": "e40896ac5a1bfbafadc3b39d99d900af1b0bd8ab2b5762675abb4b3b39c9faf9",
    "workday_job_lego.json": "33001da5f6df26c9e7ad485711cebe777487161d8878fe76673839ad69046058",
    "workday_list_lego.json": "92ed3c30afd343d6d535370c7a6bde2f2c31fb82a974dd680076348bf9e82925",
}


def test_fixture_checksums_match_sha256sums() -> None:
    sums_path = FIXTURES_DIR / "SHA256SUMS.txt"
    lines = [
        line.strip()
        for line in sums_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(lines) >= 13

    checksums: dict[str, str] = {}
    for line in lines:
        expected_hash, filename = line.split(maxsplit=1)
        checksums[filename] = expected_hash
        file_path = FIXTURES_DIR / filename
        assert file_path.is_file(), f"Missing fixture file: {filename}"
        actual_hash = hashlib.sha256(file_path.read_bytes()).hexdigest()
        assert actual_hash == expected_hash, f"Checksum mismatch for {filename}"

    # Guarantee the 13 original 4 Dec 2026 fixtures were never altered
    for orig_name, orig_hash in ORIGINAL_2026_12_04_SHA256.items():
        assert checksums.get(orig_name) == orig_hash

    actual_data_files = {
        p.name
        for p in FIXTURES_DIR.iterdir()
        if p.is_file() and p.name not in {"README.md", "SHA256SUMS.txt"}
    }
    assert actual_data_files == set(checksums)
