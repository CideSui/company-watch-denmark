"""Tests for collector.labels: sample scoring targets and Data Contract v2 traps."""

from __future__ import annotations

from collector.label_report import TARGET_THRESHOLDS, evaluate_sample
from collector.labels import LABELS_VERSION, label_posting


def test_sample_scoring_meets_all_targets() -> None:
    report = evaluate_sample()
    assert report.total == 154
    for field, target in TARGET_THRESHOLDS.items():
        acc = report.accuracy[field]
        assert acc >= target, (
            f"{field} accuracy {acc:.3f} below target {target:.3f} "
            f"({report.correct[field]}/{report.total})"
        )


def test_contract_trap_1_residence_years_not_senior() -> None:
    res = label_posting(
        "Systems Engineer",
        (
            "You must be able to obtain and maintain a NATO security clearance, "
            "which requires you to have resided in Denmark for the past 7 consecutive years."
        ),
    )
    assert res.security_clearance == "yes"
    assert res.level == "mid"


def test_contract_trap_2_danish_geo_phrases_not_language() -> None:
    res = label_posting(
        "Cloud Architect",
        (
            "Join our international team serving the Danish market and Danish defense "
            "customers across our Danish locations. Working language is English."
        ),
    )
    assert res.ad_language == "en"
    assert res.danish == "not stated"


def test_contract_trap_3_mentoring_juniors_not_junior() -> None:
    res = label_posting(
        "Senior Software Engineer",
        (
            "You will design distributed services and enjoy mentoring junior engineers "
            "and guiding junior colleagues across the team."
        ),
    )
    assert res.level == "senior"


def test_contract_trap_4_danish_ad_required_unless_plus_or_not_required() -> None:
    da_default = label_posting(
        "Softwareudvikler",
        "Vi søger en erfaren udvikler til vores team i Aarhus. Du skal arbejde med Python og cloud.",
    )
    assert da_default.ad_language == "da"
    assert da_default.danish == "required"

    da_plus = label_posting(
        "Softwareudvikler",
        "Vi søger en udvikler til vores internationale team i Aarhus. Dansk er en fordel, men engelsk er arbejdssproget.",
    )
    assert da_plus.ad_language == "da"
    assert da_plus.danish == "plus"

    da_not_req = label_posting(
        "Softwareudvikler",
        "Vi søger en udvikler til vores team i Aarhus. Dansk er ikke et krav i denne stilling.",
    )
    assert da_not_req.ad_language == "da"
    assert da_not_req.danish == "not required"


def test_contract_trap_5_manufacturing_quality_engineer_non_it() -> None:
    mfg = label_posting(
        "Quality Engineer, Aerostructures",
        "Ensure manufacturing quality, supplier audits, and ISO 9001 compliance.",
    )
    assert mfg.role_family == "non-IT"

    sw_qa = label_posting(
        "Software Quality Engineer",
        "Build automated end-to-end test suites in Python and Playwright.",
    )
    assert sw_qa.role_family == "test"


def test_graduate_level_and_no_text_and_unsolicited() -> None:
    grad = label_posting(
        "IT Graduate Programme",
        "Join our 2-year rotational graduate programme in Copenhagen.",
    )
    assert grad.level == "graduate"
    assert grad.role_family != "non-IT" or grad.level == "graduate"

    no_text = label_posting(
        "Senior Embedded Engineer",
        None,
        feed_work_mode="hybrid",
        feed_work_mode_source="feed",
    )
    assert no_text.ad_language == "no text"
    assert no_text.danish == "no text"
    assert no_text.security_clearance == "no text"
    assert no_text.work_mode == "hybrid"
    assert no_text.work_mode_source == "feed"
    assert no_text.role_family == "embedded"
    assert no_text.level == "senior"

    unsol = label_posting("Uopfordret ansøgning", None)
    assert unsol.is_unsolicited is True
    assert unsol.level == "n/a"
    assert LABELS_VERSION == "labels-v1.3.0"


def test_round4_a2_and_a3_general_rules() -> None:
    # A2: test development / QA + application / tester -> test
    assert label_posting("Student Assistant, Test Development, GN Hearing", None).role_family == "test"
    assert (
        label_posting("Student Assistant, Quality Assurance - Golf Application", None).role_family
        == "test"
    )
    assert (
        label_posting("Student assistant, Quality Assurance - Golf tester", None).role_family
        == "test"
    )
    # Manufacturing quality stays non-IT
    assert label_posting("Quality Engineer, APQP & Product Quality", None).role_family == "non-IT"

    # A2: standalone IT / Digital, IT -> other IT
    assert label_posting("IT Finance & Analytics Graduate", None).role_family == "other IT"
    assert label_posting("N Digital, IT & Projects, NCE Vestas Graduate Programme", None).role_family == "other IT"

    # A2: system(s) architect / defense systems -> cyber-physical, business systems -> other IT
    assert label_posting("System Architect", None).role_family == "cyber-physical"
    assert label_posting("Technical Defense Systems Lead", None).role_family == "cyber-physical"
    assert label_posting("Finance Systems Engineer", None).role_family == "other IT"

    # A3: Lead as first word or last word -> lead
    assert label_posting("Lead Data Engineer AI & Databricks 1175", None).level == "lead"
    assert label_posting("Lead Back End Developer 6000", None).level == "lead"
    assert label_posting("Lead System Engineer, Self-Protection Systems", None).level == "lead"
    assert label_posting("Technical Defense Systems Lead", None).level == "lead"

    # B2: Graduate before associate (including compounds like Graduateprogram)
    assert label_posting("Graduateprogram: Associate, Strategic Finance", None).level == "graduate"

    # A3: "nyuddannet" in text does NOT trigger graduate
    assert (
        label_posting(
            "Eltekniker til radarproduktion",
            "Vi tilbyder grundig oplæring, så nyuddannede er også velkomne.",
        ).level
        == "mid"
    )


def test_round6_d_nato_eu_residence_clearance() -> None:
    assert (
        label_posting(
            "Systems Engineer",
            "You have resided in a NATO and/or EU country for the past seven years.",
        ).security_clearance
        == "yes"
    )
    assert (
        label_posting(
            "Software Developer",
            "Applicants must have stayed within NATO/EU/MISWG countries for the last 7 years.",
        ).security_clearance
        == "yes"
    )
    assert (
        label_posting(
            "Backend Udvikler",
            "Det er et krav, at du har opholdt dig i NATO/EU/MISWG i de sidste 7 år.",
        ).security_clearance
        == "yes"
    )
    assert (
        label_posting(
            "Cloud Engineer",
            "We serve customers across NATO and EU countries with 7 years of cloud experience.",
        ).security_clearance
        == "no"
    )


def test_round7_degree_contract_rules() -> None:
    assert label_posting("Software Engineer", None).degree == "no text"
    assert (
        label_posting(
            "Backend Engineer",
            "Join our engineering team to build APIs. A degree in computer science is an advantage.",
        ).degree
        == "not mentioned"
    )
    assert (
        label_posting(
            "Systems Developer",
            "You hold a BSc or MSc in Computer Science or Software Engineering, or equivalent.",
        ).degree
        == "computer science"
    )
    assert (
        label_posting(
            "Hardware Engineer",
            "Requirements: Bachelor's degree in Computer Engineering or Electrical Engineering.",
        ).degree
        == "computer science + engineering"
    )
    assert (
        label_posting(
            "Måletekniker",
            "Din uddannelse er ikke afgørende, så længe du har en teknisk forståelse.",
        ).degree
        == "not mentioned"
    )
