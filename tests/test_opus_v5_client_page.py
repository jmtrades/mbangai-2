"""Opus master fix v5, P0-4: a complete one-message client brief builds the page. Offline."""
import json

import pytest
from operator_ai import llm, site_ask as S
from operator_ai import member_context
from tests import test_site_offer_details_t936u as base
from tests.test_site_offer_details_t936u import PLACEHOLDER, _no_leftover_turns, _site_copy  # noqa: F401

PEAK = "Build a clean opt-in + booking funnel page for my client Peak Physio (a London sports physiotherapy clinic offering a \u00a395 injury assessment)."
DENTAL = "build a landing page for my client Acme Dental (implants from \u00a32,500)"
LEGAL = "make an opt-in page for my client, Bright Legal, a wills and probate firm"
MINE = {"business_name": "Owner Growth Agency", "offer": "Appointment Setting Accelerator", "avatar": "agency founders", "result": "20 booked calls a month"}


def _setup(tmp_path, monkeypatch, paying, prof):
    real = member_context.profile   # the saved profile is MINE; the real reader decides whose facts a build sees
    out = base._setup(tmp_path, monkeypatch, paying, prof)
    monkeypatch.setattr(member_context, "profile", real)
    monkeypatch.setattr(member_context, "_own_profile", lambda *a, **k: dict(prof))
    return out


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda *a, **k: False); monkeypatch.setattr(llm, "_proxied", lambda *a, **k: False)


@pytest.mark.parametrize("ask,name,offer,price", [
    (PEAK, "Peak Physio", "\u00a395 injury assessment", "\u00a395"), (DENTAL, "Acme Dental", "implants from \u00a32,500", "\u00a32,500"),
    (LEGAL, "Bright Legal", "wills and probate services", None),
    ("Landing page for my customer Nova Skin (free skin consultation for women over 40)", "Nova Skin", "free skin consultation", None),
    ("Client: Hill Yoga. Build a landing page for their beginner classes", "Hill Yoga", "beginner classes", None)])
def test_the_brief_is_read(ask, name, offer, price):
    f = S.facts(ask)
    assert f["business_name"] == name and f["offer"] == offer and f.get("price") == price and S.for_client(ask)


@pytest.mark.parametrize("paying", [True, False])
@pytest.mark.parametrize("ask,name,offer", [(PEAK, "Peak Physio", "\u00a395 injury assessment"), (DENTAL, "Acme Dental", "implants from \u00a32,500"),
                                            (LEGAL, "Bright Legal", "wills and probate")])
def test_a_client_page_builds_from_the_brief_alone(tmp_path, monkeypatch, paying, ask, name, offer):
    U, threads, turn = _setup(tmp_path, monkeypatch, paying, MINE)
    tid = threads.create(U, "client page")
    t = turn(tid, ask)
    assert "tell me in one message" not in t
    if paying:
        assert name in t and "credits" in t
        t = turn(tid, "yes")
    meta = _site_copy(tmp_path, t); blob = json.dumps(meta["copy"], ensure_ascii=False) + meta["title"]
    assert meta["brand"] == name and offer in blob
    assert not PLACEHOLDER.search(blob)
    for mine in MINE.values(): assert mine.lower() not in blob.lower(), mine
    if "opt-in" in ask: assert "optin" in meta["pages"]
    if ask == PEAK:
        assert "sales calls" not in blob and "enquiries" not in blob.lower()   # the clinic's own offer, not an appointment-setting service
        assert "What would you like help with?" in meta["copy"]["questions"] and "Is the \u00a395 injury assessment right for you?" in blob


def test_a_bare_ask_still_asks(tmp_path, monkeypatch):
    U, threads, turn = _setup(tmp_path, monkeypatch, True, {})
    assert "tell me in one message" in turn(threads.create(U, "bare"), "build me a landing page")
    U, threads, turn = _setup(tmp_path, monkeypatch, True, MINE)   # a client with no name: the member's own offer is not theirs
    assert "tell me in one message" in turn(threads.create(U, "bare client"), "build a landing page for my client")


def test_the_brief_can_be_earlier_in_the_chat(tmp_path, monkeypatch):
    U, threads, turn = _setup(tmp_path, monkeypatch, True, MINE)
    tid = threads.create(U, "earlier"); turn(tid, PEAK)
    t = turn(tid, "build a landing page for my client")
    assert "Peak Physio" in t and "Owner Growth" not in t


def test_own_business_still_uses_the_profile():
    assert S.merged(MINE, "build me a landing page")["offer"] == MINE["offer"]
    assert S.merged(MINE, "build a landing page for Acme Fitness") == {**MINE, "business_name": "Acme Fitness"}
    assert S.merged(MINE, "Build a landing page to get more clients") == MINE
