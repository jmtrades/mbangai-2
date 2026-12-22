"""DEMO only. Assert on reopened outputs, not the message saying the job finished."""

import base64
import io
import re
from types import SimpleNamespace

from fastapi import HTTPException
from PIL import Image
import pytest

from operator_ai import (
    deck_design as dd,
    full_build,
    llm,
    mbang,
    photo_placement as pp,
    sites,
    uploads,
    vslfunnel as v,
    webinarrun as w,
)
from tests.test_chat_media_edits import photo, upload, post, chat, A  # noqa: F401

U = {"username": "demo-editor", "role": "student", "id": 1}
CTX = {"utm": {}, "reg": None}


@pytest.fixture
def files(monkeypatch, tmp_path):
    monkeypatch.setattr(llm, "budget_zero", lambda: True)
    monkeypatch.setattr(llm, "real_available", lambda: False)
    monkeypatch.setattr(uploads, "_dir", lambda u: tmp_path)
    monkeypatch.setattr(sites, "root", lambda: tmp_path)
    monkeypatch.setattr(v, "_brand", lambda u, a: "DEMO Clay")
    return uploads.save(U["username"], "test.png", photo((20, 60, 170)), original=True)[
        "id"
    ]


def webinar():
    return w.build(
        U,
        w.fill_defaults(dict(topic="Glazing a mug", who="ceramic artists"), U),
        thread_id=15,
        demo=True,
    )


def check_pixels(html, slot):
    match = re.search(
        r'data-member-photo="'
        + str(slot)
        + r'" alt="" src="data:image/jpeg;base64,([^"]+)',
        html,
    )
    assert match
    im = Image.open(io.BytesIO(base64.b64decode(match[1])))
    assert im.getpixel((500, 450))[2] > 160 and not im.getexif()
    assert "/agent/uploads" not in html


def test_hosted_registration_room_replay_export_and_remove(files):
    m = webinar()
    slug = m["slug"]
    old = w.content_hash(m)
    for slot in (0, 2):
        pp.change(U, "site:" + slug, slot, files, thread=15, client=None)
    reopened = w.load(slug)
    assert w.content_hash(reopened) != old and not reopened.get("published")
    check_pixels(w.render(reopened, "register", CTX), 0)
    check_pixels(w.render_plan(reopened, CTX), 2)
    cfg = w._cfg(reopened, CTX, "slides")
    assert not cfg["slides"][0]["picture"] and cfg["slides"][1]["picture"] == pp.data(
        reopened, 2
    )
    assert (
        w._slide_html(reopened["slides"][0], 0, len(reopened["slides"]), reopened).find(
            "data-member-photo"
        )
        < 0
    )
    w.refresh_promises(reopened)
    check_pixels(w.render_plan(reopened, CTX), 2)
    pp.change(U, "site:" + slug, 2, "")
    assert not pp.data(w.load(slug), 2)
    check_pixels(w.render(w.load(slug), "register", CTX), 0)


def test_vsl_draft_role_binding_removed_and_unrenderable_changes_are_refused(
    files, monkeypatch
):
    m = v.build(
        U,
        dict(
            offer="Ceramic classes",
            result="make your first mug",
            who="makers",
            price="$200",
        ),
        thread_id=15,
    )
    slug = m["slug"]
    for kwargs in [dict(thread=15, client="someone-else"), dict(thread=122)]:
        with pytest.raises(pp.PlacementError):
            pp.site(U, slug, 0, files, **kwargs)
    with pytest.raises(HTTPException):
        pp.site({**U, "username": "other", "role": "owner"}, slug, 0, files)
    with pytest.raises(pp.PlacementError):
        pp.site(U, slug, 2, files)
    with pytest.raises(pp.PlacementError):
        pp.site(U, slug, 0, "unknown")
    before = v.load(slug)
    with monkeypatch.context() as patch:
        patch.setattr(pp, "_render", lambda *a: "<h1>text only</h1>")
        with pytest.raises(pp.PlacementError):
            pp.site(U, slug, 0, files)
    assert before == v.load(slug)
    pp.site(U, slug, 0, files)
    check_pixels(v.render_page(v.load(slug), "watch", CTX), 0)
    m = v.load(slug)
    m["published"] = {"url": "https://example.invalid"}
    v._save(m)
    with pytest.raises(pp.PlacementError):
        pp.site(U, slug, 0, "")
    assert pp.data(v.load(slug), 0)


