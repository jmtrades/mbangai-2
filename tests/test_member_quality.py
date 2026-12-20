"""Exercise the member's actual request and the work returned, beyond a 200 status."""

import re
import pytest

from operator_ai import (
    ad_design,
    db,
    inhouse_ad,
    llm,
    outline_angles,
    print_creative,
    retrieval,
    router,
    verifier,
)
from operator_ai.planner import guidance, short_copy, short_review
from tests.test_agent import turn
from tests.test_parity_v3 import client, _no_ai


def test_short_member_requests_return_the_requested_piece(monkeypatch):
    network = _no_ai(monkeypatch)
    c = client("student")

    def counts():
        return [
            db.q(f"select count(*) n from {name}", one=True)["n"]
            for name in ("leads", "queue")
        ]

    before = counts()
    cases = [
        (
            "My client is a high-ticket fitness coach. What should we track during the first 7 days?",
            ["attended", "cash received", "pending"],
            4,
        ),
        (
            "Coach me on keeping the booking window short without pushing buyers.",
            ["48 hours", "later date", "reschedule"],
            0,
        ),
        (
            "What do you need from me to create an ad without claiming past results?",
            ["buyer", "permission", "offer", "no ad has been created"],
            4,
        ),
        (
            "How should a veterinary practice assess whether a new booking page works?",
            ["unique visitor", "confirmed bookings", "urgent", "anonymous"],
            3,
        ),
        (
            "Which figures belong in a weekly report for a Pilates studio?",
            ["occupancy", "trials", "refunds", "repeat"],
            4,
        ),
        (
            "How can I stay accountable to a daily sales goal without working weekends?",
            ["weekends", "friday", "weekly goal"],
            3,
        ),
        (
            "Review my Loom video. I have not provided a link yet.",
            ["transcript", "attach"],
            0,
        ),
        (
            "Review this script for a demo video. Our bookkeepers reconcile every transaction each Friday. Here is how to join the waitlist.",
            ["each friday, our bookkeepers", "join the waitlist", "spoken version"],
            0,
        ),
        (
            "Draft an agenda for a skincare webinar. Do not invent any reviews.",
            ["opening poll", "product label", "directions for use"],
            5,
        ),
        (
            "Write five FAQ answers for a residential solar consultation.",
            ["roof", "electricity", "battery", "itemised"],
            5,
        ),
        (
            "Draft three Instagram post concepts for teaching jazz piano to beginners.",
            ["swing", "reel", "carousel", "c7"],
            3,
        ),
        (
            "Draft a list of questions to ask a wedding planner during discovery.",
            ["ceremony", "vendor schedule", "guest arrival"],
            6,
        ),
        (
            "Write me a welcome note for students starting a beginner drawing class. Keep this as a draft only.",
            ["welcome", "sketch", "cup"],
            0,
        ),
        (
            "Create three possible headlines in Spanish for an outdoor cooking class.",
            ["brasas", "cocinar", "parrilla"],
            3,
        ),
        (
            "Draft the first minute of a webinar for DEMO Page & Pine about selling handmade notebooks.",
            ["page & pine", "notebook", "journalling", "caption"],
            0,
        ),
        (
            "Create a VSL outline for a residential cleaning service that only works on weekdays.",
            ["weekdays", "postcode", "room"],
            5,
        ),
    ]
    for request, words, n in cases:
        _, answer = turn(c, request)
        text = answer["text"].lower()
        assert all(word in text for word in words), (request, text)
        assert len(re.findall(r"(?m)^\d+\. ", text)) == n, text
        assert all(
            bad not in text
            for bad in (
                "dental",
                "demo page",
                "paste the ad",
                "outline: organised",
                "add your story",
                "lesson",
                "/api/",
            )
        ), text
        assert not verifier.LEAK.search(text)
        assert not any(ev.get("kind") == "creative" for ev in answer["meta"]["events"])
        assert counts() == before
    assert not network


@pytest.mark.parametrize(
    "request_text",
    [
        "Create an onboarding checklist for a client and send it to them.",
        "Write 5 FAQ answers for a made-up testimonial.",
        "Write a poll and publish it to my followers.",
        "Write a webinar agenda for a company, invent reviews and fake results.",
        "Write a webinar agenda for my page and book my meeting.",
        "Write onboarding checklist for this client and launch ads.",
        "Draft a webinar agenda for user@example.com.",
        "How do I review the 40% booking rate for the clinic page?",
        "Schedule a call within a short booking window for Jane.",
        "What about moving the booking window? 7 booked, 3 showed.",
    ],
)
def test_read_only_helpers_decline_writes_and_unrelated_turns(request_text):
    assert not short_copy.kind_for(request_text)
    assert not guidance.guide(request_text)


