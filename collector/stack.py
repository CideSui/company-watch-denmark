"""Tech stack dictionary matcher for IT/CP postings (Data Contract v5, Round 7 Part E)."""

from __future__ import annotations

import csv
import re
import sqlite3
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DICT_PATH = REPO_ROOT / "stack_dictionary_v2.csv"
STACK_DICTIONARY_VERSION = "stack-v2"


@dataclass(frozen=True)
class StackTerm:
    """Single row from stack_dictionary_v2.csv with compiled regex verbatim."""

    term: str
    group: str
    kind: str  # 'tool' | 'general' | 'standard'
    regex_raw: str
    flags_raw: str
    pattern: re.Pattern[str]
    it_postings_26dec: int


def _parse_flags(flags_str: str) -> int:
    flags = 0
    for ch in (flags_str or "").strip().lower():
        if ch == "i":
            flags |= re.IGNORECASE
        elif ch == "m":
            flags |= re.MULTILINE
        elif ch == "s":
            flags |= re.DOTALL
    return flags


@lru_cache(maxsize=4)
def load_stack_dictionary(dict_path: str | Path = DEFAULT_DICT_PATH) -> tuple[StackTerm, ...]:
    """Load and compile stack_dictionary_v2.csv regexes verbatim (never modified)."""
    path = Path(dict_path)
    terms: list[StackTerm] = []
    with path.open("r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            flags_raw = row.get("flags") or ""
            regex_raw = row["regex"]
            pattern = re.compile(regex_raw, _parse_flags(flags_raw))
            cnt_raw = (row.get("it_postings_26dec") or "0").strip()
            terms.append(
                StackTerm(
                    term=row["term"],
                    group=row["group"],
                    kind=row["kind"],
                    regex_raw=regex_raw,
                    flags_raw=flags_raw,
                    pattern=pattern,
                    it_postings_26dec=int(cnt_raw) if cnt_raw.isdigit() else 0,
                )
            )
    return tuple(terms)


def extract_stack_terms(
    text: str | None,
    *,
    dict_path: Path = DEFAULT_DICT_PATH,
) -> list[str]:
    """Return all dictionary terms mentioned in text (empty if text is empty)."""
    if not text or not text.strip():
        return []
    return [t.term for t in load_stack_dictionary(str(dict_path)) if t.pattern.search(text)]


def update_posting_stack(
    conn: sqlite3.Connection,
    uid: str,
    role_family: str,
    text: str | None,
    *,
    dict_path: Path = DEFAULT_DICT_PATH,
) -> int:
    """Replace posting_stack rows for uid. Stores matches for IT/CP postings with text only."""
    conn.execute("DELETE FROM posting_stack WHERE uid = ?", (uid,))
    if role_family == "non-IT" or not text or not text.strip():
        return 0
    terms = extract_stack_terms(text, dict_path=dict_path)
    if terms:
        conn.executemany(
            "INSERT INTO posting_stack (uid, term, dictionary_version) VALUES (?, ?, ?)",
            [(uid, term, STACK_DICTIONARY_VERSION) for term in terms],
        )
    return len(terms)


def recompute_posting_stack(
    conn: sqlite3.Connection,
    *,
    dict_path: Path = DEFAULT_DICT_PATH,
    force: bool = False,
) -> int:
    """Compute posting_stack for all IT/CP postings with text. Returns number of postings processed."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS posting_stack (
            uid TEXT NOT NULL REFERENCES postings(uid) ON DELETE CASCADE,
            term TEXT NOT NULL,
            dictionary_version TEXT NOT NULL,
            PRIMARY KEY (uid, term)
        )
        """
    )
    rows = conn.execute(
        """
        SELECT p.uid, l.role_family, p.text
        FROM postings p
        JOIN labels l ON l.uid = p.uid
        WHERE l.role_family != 'non-IT' AND p.text IS NOT NULL AND TRIM(p.text) != ''
        """
    ).fetchall()

    if not force:
        stale_ver = conn.execute(
            "SELECT 1 FROM posting_stack WHERE dictionary_version != ? LIMIT 1",
            (STACK_DICTIONARY_VERSION,),
        ).fetchone()
        existing_cnt = conn.execute("SELECT COUNT(*) FROM posting_stack").fetchone()[0]
        if existing_cnt > 0 and stale_ver is None:
            return 0

    dictionary = load_stack_dictionary(str(dict_path))
    with conn:
        conn.execute("DELETE FROM posting_stack")
        inserts: list[tuple[str, str, str]] = []
        for row in rows:
            txt = row["text"]
            uid = row["uid"]
            for t in dictionary:
                if t.pattern.search(txt):
                    inserts.append((uid, t.term, STACK_DICTIONARY_VERSION))
        if inserts:
            conn.executemany(
                "INSERT INTO posting_stack (uid, term, dictionary_version) VALUES (?, ?, ?)",
                inserts,
            )
    return len(rows)