def test_downloadable_deck_photo_reaches_all_formats_and_has_restorable_history(
    files, tmp_path, monkeypatch
):
    from operator_ai import api_mbang

    title, slides = full_build.rules_webinar_slides(
        request="DEMO pottery",
        ctx="ceramics",
        who="makers",
        offer="Mug workshop",
        result="",
        pain="",
    )
    root = tmp_path / "deck"
    root.mkdir()
    dd.write(root, slides, title, username=U["username"])
    before = (root / "deck.pptx").read_bytes()
    monkeypatch.setattr(mbang, "deliverable", lambda *args: {"owner": U["username"]})
    monkeypatch.setattr(api_mbang, "_deck_dir", lambda *args: (dd, root))
    v2 = pp.deck(U, 1, 2, files)
    assert v2 == 2 and before != (root / "deck.pptx").read_bytes()
    for ext in ("html", "pptx", "pdf"):
        assert (root / f"v2-deck.{ext}").is_file()
    assert (
        b"data:image/jpeg;base64"
        in (root / "deck.html").read_bytes().split(b'<section class="s"')[2]
    )
    assert dd.restyle(root)["version"] == 3
    assert (
        b"data:image/jpeg;base64"
        in (root / "deck.html").read_bytes().split(b'<section class="s"')[2]
    )
    dd.restore(root, 1)
    assert before == (root / "deck.pptx").read_bytes()
    with pytest.raises(pp.PlacementError):
        pp.deck(U, 1, 400, files)


def test_chat_refuses_missing_draft_instead_of_acting_like_a_task_succeeded(chat):
    _, msg = post(chat, "Add my photo to slide 3 of my webinar", [upload(chat)])
    assert "matching draft" in msg["text"] and not msg["meta"]["deliverables"]
    assert not any(e.get("kind") == "creative" for e in msg["meta"]["events"])
    assert (
        chat.post(
            A + "/place-photo",
            json={"target": "site:missing", "upload": upload(chat), "position": 0},
        ).status_code
        == 404
    )


def test_reused_chat_photo_must_match_client_and_outputs_checked(files, monkeypatch):
    from operator_ai import attached_creative as ac

    m = webinar()
    event = {"t": "card", "kind": "webinar_run", "webinar": {"slug": m["slug"]}}
    monkeypatch.setattr(ac, "_history", lambda *a: iter([dict(events=[event])]))
    replies = []
    t = SimpleNamespace(
        tid=15,
        mid=21,
        raw_text="Add this photo to slide 2",
        atts=[dict(owner=U["username"], kind="image", id=files)],
        say=replies.append,
        emit=lambda e: None,
        step=lambda *a, **k: None,
        evidence=SimpleNamespace(record=lambda *a: None),
    )
    assert pp.handle(t, U)
    assert "Photo saved on slide 2" in replies[-1]
    check_pixels(w.render_plan(w.load(m["slug"]), CTX), 2)


@pytest.mark.parametrize(
    "sentence",
    [
        "I added your photo to slide 3.",
        "I've put the image on slide 3.",
        "Photo saved on slide 3.",
        "Slide 3 now shows your picture.",
        "I removed your photo from slide 2.",
        "Your picture is on the funnel.",
    ],
)
def test_photo_edits_require_a_matching_receipt(sentence):
    from operator_ai.turn_evidence import Evidence

    ev = Evidence(1)
    ev.record("build", "ok")
    ev.record("photo_placement", "fail")
    assert "couldn't confirm" in ev.check(sentence)
    ev.record("photo_placement", "ok", dict(position=2, removed=False))
    assert "couldn't confirm" in ev.check(sentence)
    for valid in (
        "Photo saved on slide 2.",
        "Put the photo on slide 3.",
        "I haven't added a photo to slide 3.",
    ):
        assert ev.check(valid) == valid