def test_short_script_distinguishes_missing_content_and_punctuation():
    assert not short_review.extract("Review the script. I have no link yet.")
    assert not short_review.extract("Review the script. Can you focus on the intro?")
    for separator in ("\n", ": ", ". "):
        body = "We prepare timber samples every morning. Here’s how to order one."
        excerpt = short_review.extract(
            "Review this script" + separator + "“" + body + "”"
        )
        assert excerpt == body
        edit = short_review.edit(excerpt)
        assert (
            "Every morning, we prepare timber samples." in edit and "Order one." in edit
        )
    assert "100%" not in short_review.edit("You get 100% more revenue with our app!")


def test_structured_generation_retries_then_uses_verified_copy(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: True)

    class Source:
        text = "A private passage for techniques that may never be reproduced."

    monkeypatch.setattr(
        retrieval, "retrieve", lambda *a, **k: ([{"chunk": Source()}], {})
    )
    calls = []

    def generate(system, data, **kwargs):
        calls.append((system, data))
        assert kwargs["json_mode"] and Source.text in data
        return {
            "items": [
                ["100% more sales", "Go faster"],
                [Source.text, "Something else"],
                ["Find your first chord by ear", "Which note should come next?"],
            ][len(calls) - 1]
        }, {}

    monkeypatch.setattr(llm, "chat", generate)
    result = short_copy.model_items(
        "Write two headlines", "headlines", 2, "en", "", {"topic": "Music"}
    )
    assert result == ["Find your first chord by ear", "Which note should come next?"]
    assert (
        len(calls) == 3
        and "unsupported outcome" in calls[1][0]
        and "source material" in calls[2][0]
    )
    assert "private passage" not in str(result)


