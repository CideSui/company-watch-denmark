"""Verify every fixture file against fixtures/SHA256SUMS.txt."""

from __future__ import annotations

import hashlib
from pathlib import Path

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"


def test_fixture_checksums_match_sha256sums() -> None:
    sums_path = FIXTURES_DIR / "SHA256SUMS.txt"
    lines = [
        line.strip()
        for line in sums_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(lines) == 13

    expected_files: set[str] = set()
    for line in lines:
        expected_hash, filename = line.split(maxsplit=1)
        expected_files.add(filename)
        file_path = FIXTURES_DIR / filename
        assert file_path.is_file(), f"Missing fixture file: {filename}"
        actual_hash = hashlib.sha256(file_path.read_bytes()).hexdigest()
        assert actual_hash == expected_hash, f"Checksum mismatch for {filename}"

    actual_data_files = {
        p.name
        for p in FIXTURES_DIR.iterdir()
        if p.is_file() and p.name not in {"README.md", "SHA256SUMS.txt"}
    }
    assert actual_data_files == expected_files