def test_transcript_is_not_proof_of_visual_content():
    from operator_ai.turn_evidence import Evidence

    ev = Evidence(1)
    ev.record("transcribe", "ok")
    claim = "The video shows a red suitcase."
    assert ev.check(claim) != claim
    ev.record("sampled_frames", "ok")
    assert ev.check(claim) == claim
    assert ev.check("I watched your video.") != "I watched your video."


@pytest.mark.parametrize(
    "text",
    [
        "Make an ad using my photo for the webinar",
        "Use this image to create a video ad for my funnel",
        "Should I put a photo on slide 3?",
        "Don't put my photo on the funnel.",
    ],
)
def test_other_tasks_do_not_silently_change_the_page(text):
    assert not pp.handle(SimpleNamespace(raw_text=text), U)


def test_followup_excludes_wrong_client_stops_and_rejected_copy(monkeypatch):
    from operator_ai import agent, member_context, thread_followups as f, db
    import json

    rows = [
        dict(
            id=3,
            role="assistant",
            text="Wrong mug",
            meta=json.dumps(dict(chat_client="other", deliverables=[{"id": 1}])),
        ),
        dict(
            id=2,
            role="assistant",
            text="Interrupted",
            meta=json.dumps(dict(status="stopped")),
        ),
        dict(
            id=1,
            role="assistant",
            text="Rejected",
            meta=json.dumps(dict(feedback=dict(rating=-1))),
        ),
    ]
    monkeypatch.setattr(db, "q", lambda *a, **kw: rows)
    token = member_context.FOR_CLIENT.set(None)
    try:
        assert not f.made_anything(1)
        assert not f._last_reply(1)
        assert not f._has_reply(1)
        assert not agent._hist(1)
        rows[2]["meta"] = json.dumps({"feedback": None})
        assert f._last_reply(1) == rows[2]["text"]
        assert agent._hist(1)[0]["text"] == rows[2]["text"]
    finally:
        member_context.FOR_CLIENT.reset(token)


@pytest.mark.parametrize("kind", ["webinar", "vsl"])
def test_standard_funnel_preview_and_export_share_the_verified_photo(
    files, kind, monkeypatch
):
    from operator_ai import market_patterns
    from zipfile import ZipFile

    monkeypatch.setattr(market_patterns, "collect", lambda *a, **kw: {})
    public = sites.build(
        kind, U, "Choosing a glaze for a mug", "Ceramic glazes", thread_id=15
    )
    slug = public["slug"]
    saved = pp.site(U, slug, 0, files, thread=15)
    check_pixels(pp._render(saved, 0), 0)
    with ZipFile(io.BytesIO(sites.zip_bytes(saved))) as z:
        check_pixels(z.read("index.html").decode(), 0)
        assert b"data-member-photo" not in z.read("confirm.html")


def test_offer_name_audience_and_actual_price_survive_a_bad_extraction(
    files, monkeypatch
):
    ask = "Build me a VSL funnel for DEMO Peak Ledger Coaching helping accounting firm owners add $30k/mo. Offer price is $6,000. Make it bespoke and ready to share."
    monkeypatch.setattr(
        v,
        "ai_extract",
        lambda *args: dict(
            who="share",
            price="$30,000/month",
            business_name="Other client",
            result="double profit",
        ),
    )
    a = v.merge_answers(ask, {})
    assert a["price"] == "$6,000" and a["client_outcome_revenue"] == "$30k/mo"
    assert a["business_name"] == a["offer"] == "Peak Ledger Coaching"
    assert a["who"] == "accounting firm owners"
    assert a["result"] == "grow monthly revenue"
    assert not v.missing(a)
    assert "price" not in v.merge_answers(ask.split(". Offer price")[0], {})
    assert not v.parse_free("Make it ready to share.").get("who")
    assert v.pick_price("We charge £297/month.") == "£297/month"


