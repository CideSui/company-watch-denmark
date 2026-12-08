"""Shared helpers for Company Watch Denmark."""

from collector.shared.config import CompanyConfig, ConfigError, ConfigLoadResult, load_config
from collector.shared.db import connect_db, init_db, make_uid
from collector.shared.http import FetchResult, MissingContactError, PoliteFetcher, build_user_agent
from collector.shared.pii import scrub_pii
from collector.shared.repost import PriorPosting, REPOST_WINDOW_DAYS, find_repost_of, make_repost_key
from collector.shared.sample import load_labels_sample
from collector.shared.title_classifier import is_it_cp_title
from collector.shared.title_norm import title_norm

__all__ = [
    "CompanyConfig",
    "ConfigError",
    "ConfigLoadResult",
    "FetchResult",
    "MissingContactError",
    "PoliteFetcher",
    "PriorPosting",
    "REPOST_WINDOW_DAYS",
    "build_user_agent",
    "connect_db",
    "find_repost_of",
    "init_db",
    "is_it_cp_title",
    "load_config",
    "load_labels_sample",
    "make_repost_key",
    "make_uid",
    "scrub_pii",
    "title_norm",
]
