"""Unit tests for 30-day repost deduplication (collector.shared.repost)."""

from __future__ import annotations

from collector.shared.repost import PriorPosting, find_repost_of, make_repost_key


def test_repost_key_ignores_city_and_punctuation() -> None:
    assert (
        make_repost_key("terma", "Software Engineer, Lystrup")
        == make_repost_key("terma", "Software Engineer - Søborg")
        == "terma|software engineer"
    )


def test_open_and_closed_under_30_days_are_reposts() -> None:
    open_prior = PriorPosting(
        uid="terma:100",
        company_id="terma",
        title_norm="software engineer",
        status="open",
    )
    assert (
        find_repost_of(
            [open_prior],
            company_id="terma",
            raw_title="Software Engineer, Lystrup",
            snapshot_date="2027-01-10",
        )
        == "terma:100"
    )

    closed_29_days = PriorPosting(
        uid="terma:101",
        company_id="terma",
        title_norm="software engineer",
        status="closed",
        closed_date="2027-01-01",
    )
    assert (
        find_repost_of(
            [closed_29_days],
            company_id="terma",
            raw_title="Software Engineer",
            snapshot_date="2027-01-30",
        )
        == "terma:101"
    )


def test_closed_30_or_more_days_is_not_repost() -> None:
    closed_30_days = PriorPosting(
        uid="terma:101",
        company_id="terma",
        title_norm="software engineer",
        status="closed",
        closed_date="2027-01-01",
    )
    assert (
        find_repost_of(
            [closed_30_days],
            company_id="terma",
            raw_title="Software Engineer",
            snapshot_date="2027-01-31",
        )
        is None
    )


def test_repost_does_not_chain_and_respects_company_boundary() -> None:
    repost_child = PriorPosting(
        uid="terma:102",
        company_id="terma",
        title_norm="software engineer",
        status="open",
        repost_of="terma:100",
    )
    other_company = PriorPosting(
        uid="ambu:200",
        company_id="ambu",
        title_norm="software engineer",
        status="open",
    )
    assert (
        find_repost_of(
            [repost_child, other_company],
            company_id="terma",
            raw_title="Software Engineer",
            snapshot_date="2027-01-15",
        )
        is None
    )


def test_most_recent_matching_posting_wins() -> None:
    older_closed = PriorPosting(
        uid="terma:100",
        company_id="terma",
        title_norm="software engineer",
        status="closed",
        closed_date="2027-01-10",
        last_seen="2027-01-07",
    )
    newer_open = PriorPosting(
        uid="terma:200",
        company_id="terma",
        title_norm="software engineer",
        status="open",
        last_seen="2027-01-20",
    )
    assert (
        find_repost_of(
            [older_closed, newer_open],
            company_id="terma",
            raw_title="Software Engineer",
            snapshot_date="2027-01-25",
        )
        == "terma:200"
    )
