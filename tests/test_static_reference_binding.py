"""Synthetic ad attribution checks. All public reads replaced with fixed DEMO pages."""

import re

import pytest
from operator_ai import static_review as sr


def source(monkeypatch, text):
    def fake_search(*a, **kw):
        return [dict(title="DEMO Cedar Cove", url="https://example.org/demo")]

    def fake_fetch(*a, **kw):
        return dict(title="DEMO Cedar Cove", text=text, status=200)

    monkeypatch.setattr(sr.web, "search", fake_search)
    monkeypatch.setattr(sr.web, "fetch", fake_fetch)
    return sr._source("Cedar Cove", re.compile(r"\bagency\b", re.I))


@pytest.mark.parametrize(
    "text",
    [
        "Cedar Cove agency overview.\nWillow Vale agency\nAd copy: Get the orchard guide",
        "Cedar Cove agency compares Willow Vale. Ad headline: Get the orchard guide",
        "Cedar Cove agency\n\nAnother advertiser\nPrimary text: Get the orchard guide",
        "Cedar Cove ad copy: Buy the surfboard\nWillow Vale agency",
        "Cedar Cove agency. Ad copy: Cedar shop ad. Willow Vale. Ad copy: Unrelated headline",
    ],
)
def test_unrelated_label_cannot_be_attributed(monkeypatch, text):
    assert source(monkeypatch, text) is None


@pytest.mark.parametrize(
    "text",
    [
        "Cedar Cove agency. Ad copy: Book the guided tour",
        "Cedar Cove Agency\nAd headline: Book the guided tour",
        "Cedar Cove agency — Primary text: Book the guided tour\nWillow Vale agency",
        "Willow Vale agency. Ad copy: Do something else\nCedar Cove agency. Ad copy: Book the guided tour",
    ],
)
def test_matching_label_stays_available(monkeypatch, text):
    assert source(monkeypatch, text)["copy"] == "Book the guided tour"


def test_wrong_name_cannot_leak_through_comparison_field():
    data = dict(
        reviews=[
            dict(
                image=1,
                detail="Green mug",
                verdict="Test the headline.",
                change="Lead with the shape.",
            )
        ],
        comparisons=[
            dict(
                image=1,
                reference=1,
                phrase="guided tour",
                contrast="Willow Vale promotes a guided tour.",
            )
        ],
    )
    refs = [
        dict(
            name="Cedar Cove",
            copy="Book the guided tour",
            url="https://example.org/demo",
        )
    ]
    reviews, contrasts = sr._compose(
        data, {1: "Green mug"}, refs, ["Cedar Cove", "Willow Vale"]
    )
    assert reviews
    assert not contrasts


def test_single_reference_without_industry_hint(monkeypatch):
    source(monkeypatch, "Cedar Cove Agency. Ad headline: Book the guided tour")
    assert sr._source("Cedar Cove", None)["copy"] == "Book the guided tour"


def test_valid_anonymous_contrast_is_kept():
    row = dict(
        image=1,
        detail="Green mug",
        verdict="Test the headline.",
        change="Lead with the shape.",
    )
    comparison = dict(
        image=1,
        reference=1,
        phrase="guided tour",
        contrast="The other headline offers a tour.",
    )
    refs = [
        dict(
            name="Cedar Cove",
            copy="Book the guided tour",
            url="https://example.org/demo",
        )
    ]
    reviews, contrasts = sr._compose(
        dict(reviews=[row], comparisons=[comparison]),
        {1: "Green mug"},
        refs,
        ["Cedar Cove", "Willow Vale"],
    )
    assert reviews and "Cedar Cove" in contrasts and "Willow Vale" not in contrasts
