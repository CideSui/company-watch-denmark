"""Loader for tests/labels_sample.csv applying Data Contract v2 clarifications."""

from __future__ import annotations

import csv
from pathlib import Path


def load_labels_sample(path: str | Path) -> list[dict[str, str]]:
    """Load labelled sample CSV and normalize 'not stated (no text)' -> 'no text' (B1)."""
    sample_path = Path(path)
    with sample_path.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))

    for row in rows:
        if row.get("danish") == "not stated (no text)":
            row["danish"] = "no text"
    return rows