def test_intake_card_name_and_verb_do_not_inherit_a_previous_business(monkeypatch):
    a = v.parse_lines(
        "Business name: DEMO Clay Works\nOffer: Ceramic classes\nWho: potters\nResult: throw their first espresso cup"
    )
    assert v._brand(U, a) == "Clay Works"
    for phrase in [
        "throw their first espresso cup",
        "to brew espresso at home",
        "design a garden",
        "paint portraits",
    ]:
        assert not v._res(phrase).startswith("get ")
    assert v._res("more clients") == "get more clients"
    assert v._business("DEMO") == ""
    assert v._business("DEMO Clay Works") == "Clay Works"
    assert v._business("Demonstration Studio") == "Demonstration Studio"


def test_rejected_variants_do_not_promote_disqualifiers_or_cut_headlines_in_half():
    a = dict(
        offer="Ceramic classes",
        who="potters",
        result="throw their first espresso cup",
        price="$200",
    )
    base = v.rules_copy(a, "Clay Works")
    j = {
        "headlines": [
            "Grow 1-50 times",
            "A photo " * 20 + "and read this",
            "Not for people looking for a quick fix.",
        ]
    }
    out = v._merge_ai(base, j, a)
    assert (
        out["headline"]
        == out["headlines"][0]
        == "We help potters throw their first espresso cup."
    )
    j["headlines"].insert(2, "Throw your first espresso cup.")
    assert v._merge_ai(base, j, a)["headline"] == "Throw your first espresso cup."


def test_a_source_page_is_not_a_destination_or_an_edit_receipt():
    from operator_ai.turn_evidence import Evidence

    ev = Evidence(1)
    source = "Your brand kit is saved from the public pages with your photo."
    assert ev.check(source) == source
    for claim in (
        "I added the photo from your public page to slide 2.",
        "I added the image to your public page.",
        "I saved the photo from a public page on the landing page.",
    ):
        assert "couldn't confirm" in ev.check(claim)


def test_topic_only_slides_do_not_guess_a_buyers_history_or_rewrite_saved_examples(files):
    a = w.fill_defaults(dict(topic="Choosing a glaze", who="ceramic artists"), U)
    draft = w.build(U, a, thread_id=15, demo=True)
    assert draft["copy"]["web"]["headline"] == "Choosing a glaze"
    assert draft["slides"][2]["bullets"][0] == "Choosing a glaze"
    for artifact in (draft["slides"], draft["ads"], draft["copy"]["web"]):
        words = str(artifact).casefold()
        for claim in ("get choosing", "artists choosing", "have tried to", "treat the symptom", "stop guessing"):
            assert claim not in words
    draft["slides"][2]["say"] = "Compare the two test tiles under the same light."
    w.refresh_promises(draft)
    assert draft["slides"][2]["say"] == "Compare the two test tiles under the same light."


def test_fallback_letter_never_invents_a_history_or_exposes_editing_notes():
    draft = v.rules_copy(
        dict(who="potters", offer="Glaze workshop", result="choose a glaze", price="$140"),
        "Clay Works",
    )
    for content in (draft["letter"], draft["script"], draft["faq"]):
        for phrase in ("treat the symptom", "have tried to", "Tell people the real weekly time"):
            assert phrase not in str(content)


def test_photo_funnel_real_brief_preserves_actions_in_headlines_and_body():
    import json

    a = dict(offer="Earth observation workshop", who="sky watchers", price="$200")
    for outcome in ("identify the Moon in a telescope", "to triangulate positions", "calibrate their lenses"):
        copy = v.rules_copy(dict(a, result=outcome), "Orbit Workshop")
        action = outcome.removeprefix("to ")
        assert copy["headline"] == f"We help sky watchers {action}."
        assert "get " + action not in json.dumps(copy)
    for noun in ("more sales", "a clear view", "50 leads", "better photos"):
        assert v._res(noun) == "get " + noun