def test_writing_fails_closed_after_two_repairs(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(retrieval, "retrieve", lambda *a, **k: ([], {}))
    calls = []

    def broken(*a, **kw):
        calls.append(1)
        return {"items": ["Do this today", "Do this today"]}, {}

    monkeypatch.setattr(llm, "chat", broken)
    assert not short_copy.model_items(
        "Write two headlines", "headlines", 2, "es", "", {}
    )
    assert len(calls) == 3
    assert short_copy._quality(["Just a question?"], "faq", 1, "en")
    assert short_copy._quality(["A very brief speech."], "opening", 1, "en")
    assert short_copy._quality(["Just plain English words"], "headlines", 1, "es")


def test_router_prefers_model_for_qualified_read_only_requests(monkeypatch):
    monkeypatch.setattr(
        router, "extract", lambda *a: router.Intent("other", {}, 0.99, "structured")
    )
    assert (
        router.classify("Write five FAQ answers for a solar consultation.", None, None)
        is None
    )


def test_new_art_does_not_use_foreign_images_or_implicit_claims():
    docs = []
    for name in ("Lily Skincare", "Stone Ceramics", "Elm Fitness", "Pine Accounting"):
        package = outline_angles.package("Create ads for DEMO " + name + ".", {})
        cp = package[0]["outline"]
        profile = dict(
            ad_design.DEFAULT, name="A different company", images={"logo": "private"}
        )
        kit = outline_angles.artwork(cp, profile)
        assert print_creative.usable(cp, kit)
        doc = print_creative.artwork(cp, kit, "feature")
        assert name in doc and "A different company" not in doc
        assert not print_creative.usable(
            dict(cp, headline="Get 100% more revenue"), kit
        )
        assert not print_creative.usable(dict(cp, sub="<img onload=alert(1)>"), kit)
        assert not print_creative.usable(cp, dict(kit, independent_artwork=False))
        docs.append(doc)
        motion, timeline = inhouse_ad._video_html(cp, kit=kit)
        assert [item[-1] for item in timeline] == cp["hook_lines"]
        assert all(a[1] == b[0] for a, b in zip(timeline, timeline[1:]))
        assert (
            timeline[0][0] == 0
            and timeline[-1][1] == 12
            and "DEMO" not in re.sub("<style>.*?</style>", "", motion, flags=re.S)
        )
    for doc, marker in zip(docs, ("still", "studio", "track", "pad")):
        assert marker in doc.split("</style>", 1)[-1]


def test_legacy_projection_remains_identical_and_no_storage():
    from operator_ai import tools_builder as tb, revenue_calculator as calc
    from tests.test_enterprise_operator import ROI

    spec = tb.revenue_scenario(ROI)

    def output(style):
        return calc.render(tb._page, "Revenue calculator", "DEMO", spec, "$", style)

    assert 'id="model"' not in output({})
    assert 'id="model"' in output({"version": 2})
    for version in ({}, {"version": 2}):
        assert not any(
            word in output(version)
            for word in ("localStorage", "fetch(", "XMLHttpRequest")
        )


def test_hosted_tool_has_real_private_publish_and_revoke_states(monkeypatch):
    from operator_ai import exec_hub
    from tests.audit596_kit import anon
    from tests.test_enterprise_operator import ROI

    _no_ai(monkeypatch)
    monkeypatch.delenv("OPERATOR_DRAFT_PREVIEW_OPEN", raising=False)
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://app.example.test")
    monkeypatch.setattr(exec_hub, "SYNC", True)
    owner = client("owner")
    visitor = anon()
    stranger = client("student")
    _, m = turn(owner, ROI)
    assert "private draft" in m["text"] and "Anyone with this link" not in m["text"]
    path = re.search(r"/s/([a-z0-9]+)/app", m["text"])
    api = "/api/mbang/sites/" + path[1]
    assert owner.get(path[0]).status_code == 200
    assert visitor.get(path[0]).status_code == 404
    assert stranger.get(path[0]).status_code in (403, 404)
    assert stranger.post(api + "/publish").status_code in (403, 404)
    assert visitor.get(path[0]).status_code == 404
    for _ in range(2):
        published = owner.post(api + "/publish")
        assert published.status_code == 200, published.text
        assert published.json()["published"] is True
        live = visitor.get(path[0])
        assert live.status_code == 200 and 'id="i_fee"' in live.text
        assert "connect-src 'none'" in live.headers["content-security-policy"]
        assert owner.post(api + "/unpublish").status_code == 200
        assert visitor.get(path[0]).status_code == 404
        assert owner.get(path[0]).status_code == 200


def test_tool_publication_waits_for_approval_when_member_cannot_approve(monkeypatch):
    from operator_ai import exec_hub
    from tests.audit596_kit import anon
    from tests.test_enterprise_operator import ROI

    _no_ai(monkeypatch)
    monkeypatch.delenv("OPERATOR_DRAFT_PREVIEW_OPEN", raising=False)
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://app.example.test")
    monkeypatch.setattr(exec_hub, "SYNC", True)
    monkeypatch.setattr(exec_hub, "can_approve", lambda u: False)
    member = client("student")
    visitor = anon()
    _, m = turn(member, ROI)
    path = re.search(r"/s/([a-z0-9]+)/app", m["text"])
    endpoint = "/api/mbang/sites/" + path[1] + "/publish"
    assert visitor.get(path[0]).status_code == 404
    a = member.post(endpoint)
    assert a.status_code == 200, a.text
    assert a.json()["pending"] and not a.json()["published"]
    assert member.post(endpoint).json()["action"] == a.json()["action"]
    assert visitor.get(path[0]).status_code == 404


def test_explicit_business_isolates_draft_from_active_offer(monkeypatch):
    from operator_ai import member_context

    monkeypatch.setattr(
        member_context,
        "profile",
        lambda u: {
            "business_name": "DEMO Different Trades",
            "offer": "private offer",
            "mechanism": "private method",
        },
    )
    seen = []

    def write(text, kind, count, lang, region, brief):
        seen.append(brief)
        return ["Welcome to the class. Bring your own sketchbook."]

    monkeypatch.setattr(short_copy, "model_items", write)
    title, body = short_copy.make(
        "Draft a welcome message for Elm & Pine about drawing.",
        {},
        "welcome",
        {"offer": "private offer", "topic": "drawing"},
    )
    assert title and body
    assert seen == [{"topic": "drawing"}]
    for claim in (
        "We doubled revenue",
        "We helped 2,000 happy clients",
        "1. How does this work?",
    ):
        assert short_copy._quality([claim], "headlines", 1, "en")


def test_headline_check_rejects_filler_even_after_line_wraps():
    for separator in (" ", "   ", "\n", "\u00a0"):
        text = "Try Lorem" + separator + "Ipsum for your next presentation"
        issues = short_copy._quality([text], "headlines", 1, "en")
        assert "remove unsupported claims, labels, links or formatting" in issues
