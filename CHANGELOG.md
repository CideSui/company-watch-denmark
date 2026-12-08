# Changelog

All notable changes to `companies.yaml`, label rules, and the database schema are recorded here.

## 2026-12-08 — Round 0 (Setup)
- Initialized repository layout (`collector/`, `site/`, `data/`, `fixtures/`, `tests/`, `.github/workflows/`).
- Added `companies.yaml` (31 group-A companies + 1 pending company `kamstrup`) and `collector/shared/config.py` schema validation.
- Added 13 raw vendor fixtures from `2026-12-04` with `fixtures/SHA256SUMS.txt` and `tests/labels_sample.csv` (154 labelled postings).
- Implemented shared helpers: `collector/shared/title_norm.py`, `collector/shared/pii.py`, `collector/shared/http.py`.
- Implemented SQLite schema v2 (`companies`, `postings`, `snapshots`, `labels`, `events`) in `collector/shared/db.py`.
- Added `.github/workflows/tests.yml` to run `pytest -q` on push and pull request.
