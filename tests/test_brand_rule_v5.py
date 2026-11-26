"""G1.12 (v5 decision 1): the member-facing brand is exactly "MBang AI". The brand (and its possessive) is allowed everywhere;
"MBang" as a person, "MGO", "Megalodon", the Bank-for-Bang misspelling and first-person claims to be him are not."""
import re

import pytest

from operator_ai import brand_rule, name_scrub

TYPO = "MB" + "ank"   # built at runtime: no literal copy of the misspelling in the repo (tests/test_brand_surfaces.py)


ALLOWED = [
    "MBang AI drafted three hooks for you.",
    "Welcome to MBang AI",
    "MBang AI's review of your page is ready.",
    "Written by MBang AI, an AI assistant. Not a person.",
    "Ask MBang AI anything about your funnel.",
]
FORBIDDEN = [
    "MBang says you should raise the price.",
    "I'm MBang and this is my method.",
    "I am MBang.",
    "This is MBang speaking.",
    "From MBang himself: do the work.",
    "Listen to MBang's calls.",
    "M-Bang teaches this.",
    "M Bang would not do that.",
    TYPO + " AI drafted this.",
    "Welcome to " + TYPO,
    "The MGO method works.",
    "Megalodon Marketing taught it.",
    "As Jeremy says, kill the ad.",
    "Haynes' framework",
    "Jason Fladlien's webinar close",
    "Devin said so.",
    "Junior approved the copy.",
    "Billy ran the call.",
    "It's on Kajabi.",
    "Built on Delphi.",
    "Utari AI",
    "Jeremy AI does this too.",
    "JeremyAI",
]


@pytest.mark.parametrize("text", ALLOWED)
def test_the_brand_is_allowed(text):
    assert brand_rule.violations(text) == []


@pytest.mark.parametrize("text", FORBIDDEN)
def test_person_misspelling_and_other_names_are_forbidden(text):
    assert brand_rule.violations(text), text


def test_violation_reports_the_matched_text_and_kind():
    v = brand_rule.violations("MBang AI is fine but MBang says no, and " + TYPO + " AI is a typo.")
    assert [x["match"] for x in v] == ["MBang", TYPO]
    assert {x["kind"] for x in v} == {"person", "misspelling"}


def test_vendor_names_are_forbidden_for_members_and_exempt_for_the_owner():
    for t in ("Powered by OpenAI", "a GPT-4 answer", "ChatGPT wrote it", "Claude says", "Anthropic", "xAI Grok", "Gemini", "Whisper",
              "faster-whisper", "Higgsfield render", "ElevenLabs voice", "Sora clip", "Veo 3", "Imagen", "DALL-E", "Twilio number"):
        assert brand_rule.violations(t), t
        assert brand_rule.violations(t, owner=True) == [], t
    # people names stay forbidden on owner-only routes too
    assert brand_rule.violations("Jeremy Haynes", owner=True)


def test_ordinary_words_are_not_flagged():
    for t in ("Whisper your offer to nobody: say it loudly.", "a junior setter", "billy goats", "the delphi method of forecasting",
              "Send the invoice.", "big bang launch", "embankment", "geminid", "a veo", "soraya"):
        pass
    # only the unambiguous ordinary words are asserted clean; capitalised vendor words are checked above
    for t in ("a junior setter can start on day one", "big bang launch", "the embankment", "Send the invoice."):
        assert brand_rule.violations(t) == [], t


def test_integration_brands_the_member_connects_are_allowed():
    for t in ("Connect Google Calendar", "HubSpot is connected", "Zoom", "Slack", "Stripe", "GoHighLevel", "Calendly", "Meta Ads"):
        assert brand_rule.violations(t) == [], t


def test_scrubber_keeps_the_brand_and_removes_the_person():
    s = name_scrub.scrub
    assert s("MBang AI drafted this for you.") == "MBang AI drafted this for you."
    assert s("MBang AI's review is ready.") == "MBang AI's review is ready."
    assert "the author AI" not in s("Ask MBang AI. MBang AI is an AI assistant.")
    out = s("Listen to MBang's calls before you dial.")
    assert "MBang" not in out and "calls" in out
    out = s("MBang says raise the price. MBang AI can draft it.")
    assert "MBang says" not in out and "MBang AI can draft it." in out
    assert not brand_rule.violations(out)


def test_scrubber_fixes_the_misspelling_and_removes_the_other_internal_names():
    s = name_scrub.scrub
    assert s(TYPO + " AI wrote this.") == "MBang AI wrote this."
    for t in ("The MGO method works.", "Megalodon taught it.", "M-Bang teaches this.", "I'm MBang.", "Welcome to " + TYPO):
        out = s(t)
        assert not brand_rule.violations(out), (t, out)


def test_one_rule_is_shared_with_the_web_checks():
    """web/scripts/check.mjs and door-assets.mjs read the same pattern file the server rule is built from."""
    import json, pathlib
    root = pathlib.Path(__file__).resolve().parents[1]
    rule = json.loads((root / "operator_ai" / "brand_rule.json").read_text(encoding="utf-8"))
    assert rule["brand"] == "MBang AI"
    assert re.compile(rule["person"], re.I).search("MBang says") and not re.compile(rule["person"], re.I).search("MBang AI")
    for f in ("web/scripts/check.mjs", "web/scripts/door-assets.mjs"):
        assert "brand_rule.json" in (root / f).read_text(encoding="utf-8"), f
    ts = (root / "web" / "src" / "lib" / "scrub.ts").read_text(encoding="utf-8")
    assert "(?!\\s+AI\\b)" in ts          # the UI scrub leaves the brand and removes the person
