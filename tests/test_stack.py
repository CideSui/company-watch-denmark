"""Tests for Round 7 Part E: tech stack dictionary, exact regex matching, and recomputation."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from collector.engine import apply_company_read, upsert_company
from collector.readers.base import NormalizedPosting, ReadResult
from collector.shared.config import CompanyConfig
from collector.shared.db import init_db
from collector.stack import (
    STACK_DICTIONARY_VERSION,
    extract_stack_terms,
    load_stack_dictionary,
    recompute_posting_stack,
)


def test_stack_dictionary_loads_258_verbatim_terms() -> None:
    terms = load_stack_dictionary()
    assert len(terms) == 258
    kinds = {t.kind for t in terms}
    assert kinds == {"tool", "general", "standard"}


def test_extract_stack_terms_respects_word_boundaries_and_case() -> None:
    hits = extract_stack_terms("We use Python, C/C++, TypeScript, and Rust in Aarhus C.")
    assert "Python" in hits
    assert "C" in hits
    assert "C++" in hits
    assert "TypeScript" in hits
    assert "Rust" in hits

    # Lower-case Danish "rust" (corrosion) must not match capital-R Rust
    da_hits = extract_stack_terms("Beskyttelse mod rust i Aarhus C. Vi bruger JavaScript.")
    assert "Rust" not in da_hits
    assert "C" not in da_hits
    assert "JavaScript" in da_hits
    assert "Java" not in da_hits


def test_posting_stack_it_only_and_recompute(tmp_path: Path) -> None:
    db_path = tmp_path / "stack.sqlite"
    conn = init_db(db_path)
    try:
        co = CompanyConfig(
            id="demo",
            name="Demo",
            important=False,
            reader="json_api",
            vendor="ashby",
            source={"url": "https://example.com"},
        )
        upsert_company(conn, co)
        res = ReadResult(
            status="complete",
            http_status=200,
            requests=1,
            postings=[
                NormalizedPosting(
                    source_job_id="1",
                    title="Senior Python Engineer",
                    url="https://example.com/1",
                    city="Copenhagen",
                    country="Denmark",
                    published_date=None,
                    work_mode="not stated",
                    work_mode_source=None,
                    text="Build services with Python and SQL.",
                ),
                NormalizedPosting(
                    source_job_id="2",
                    title="HR Business Partner",
                    url="https://example.com/2",
                    city="Copenhagen",
                    country="Denmark",
                    published_date=None,
                    work_mode="not stated",
                    work_mode_source=None,
                    text="We also mention Python in our company blurb.",
                ),
            ],
        )
        apply_company_read(conn, co, res, snapshot_date="2027-01-01", run_id="r1")
        it_terms = {r["term"] for r in conn.execute("SELECT term FROM posting_stack WHERE uid='demo:1'").fetchall()}
        hr_terms = {r["term"] for r in conn.execute("SELECT term FROM posting_stack WHERE uid='demo:2'").fetchall()}
        assert "Python" in it_terms and "SQL" in it_terms
        assert hr_terms == set()  # non-IT excluded

        # Recompute clears stale version and repopulates
        conn.execute("UPDATE posting_stack SET dictionary_version = 'stack-v1'")
        conn.commit()
        processed = recompute_posting_stack(conn, force=False)
        assert processed == 1
        vers = {r[0] for r in conn.execute("SELECT DISTINCT dictionary_version FROM posting_stack").fetchall()}
        assert vers == {STACK_DICTIONARY_VERSION}
    finally:
        conn.close()
