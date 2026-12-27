"""An ecommerce brief must survive a stale profile, an incorrect model and a delayed render."""

import json

import pytest

from operator_ai import (
    agent,
    creative_director,
    creative_jobs,
    full_build,
    llm,
    mbang,
    member_context,
    member_method,
    offer_scope,
    workers,
)
from operator_ai.turn_evidence import Evidence
from tests.audit596_kit import client, model, turn
from tests.test_f145b_ad_set_confirm import Turn

OLD = {
    "offer": "Fitness coaching for busy dads",
    "avatar": "gym owners",
    "funnel": "Book a call",
    "proof": "Old story",
    "result": "Get fit",
    "mechanism": "Personal trainers",
}
ASK = "Make an ad for my ecom offer selling handmade mugs for remote workers"
USER = {"username": "DEMO", "role": "student"}


@pytest.fixture
def stale(monkeypatch):
    monkeypatch.setattr(workers, "get_profile", lambda u: {"data": dict(OLD)})
    monkeypatch.setattr(llm, "available", lambda: False)
    monkeypatch.setattr(llm, "_proxied", lambda: False)


@pytest.mark.parametrize(
    "channel",
    ["ecom", "e-com", "ecommerce", "E-Commerce", "Shopify", "DTC", "online store"],
)
def test_unknown_product_does_not_inherit_profile(channel):
    brief = offer_scope.resolve(
        f"Give me stuff for my {channel} offer", saved=lambda: OLD
    )
    assert brief and not brief.get("offer")
    assert (
        offer_scope.resolve("Handmade mugs for remote workers", brief)["offer"]
        == "Handmade mugs"
    )
    assert not offer_scope.resolve("How much did my ads cost?", brief)
    assert not offer_scope.resolve("Cancel", brief)


@pytest.mark.parametrize(
    "message",
    [
        "Write an ad for a fitness coach",
        "An ad for ecom coaching",
        "Make an ad for consultants helping ecom stores",
        "Write me a gym ad, not an ecom ad",
        "What is an ecom offer?",
        "Check my ecommerce ad spend",
    ],
)
def test_no_store_override_on_other_tasks(message):
    assert not offer_scope.resolve(message)


def test_store_profile_and_fitness_goods_are_allowed():
    profile = {"niche": "Shopify", "offer": "Fitness watches", "avatar": "runners"}
    scope = offer_scope.resolve("Make an ad for my ecom store", saved=lambda: profile)
    assert scope["offer"] == profile["offer"]
    assert not offer_scope.conflicts("Fitness watches for runners", scope)
    assert offer_scope.conflicts("Book a call with our fitness coach", scope)
    assert not offer_scope.resolve("Switch back to fitness coaching", scope)
    assert offer_scope.resolve("Make a video ad for it", scope) == scope


def test_fallback_does_not_change_product(stale):
    brief, generated = agent._creative_brief("image", ASK, USER)
    assert not generated
    assert "handmade mugs" in brief["prompt"] and brief["headline"] == "handmade mugs"
    assert brief["cta"] == "Shop now"
    assert "fitness" not in str(brief).lower()
    assert agent._creative_brief("image", "Give me stuff for my ecom offer", USER)[0][
        "needs_product"
    ]


def test_stale_model_response_is_refused_before_a_render(stale, monkeypatch):
    calls = []

    def wrong(guidance, system, prompt, **options):
        calls.append(prompt)
        return {
            "prompt": "A fitness coach leads a live class for dads in the gym",
            "cta": "Book a call",
        }, {}

    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(member_method, "writer_notes", lambda *a: [])
    monkeypatch.setattr(member_method, "writer_chat", wrong)
    scope = offer_scope.resolve(ASK)
    with offer_scope.bound(scope):
        assert "Old story" not in mbang._context(USER["username"])
        assert "gym" not in str(member_context.get(USER, "ad"))
        for kind in ("image", "video"):
            brief, generated = agent._creative_brief(kind, ASK, USER)
            assert not generated and "fitness" not in str(brief).lower()
            assert (
                brief.get("unavailable")
                if kind == "video"
                else brief["headline"] == scope["offer"]
            )
        assert len(calls) == 2 and all(
            "handmade mugs" in c and "gym" not in c for c in calls
        )
        proof = Evidence(1)
        assert (
            "fitness" not in proof.check("Try our fitness coaching for dads.").lower()
        )
        assert proof.check("Try the handmade mugs.") == "Try the handmade mugs."
        with pytest.raises(creative_jobs.NeedBrief):
            creative_jobs.start(
                "image", "1:1", "A fitness coach", user="DEMO", defer=True, inhouse=True
            )
    assert member_context.profile(USER)["offer"] == OLD["offer"]


