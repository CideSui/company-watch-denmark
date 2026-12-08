"""Shared helpers for Company Watch Denmark."""

from collector.shared.config import CompanyConfig, ConfigError, ConfigLoadResult, load_config
from collector.shared.db import connect_db, init_db, make_uid
from collector.shared.http import FetchResult, PoliteFetcher, build_user_agent
from collector.shared.pii import scrub_pii
from collector.shared.title_norm import title_norm

__all__ = [
    "CompanyConfig",
    "ConfigError",
    "ConfigLoadResult",
    "FetchResult",
    "PoliteFetcher",
    "build_user_agent",
    "connect_db",
    "init_db",
    "load_config",
    "make_uid",
    "scrub_pii",
    "title_norm",
]
