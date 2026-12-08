"""Polite HTTP fetcher: 1 request at a time per host, >=2s delay, 30s timeout, never retries 403/429."""

from __future__ import annotations

import os
import re
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal
from urllib.parse import urlparse

import requests

DEFAULT_REPO_URL = "https://github.com/CideSui/company-watch-denmark"
DEFAULT_CONTACT = "<owner-email-placeholder>"
DEFAULT_MIN_INTERVAL = 2.0
DEFAULT_TIMEOUT = 30.0


_BOT_CHECK_RE = re.compile(
    r"(?:"
    r"<title>\s*Just a moment\.\.\.\s*</title>|"
    r"cf-browser-verification|_cf_chl_opt|"
    r"Attention Required!\s*\|\s*Cloudflare|"
    r"verify you are human|"
    r"captcha-delivery\.com|"
    r"enable JavaScript and cookies to continue"
    r")",
    re.IGNORECASE,
)


def is_bot_check_response(
    body: bytes | None,
    headers: Mapping[str, str] | None = None,
) -> bool:
    """Return True when an HTTP response body looks like an anti-bot challenge page."""
    if not body:
        return False
    if headers:
        ctype = next((v for k, v in headers.items() if k.lower() == "content-type"), "")
        if ctype and "html" not in ctype.lower():
            return False
    snippet = body[:32768].decode("utf-8", errors="ignore")
    return bool(_BOT_CHECK_RE.search(snippet))


class MissingContactError(RuntimeError):
    """Raised when COMPANY_WATCH_CONTACT is missing before making a live HTTP request."""


def build_user_agent(
    repo_url: str = DEFAULT_REPO_URL,
    contact: str = DEFAULT_CONTACT,
) -> str:
    """Build the User-Agent header required by Data Contract v2."""
    return f"CompanyWatchDK/0.1 (+{repo_url}; contact: {contact})"


@dataclass(frozen=True)
class FetchResult:
    """Normalized outcome of an HTTP fetch."""

    status: Literal["ok", "blocked", "error"]
    http_status: int | None
    body: bytes | None
    headers: dict[str, str] = field(default_factory=dict)
    url: str = ""
    elapsed_seconds: float = 0.0
    attempts: int = 0
    error: str | None = None

    @property
    def text(self) -> str:
        """Decode response body as UTF-8, returning '' when no body is present."""
        if self.body is None:
            return ""
        return self.body.decode("utf-8", errors="replace")


class PoliteFetcher:
    """Single-host-serialized, rate-limited HTTP client."""

    def __init__(
        self,
        *,
        contact: str | None = None,
        repo_url: str = DEFAULT_REPO_URL,
        user_agent: str | None = None,
        min_interval: float = DEFAULT_MIN_INTERVAL,
        timeout: float = DEFAULT_TIMEOUT,
        session: requests.Session | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        if user_agent is not None:
            self.user_agent = user_agent
            self._has_contact = True
        else:
            resolved_contact = (
                contact if contact is not None else os.environ.get("COMPANY_WATCH_CONTACT", "")
            ).strip()
            self._has_contact = bool(resolved_contact)
            self.user_agent = build_user_agent(
                repo_url=repo_url,
                contact=resolved_contact or "<missing>",
            )
        self.min_interval = min_interval
        self.timeout = timeout
        self._session = session or requests.Session()
        self._clock = clock
        self._sleeper = sleeper

        self._guard = threading.Lock()
        self._host_locks: dict[str, threading.Lock] = {}
        self._last_request_at: dict[str, float] = {}

    def _get_host_lock(self, host: str) -> threading.Lock:
        with self._guard:
            lock = self._host_locks.get(host)
            if lock is None:
                lock = threading.Lock()
                self._host_locks[host] = lock
            return lock

    def _wait_for_host_slot(self, host: str) -> None:
        last_at = self._last_request_at.get(host)
        if last_at is None:
            return
        elapsed = self._clock() - last_at
        if elapsed < self.min_interval:
            self._sleeper(self.min_interval - elapsed)

    def fetch(
        self,
        url: str,
        *,
        method: str = "GET",
        headers: Mapping[str, str] | None = None,
        json_body: Any = None,
        data: Any = None,
    ) -> FetchResult:
        """Fetch a URL politely, retrying once on network/5xx errors and never retrying 403/429."""
        if not self._has_contact:
            raise MissingContactError(
                "COMPANY_WATCH_CONTACT environment variable is required before making HTTP requests"
            )
        parsed = urlparse(url)
        host = parsed.netloc.lower()
        if not parsed.scheme or not host:
            raise ValueError(f"Invalid URL (missing scheme or host): {url!r}")

        merged_headers = {"User-Agent": self.user_agent}
        if headers:
            merged_headers.update(headers)

        host_lock = self._get_host_lock(host)
        started = self._clock()

        with host_lock:
            for attempt in (1, 2):
                self._wait_for_host_slot(host)
                try:
                    resp = self._session.request(
                        method,
                        url,
                        headers=merged_headers,
                        json=json_body,
                        data=data,
                        timeout=self.timeout,
                    )
                except requests.RequestException as exc:
                    self._last_request_at[host] = self._clock()
                    if attempt == 1:
                        continue
                    return FetchResult(
                        status="error",
                        http_status=None,
                        body=None,
                        url=url,
                        elapsed_seconds=self._clock() - started,
                        attempts=attempt,
                        error=str(exc),
                    )

                self._last_request_at[host] = self._clock()
                resp_headers = dict(resp.headers)

                if resp.status_code in (403, 429) or is_bot_check_response(
                    resp.content, resp_headers
                ):
                    reason = (
                        f"HTTP {resp.status_code}"
                        if resp.status_code in (403, 429)
                        else "bot_check"
                    )
                    return FetchResult(
                        status="blocked",
                        http_status=resp.status_code,
                        body=resp.content,
                        headers=resp_headers,
                        url=url,
                        elapsed_seconds=self._clock() - started,
                        attempts=attempt,
                        error=reason,
                    )

                if 500 <= resp.status_code < 600:
                    if attempt == 1:
                        continue
                    return FetchResult(
                        status="error",
                        http_status=resp.status_code,
                        body=resp.content,
                        headers=resp_headers,
                        url=url,
                        elapsed_seconds=self._clock() - started,
                        attempts=attempt,
                        error=f"HTTP {resp.status_code}",
                    )

                if 200 <= resp.status_code < 300:
                    return FetchResult(
                        status="ok",
                        http_status=resp.status_code,
                        body=resp.content,
                        headers=resp_headers,
                        url=url,
                        elapsed_seconds=self._clock() - started,
                        attempts=attempt,
                    )

                return FetchResult(
                    status="error",
                    http_status=resp.status_code,
                    body=resp.content,
                    headers=resp_headers,
                    url=url,
                    elapsed_seconds=self._clock() - started,
                    attempts=attempt,
                    error=f"HTTP {resp.status_code}",
                )

        raise AssertionError("Unreachable")  # pragma: no cover

    def get(self, url: str, *, headers: Mapping[str, str] | None = None) -> FetchResult:
        """Convenience wrapper for GET requests."""
        return self.fetch(url, method="GET", headers=headers)

    def post(
        self,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        json_body: Any = None,
        data: Any = None,
    ) -> FetchResult:
        """Convenience wrapper for POST requests."""
        return self.fetch(url, method="POST", headers=headers, json_body=json_body, data=data)