def test_confirmed_set_uses_its_own_product_through_worker_restart(stale, monkeypatch):
    scope = offer_scope.resolve(ASK)
    monkeypatch.setattr(
        mbang,
        "deliverable",
        lambda did: {"meta": {"product_brief": scope, "ad_package": {"dir": "demo"}}},
    )
    monkeypatch.setattr(
        full_build,
        "ad_package",
        lambda key: [
            dict(
                headline="Handmade mugs",
                hook="A closer look",
                aspect="4:5",
                angle="Craft",
            )
        ],
    )
    monkeypatch.setattr(agent, "_hf_route", lambda user: (False, False, "offline"))
    monkeypatch.setattr(agent, "_watch_creative", lambda *a: None)
    monkeypatch.setattr(creative_jobs, "run_inhouse", lambda *a: None)
    monkeypatch.setattr(creative_director, "_principles", lambda *a: [])
    t = Turn()
    agent._render_ad_set(
        t, "s1", "demo", USER, confirmed=True, stills={"count": 1, "aspect": "4:5"}
    )
    assert offer_scope.CURRENT.get() is None
    card = next(c for c in t.cards if c["kind"] == "creative")
    job = json.loads(json.dumps(creative_jobs._view()[card["job"]["id"]]))
    assert job["product_brief"] == scope
    assert "product_brief" not in card["job"]
    cp = creative_jobs._copy_for(job)
    direction = creative_director.direct(job)
    assert cp["offer"] == direction["offer"] == scope["offer"]
    assert cp["cta"] == "Shop now"
    for item in (cp, direction, job["brief"]):
        assert not any(
            word in str(item).lower()
            for word in ("fitness", "gym owner", "book a call", "coaching")
        )


def test_signed_in_member_switch_preserves_original_profile_and_asks_first(
    stale, monkeypatch
):
    model(monkeypatch, reply="Get started with our fitness coaching for busy dads.")

    def refuse(*args, **kwargs):
        pytest.fail("No auto-render on an unspecified product")

    monkeypatch.setattr(creative_jobs, "start", refuse)
    c = client("student")
    try:
        tid, _ = turn(c, "I am a fitness coach for busy dads.")
        _, msg = turn(c, "Give me stuff for an ecom offer", tid)
        assert msg["meta"]["status"] == "done"
        assert "product" in msg["text"].lower() and "?" in msg["text"]
        assert not msg["meta"]["deliverables"] and not msg["meta"]["product_brief"].get(
            "offer"
        )
        assert "fitness" not in msg["text"].lower()
        _, answer = turn(c, "Handmade mugs for remote workers", tid)
        assert answer["meta"]["status"] == "done"
        assert "handmade mugs" in answer["text"].lower()
        assert "shop now" in answer["text"].lower()
        assert not any(s in answer["text"].lower() for s in ("fitness", "gym", "coach"))
        assert not answer["meta"]["deliverables"]
        assert answer["meta"]["product_brief"]["avatar"] == "remote workers"
    finally:
        c.__exit__(None, None, None)


def test_scoped_product_copy_uses_writer_and_checks_results(monkeypatch, stale):
    scope = offer_scope.resolve(ASK)
    seen = []

    def writer(notes, system, request, **options):
        seen.append(request)
        return {
            "hooks": [
                "Meet the mug on your desk",
                "Coffee break?",
                "Look at the handle",
            ],
            "copy": "Handmade mugs for your workday.",
        }, {}

    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(member_method, "writer_notes", lambda *a: ())
    monkeypatch.setattr(member_method, "writer_chat", writer)
    text = offer_scope.draft(scope)
    assert "Coffee break?" in text and "Handmade mugs" in text and "Shop now" in text
    assert "handmade mugs" in seen[0] and "gym" not in seen[0]
    assert offer_scope.CURRENT.get() is None


def test_mismatched_package_never_starts_or_spends(stale, monkeypatch):
    scope = offer_scope.resolve(ASK)
    monkeypatch.setattr(
        mbang,
        "deliverable",
        lambda did: {"meta": {"product_brief": scope, "ad_package": {"dir": "demo"}}},
    )
    monkeypatch.setattr(
        full_build,
        "ad_package",
        lambda key: [dict(headline="Join the gym", angle="Fitness coaching")],
    )
    monkeypatch.setattr(
        creative_jobs, "start", lambda *a, **kw: pytest.fail("rendered stale offer")
    )
    t = Turn()
    assert agent._render_ad_set(t, "s", "demo", USER, confirmed=True) == 0
    assert not t.cards and t.steps[-1]["status"] == "blocked"


def test_mismatched_saved_client_cannot_take_another_clients_brief(monkeypatch):
    meta = {"built_for_client": "original", "product_brief": offer_scope.resolve(ASK)}
    monkeypatch.setattr(mbang, "deliverable", lambda did: {"meta": meta})
    token = member_context.FOR_CLIENT.set("other")
    try:
        with pytest.raises(agent.AdSetUndeliverable):
            agent._render_ad_set(Turn(), "s", "demo", USER, confirmed=True)
    finally:
        member_context.FOR_CLIENT.reset(token)


@pytest.mark.parametrize(
    "new_request",
    ["My CRM is down", "I need a refund", "Check my leads", "Send an email"],
)
def test_new_tasks_cannot_be_taken_as_product_names(new_request):
    assert (
        offer_scope.resolve(
            new_request, offer_scope.resolve("Give me stuff for an ecom offer")
        )
        is None
    )


def test_same_adjective_does_not_justify_an_unrelated_product():
    scope = offer_scope.resolve(ASK)
    assert offer_scope.names_product("A handmade mug in use", scope)
    assert not offer_scope.names_product("An assortment of handmade candles", scope)
