"""Unit tests for C3 cheap title-only IT/CP classifier."""

from __future__ import annotations

from pathlib import Path

from collector.shared.sample import load_labels_sample
from collector.shared.title_classifier import is_it_cp_title

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_known_it_cp_and_non_it_titles() -> None:
    assert is_it_cp_title("Software Engineer (C++/BLE/Native)") is True
    assert is_it_cp_title("Embedded Software Developer (Embedded Linux) 1") is True
    assert is_it_cp_title("Senior Test Engineer") is True
    assert is_it_cp_title("Electrical Design Engineer") is True
    assert is_it_cp_title("Robotics Vision & AI Engineer") is True
    assert is_it_cp_title("NC-Programmør, Digital Manufacturing, Grenaa") is False
    assert is_it_cp_title("Plastmager til Støberiet - Weekend") is False
    assert is_it_cp_title("Financial Controller, Lystrup") is False
    assert is_it_cp_title("Sales Manager") is False
    assert is_it_cp_title("Quality Engineer, Aerostructures, Grenaa") is False


def test_title_classifier_recall_on_sample_is_above_90_percent() -> None:
    rows = load_labels_sample(REPO_ROOT / "tests" / "labels_sample.csv")
    it_cp_rows = [r for r in rows if r["role_family"] != "non-IT"]
    hits = sum(1 for r in it_cp_rows if is_it_cp_title(r["title"]))
    assert hits / len(it_cp_rows) >= 0.90

    # Specifically verify all BEUMER IT/CP titles (no text in feed) are caught
    beumer_it_cp = [
        r for r in it_cp_rows if r["company"] == "BEUMER Group"
    ]
    assert all(is_it_cp_title(r["title"]) for r in beumer_it_cp)
