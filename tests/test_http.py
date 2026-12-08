"""Unit tests for collector.shared.http.PoliteFetcher."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass

import pytest
import requests

from collector.shared.http import MissingContactError, PoliteFetcher, build_user_agent


class _FakeClock:
    def __init__(self) -> None:
        self.now = 100.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


@dataclass
class _FakeResponse:
    status_code: int
    content: bytes = b"ok"
    headers: dict[str, str] | None = None

    def __post_init__(self) -> None:
        if self.headers is None:
            self.headers = {"Content-Type": "text/plain"}


class _FakeSession:
    def __init__(self, outcomes: list[object]) -> None:
        self._outcomes = list(outcomes)
        self.calls: list[dict] = []

    def request(self, method: str, url: str, **kwargs):
        self.calls.append({"method": method, "url": url, **kwargs})
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def test_user_agent_and_timeout_sent() -> None:
    clock = _FakeClock()
    session = _FakeSession([_FakeResponse(200, b"hello")])
    fetcher = PoliteFetcher(
        contact="test@example.invalid", session=session, clock=clock, sleeper=clock.sleep
    )

    result = fetcher.get("https://example.dk/jobs")

    assert result.status == "ok"
    assert result.http_status == 200
    assert result.text == "hello"
    assert result.attempts == 1
    assert session.calls[0]["timeout"] == 30.0
    assert session.calls[0]["headers"]["User-Agent"] == build_user_agent(
        contact="test@example.invalid"
    )
    assert session.calls[0]["headers"]["User-Agent"].startswith("CompanyWatchDK/0.1 (+")


def test_missing_contact_refuses_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("COMPANY_WATCH_CONTACT", raising=False)
    clock = _FakeClock()
    session = _FakeSession([_FakeResponse(200, b"hello")])
    fetcher = PoliteFetcher(session=session, clock=clock, sleeper=clock.sleep)

    with pytest.raises(MissingContactError):
        fetcher.get("https://example.dk/jobs")
    assert session.calls == []


def test_same_host_waits_2_seconds_different_hosts_do_not() -> None:
    clock = _FakeClock()
    session = _FakeSession(
        [_FakeResponse(200), _FakeResponse(200), _FakeResponse(200)]
    )
    fetcher = PoliteFetcher(
        contact="test@example.invalid", session=session, clock=clock, sleeper=clock.sleep
    )

    fetcher.get("https://host-a.dk/1")
    clock.now += 0.5
    fetcher.get("https://host-a.dk/2")
    fetcher.get("https://host-b.dk/1")

    assert clock.sleeps == [pytest.approx(1.5)]


@pytest.mark.parametrize("code", [403, 429])
def test_403_and_429_return_blocked_and_never_retry(code: int) -> None:
    clock = _FakeClock()
    session = _FakeSession([_FakeResponse(code, b"forbidden")])
    fetcher = PoliteFetcher(
        contact="test@example.invalid", session=session, clock=clock, sleeper=clock.sleep
    )

    result = fetcher.get("https://blocked.dk/jobs")

    assert result.status == "blocked"
    assert result.http_status == code
    assert result.attempts == 1
    assert len(session.calls) == 1


def test_bot_check_page_returns_blocked_and_never_retries() -> None:
    clock = _FakeClock()
    session = _FakeSession(
        [
            _FakeResponse(
                200,
                b"<html><head><title>Just a moment...</title></head><body>cf-browser-verification</body></html>",
                headers={"Content-Type": "text/html; charset=utf-8"},
            )
        ]
    )
    fetcher = PoliteFetcher(
        contact="test@example.invalid", session=session, clock=clock, sleeper=clock.sleep
    )

    result = fetcher.get("https://cf.dk/jobs")

    assert result.status == "blocked"
    assert result.error == "bot_check"
    assert result.attempts == 1
    assert len(session.calls) == 1


def test_5xx_retries_once_and_can_recover() -> None:
    clock = _FakeClock()
    session = _FakeSession([_FakeResponse(503, b"busy"), _FakeResponse(200, b"ok")])
    fetcher = PoliteFetcher(
        contact="test@example.invalid", session=session, clock=clock, sleeper=clock.sleep
    )

    result = fetcher.get("https://flaky.dk/jobs")

    assert result.status == "ok"
    assert result.attempts == 2
    assert len(session.calls) == 2
    assert clock.sleeps == [pytest.approx(2.0)]


def test_5xx_twice_returns_error() -> None:
    clock = _FakeClock()
    session = _FakeSession([_FakeResponse(500), _FakeResponse(502)])
    fetcher = PoliteFetcher(
        contact="test@example.invalid", session=session, clock=clock, sleeper=clock.sleep
    )

    result = fetcher.get("https://down.dk/jobs")

    assert result.status == "error"
    assert result.http_status == 502
    assert result.attempts == 2


def test_network_error_retries_once() -> None:
    clock = _FakeClock()
    session = _FakeSession([requests.Timeout("timed out"), requests.ConnectionError("reset")])
    fetcher = PoliteFetcher(
        contact="test@example.invalid", session=session, clock=clock, sleeper=clock.sleep
    )

    result = fetcher.get("https://timeout.dk/jobs")

    assert result.status == "error"
    assert result.http_status is None
    assert result.attempts == 2
    assert "reset" in (result.error or "")


def test_404_is_not_retried() -> None:
    clock = _FakeClock()
    session = _FakeSession([_FakeResponse(404, b"missing")])
    fetcher = PoliteFetcher(
        contact="test@example.invalid", session=session, clock=clock, sleeper=clock.sleep
    )

    result = fetcher.get("https://missing.dk/jobs")

    assert result.status == "error"
    assert result.http_status == 404
    assert result.attempts == 1


def test_same_host_concurrency_is_serialized() -> None:
    active = 0
    max_active = 0
    guard = threading.Lock()

    class _ConcurrentSession:
        def request(self, method: str, url: str, **kwargs):
            nonlocal active, max_active
            with guard:
                active += 1
                max_active = max(max_active, active)
            time.sleep(0.02)
            with guard:
                active -= 1
            return _FakeResponse(200)

    fetcher = PoliteFetcher(
        contact="test@example.invalid", session=_ConcurrentSession(), min_interval=0.0
    )
    threads = [
        threading.Thread(target=fetcher.get, args=(f"https://same.dk/{i}",))
        for i in range(4)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert max_active == 1
