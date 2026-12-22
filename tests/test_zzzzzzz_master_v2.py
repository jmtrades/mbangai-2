"""Regression cases from the December 22 audit. No real CRM, billing or media calls."""

import io
import json
import time
import zipfile
from types import SimpleNamespace

import pytest

from operator_ai import (
    agent,
    agent_deep_research,
    agent_lead,
    agent_video,
    agent_web,
    api_brand,
    commas_billing,
    custom_domains,
    deep_research,
    exec_hub,
    llm,
    mbang,
    measured_funnel,
    member_face,
    member_method,
    oauth_connect,
    request_scope,
    sites,
    uploads,
    webinarrun,
)
from operator_ai.areas import publish_site
from operator_ai.roles import copywriter, designer
from tests.test_chat_media_edits import photo, post, chat  # noqa: F401


@pytest.mark.parametrize(
    "q,task",
    [
        ("Give me 3 short ad hooks", "hooks"),
        ("Write a high-converting hero section", "hero"),
        ("Write a 60-second VSL script outline for 'Clay & Crema'", "timed outline"),
        (
            "Give me strategic advice on how to film it — do NOT write a script",
            "constrained",
        ),
        ("Give me 3 improvements (not a full rewrite)", "constrained"),
        ("Instead of building an app, explain this.", "constrained"),
        (
            "Write a 3-message Instagram cold DM sequence for Apex Fitness ($3k coaching)",
            "direct messages",
        ),
        (
            "Create a Day-1 client onboarding checklist and kickoff call agenda",
            "onboarding document",
        ),
        ("Make option #2 half as long", "revision"),
        ("Write a cold email for BrightSmile Dental", "cold email"),
    ],
)
def test_routes(q, task, monkeypatch):
    assert request_scope.purpose(q) == task
    if task != "hooks":
        assert agent.plan(q, None, {"role": "owner"})[0]["calls"] == [
            {"tool": "answer", "scope": task}
        ]
    if "film" in q:
        assert agent_video.fast(q, None, {}) is None
    if task == "direct messages":
        assert copywriter.kind_of(q) == "dm"
        assert copywriter.how_many("dm", q) == 3


def test_real_metrics_not_periods():
    for q in (
        "spend 7 days",
        "spend last 30 days",
        "2026 bookings",
        "spend Q4",
        "check CSV with 56 leads",
    ):
        assert not measured_funnel.reported_metrics(q)
    q = "Check my connected Meta ad account and CRM for the last 7 days' ad spend and leads"
    assert not measured_funnel.requests_calculation(q)
    assert [x["tool"] for x in agent.plan(q, None, {"role": "owner"})[0]["calls"]] == [
        "ads_analyse",
        "crm_read",
    ]
    assert measured_funnel.reported_metrics("I had 125 leads and 25 bookings")


@pytest.mark.parametrize(
    "q",
    [
        "audit https://example.com",
        "check out https://example.com",
        "Research the UK B2B SaaS competitor market",
        "Research competitor Meta ads for Q4",
        "Audit this business TEST",
    ],
)
def test_no_paid_research(q):
    assert not agent_deep_research.wants_deep(q)
    assert (
        deep_research.parse_target("Research the company Glow Dental before my call")[
            "name"
        ]
        == "Glow Dental"
    )


def test_web_match():
    q = 'Compare "Clay & Crema" ceramic espresso cups'
    assert not agent_web.consistent_sources(
        q, [{"title": "Clayton & Crume", "snippet": "Leather gifts"}]
    )
    assert not agent_web.consistent_sources(
        q, [{"title": "Clay & Crema", "snippet": "Leather gifts"}]
    )
    assert agent_web.consistent_sources(
        q, [{"title": "Clay and Crema", "snippet": "Handmade ceramic cups"}]
    )


def test_image_and_csv(monkeypatch, tmp_path):
    monkeypatch.setattr(uploads, "_dir", lambda *_: tmp_path)
    monkeypatch.setattr(llm, "real_available", lambda: True)
    text = "Headline: Coffee\nColour: rust\nLayout: hero\nOffer: cups\nCTA: shop\nType: retail\nFooter: logo"
    monkeypatch.setattr(llm, "vision", lambda *a, **k: text)
    image = uploads.save("DEMO", "cups.png", photo((88, 54, 20)))
    assert image["label"] == "Image attached · 850×860" and image["excerpt"] == text
    sheet = "Date,Spend,Revenue,Clicks,Leads,CPC,Orders,Visits\n2026-12-16,100,190,0,0,0,0,0\n2026-12-17,105,322,0,0,0,0,0\n2026-12-18,200,400,0,0,0,0,0"
    data = uploads.save("DEMO", "metrics.csv", sheet.encode())
    assert data["label"] == "CSV · 3 rows, 8 columns"
    assert "m4v" in uploads.AV_EXT & uploads.MOVIE_EXT
    for f in (data, image):
        t = SimpleNamespace(
            atts=[f],
            att_kinds=[f["kind"]],
            raw_text="Analyse these results.",
            user_text=text,
        )
        assert agent._attachment_plan(t)[1] == "file_question"
    report = request_scope.csv_report(sheet)
    assert all(x in report for x in ("405.00", "912.00", "2.25x", "2026-12-17"))
    assert not request_scope.csv_report(sheet.replace("105", "oops"))


def test_live_path_regenerate_uses_context_and_changes_reply(chat, monkeypatch):
    seen = []
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(member_method, "writer_notes", lambda *a: ())

    def writer(notes, system, query, **kw):
        seen.append(json.loads(query))
        return (
            "A warm cup starts here."
            if len(seen) == 1
            else "A better start for espresso."
        ), {}

    monkeypatch.setattr(member_method, "writer_chat", writer)
    tid, m = post(chat, "Write a hero section for Clay & Crema espresso cups.", [])
    assert "warm cup" in m["text"]
    path = f"/api/assistant/agent/threads/{tid}/messages"
    r = chat.post(f"{path}/{m['id']}/regenerate", json={})
    assert r.status_code == 200
    for _ in range(120):
        new = chat.get(f"{path}/{r.json()['message_id']}").json()
        if new["meta"]["status"] != "running":
            break
        time.sleep(0.05)
    assert "better start" in new["text"] and len(seen) == 2
    post(chat, "Give me 3 short ad hooks", [], tid)
    assert "Clay & Crema" in json.dumps(seen[-1]["earlier"])
    assert "Clay & Crema" not in chat.get("/api/assistant/agent/memory").text
    assert (
        request_scope.selection("1. First\n2. Second\n3. Third\nNext steps", 2)
        == "Second"
    )


def test_visible_prose():
    raw = 'Saved $48.\nS4 · Secret name · lines 18-20\nLessons: Private\nGoHighLevel GHL HighLevel Higgsfield xAI ffmpeg\nNo sources cited.\nBuilt-in version (no AI used, no credits)\n[illustrative figure from the teaching: $200] (mastering_vsls:52)\n/api/mbang/deliverables/1\n## Positioning check (structured)\nArchetype: unknown\n{"price":null}'
    x = member_face.displayed(
        {
            "role": "assistant",
            "text": raw,
            "events": [{"kind": "sources", "items": [{"title": "Secret name"}]}],
        }
    )
    assert not x["events"] and "$48" in x["text"]
    for term in (
        "Secret name",
        "GHL",
        "HighLevel",
        "Higgsfield",
        "xAI",
        "ffmpeg",
        "Lessons:",
        "Built-in version",
        "cited",
        "illustrative figure",
        "mastering_vsls",
        "/api/",
        "unknown",
        "price",
    ):
        assert term not in x["text"]
    assert member_face.displayed({"role": "user", "text": raw})["text"] == raw


def test_print():
    html = mbang.to_html(
        "#### Coffee\n|Item|Cost|\n|---|---|\n|Cup|$48|\n```js\n<script>bad()</script>\n```",
        "Hooks",
    )
    assert all(
        x in html
        for x in (
            "<h4>Coffee</h4>",
            "<th>Item</th>",
            "<td>$48</td>",
            "<pre><code>&lt;script&gt;",
        )
    )
    assert "Book a call" not in html and "<script>bad" not in html


@pytest.mark.parametrize("slot", ["primary", "accent", "accent2", "ink", "paper"])
def test_colour_and_recipient(monkeypatch, slot):
    monkeypatch.setattr(api_brand, "_on", lambda: None)
    with pytest.raises(api_brand.HTTPException) as e:
        api_brand.save({"colours": {slot: "not-a-colour"}}, u={"username": "DEMO"})
    assert e.value.status_code == 400
    lead = agent_lead.parse_lead(
        "Qualify: 'Are you an accounting firm owner who wants more clients?'"
    )
    assert lead["name"] == "New lead" and lead["needs_recipient"]


def test_video_and_slides():
    md, copy = designer._storyboard_rules(
        {"store": True, "offer": "Ceramic cup", "niche": "coffee drinkers"}, 30
    )
    assert "24-30s" in md and "Book a call" not in md and copy["cta"] == "Shop now"
    assert (
        webinarrun.parse_lines("Brand: Clay & Crema")["business_name"] == "Clay & Crema"
    )
    assert (
        agent.render_summary(
            "Your static ad is rendering now.",
            [{"kind": "creative", "job": {"status": "done", "url": "/f", "id": "a"}}],
        )
        == "Your ad is ready."
    )


def test_zip(monkeypatch):
    b = io.BytesIO()
    form = '<form class="card" method="post" action="https://example.org/s/demo/submit"></form>'
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("index.html", form)
        for n in ("x.css", "y.js", "font.woff2", "icons/i.svg", "photo.png"):
            z.writestr(n, b"\x00\xff")
    monkeypatch.setattr(sites, "zip_bytes", lambda _: b.getvalue())
    with zipfile.ZipFile(io.BytesIO(publish_site.bundle({"pages": ["register"]}))) as z:
        assert form.encode() in z.read("index.html")
        assert all(z.read(n) == b"\x00\xff" for n in z.namelist() if n != "index.html")
        assert len(z.namelist()) == 6


def test_republish(monkeypatch):
    state = {"ex_netlify_site_live_DEMO": "old"}
    monkeypatch.setattr(publish_site.settings, "get", state.get)
    monkeypatch.setattr(
        publish_site.settings, "put", lambda k, v, by: state.update({k: v})
    )
    monkeypatch.setattr(
        publish_site,
        "_site",
        lambda s: {
            "slug": s,
            "pages": ["register"],
            "published": {"url": "https://example.org"},
        },
    )
    monkeypatch.setattr(publish_site, "bundle", lambda *a, **kw: b"zip")
    monkeypatch.setattr(publish_site, "goal_bundle", lambda *a: (b"zip", 2))
    calls = []

    def req(method, url, **kw):
        calls.append(url)
        if "/old/" in url:
            raise exec_hub.ExError("missing", code=404)
        return {"id": f"new{len(calls)}"}

    h = SimpleNamespace(req=req)
    ctx = {"conn": {}, "mode": "live"}
    assert publish_site.run_publish(h, {"slug": "DEMO"}, ctx)["site_id"] == "new2"
    for _ in range(2):
        assert (
            publish_site.run_publish_files(
                h, {"goal": "g1", "content_hash": "demo"}, ctx
            )["site_id"]
            == "new4"
        )
    assert len(calls) == 6
    assert state["ex_netlify_site_live_goal-g1"] == "new4"


def test_trial_and_oauth(monkeypatch):
    from operator_ai import whop_billing

    monkeypatch.setattr(whop_billing, "provider", lambda: "commas")
    monkeypatch.setattr(commas_billing, "trial_days", lambda: 7)
    assert "7 days free, then $297/month" in commas_billing.public_offer()["trial_line"]
    assert oauth_connect.TOKEN_FIELD["netlify"] == ("netlify", "token")
    assert "/api/oauth/callback/netlify" in oauth_connect.redirect_uri("netlify")


def test_retry(monkeypatch):
    d = {"state": "verification_timeout", "created": 0, "since": 0}
    monkeypatch.setattr(custom_domains, "_own", lambda _: d)
    monkeypatch.setattr(custom_domains, "_move", lambda d, *args, **kw: d)
    monkeypatch.setattr(custom_domains, "public", lambda d: d)
    custom_domains.retry("demo.example", {})
    assert 0 < d["created"] == d["since"]


def test_customer_terms_come_from_the_request():
    from operator_ai import positioning, member_face

    md, _ = positioning.finish(
        "offer",
        "Price £48.\nWe are the only local provider.\nWe offer a full refund guarantee.\nNice dental plan.\n",
        "",
        "Make a dental plan. Offer price is $48.",
    )
    shown = member_face.presentation(md)
    assert "$48" in shown and "Nice dental plan" in shown
    assert not any(
        term in shown
        for term in (
            "£48",
            "provider",
            "refund",
            "price_status",
            "structured",
            "mastering_vsls",
            "{",
        )
    )
    assert (
        positioning.offer_terms(
            "We offer a full refund.", "Our policy is a full refund.", {}
        )
        == "We offer a full refund."
    )


def test_memory_keeps_page_link_without_polluting_profile(monkeypatch):
    from operator_ai import member_memory as memory

    saved = []
    monkeypatch.setattr(memory, "_summary", lambda t: "Saved this page.")
    monkeypatch.setattr(memory, "save", lambda *args: saved.append(args))
    turn = SimpleNamespace(
        user={"username": "DEMO"},
        tid=1,
        user_text="Build a landing page for BrightSmile Dental.",
        events=[
            {
                "t": "card",
                "kind": "site",
                "site": {
                    "kind": "vsl",
                    "pages": [{"url": "/landing"}],
                    "title": "Demo store",
                },
            }
        ],
    )
    memory.after_turn(turn)
    assert {r[1] for r in saved} == {"deliverable", "conversation"}
    assert all(r[3] == memory.PASTED_SOURCE for r in saved)
    assert saved[0][2].startswith("Landing page:")


def test_research_cannot_join_category_from_a_different_result():
    assert not agent_web.consistent_sources(
        'Compare "Clay & Crema" ceramic cups',
        [{"title": "Clay & Crema leather belts"}, {"title": "Clayton ceramic cups"}],
    )


def test_csv_cannot_mix_money():
    data = "spend,revenue,Currency\n40,90,USD\n"
    assert "$40.00" in request_scope.csv_report(data)
    assert not request_scope.csv_report(data + "50,30,GBP\n")
    assert not request_scope.csv_report(data.replace("40", "£40"))


def test_goal_domain_attach(monkeypatch):
    from operator_ai import settings, api_custom_domains, goal_engine

    state = {"ex_netlify_site_live_goal-42": "demo_site"}
    monkeypatch.setattr(settings, "get", state.get)
    monkeypatch.setattr(goal_engine, "_goal", lambda g: {"member": "DEMO"})
    monkeypatch.setattr(goal_engine, "_who", lambda u: u["username"])
    monkeypatch.setattr(goal_engine, "_is_owner", lambda u: False)
    assert api_custom_domains._goal_site("goal-42", {"username": "DEMO"})
    assert not api_custom_domains._goal_site("goal-42", {"username": "OTHER"})
    monkeypatch.setattr(custom_domains, "_move", lambda d, *a, **k: d)
    calls = []
    net = SimpleNamespace(attach=lambda *a: calls.append(a) or {"name": "demo"})
    result = custom_domains._attach(
        {"path": "netlify", "slug": "goal-42", "domain": "demo.example"}, "DEMO", net
    )
    assert result["site_id"] == calls[0][0] == "demo_site"


def test_netlify_oauth_retains_renewal_metadata(monkeypatch):
    oc = oauth_connect
    recorded = {}
    monkeypatch.setattr(
        oc,
        "_post",
        lambda *a, **k: dict(
            access_token="temporary", refresh_token="fictional", expires_in=420
        ),
    )
    monkeypatch.setattr(oc, "_get", lambda *a, **k: {"id": "demo"})
    monkeypatch.setattr(oc, "_guard_scopes", lambda *a: [])
    monkeypatch.setattr(oc, "_identity", lambda *a: None)
    monkeypatch.setattr(oc.connections, "save", lambda *a: None)
    monkeypatch.setattr(oc, "_meta", lambda *a, **k: recorded.update(k))
    oc._netlify("", "", "", "", {}, "", "DEMO")
    assert recorded["refresh_token"] == "fictional"
    assert abs(recorded["expires_at"] - time.time() - 420) < 2


def test_shared_view_and_document_downloads_filter_the_same_evidence(monkeypatch):
    from operator_ai import api_agent, api_mbang

    user = {"role": "owner", "username": "DEMO"}
    unsafe = (
        "Cups $48\nS4 · Private slide · lines 18-22\n"
        + mbang.UNCITED
        + "\n_"
        + mbang.BYLINE
        + "_\nGHL Higgsfield [worked out from your facts]"
    )
    with monkeypatch.context() as m:
        m.setattr(
            agent.db,
            "q",
            lambda *a, **k: dict(id=1, title=unsafe, created=0, username="DEMO"),
        )
        m.setattr(
            agent,
            "thread_messages",
            lambda *a: [
                dict(
                    text=unsafe,
                    created=1,
                    role="assistant",
                    meta={"deliverables": [{"title": unsafe}]},
                )
            ],
        )
        m.setattr(agent, "brand", lambda: "DEMO")
        m.setattr(agent, "disclosure", lambda: unsafe)
        shared = api_agent.shared_view("demo-not-a-link", u=user)
    monkeypatch.setattr(
        mbang,
        "deliverable",
        lambda *a: {
            "title": unsafe,
            "markdown": unsafe,
            "sources": [unsafe],
            "meta": {"sources_note": unsafe},
        },
    )
    doc = api_mbang._get(1, user)
    assert doc["sources"] == []
    for s in [
        json.dumps(shared),
        json.dumps(doc),
        mbang.to_html(doc["markdown"], doc["title"]),
    ]:
        assert "Cups $48" in s
        for k in (
            "GHL",
            "Higgsfield",
            "Private slide",
            "S4 ·",
            "worked out",
            "programme's method",
            "sources cited",
        ):
            assert k not in s


def test_queue_has_no_unfilled_merge_fields():
    from operator_ai import review_guard

    clean = review_guard.no_merge_fields(
        "Hi [first name],\n{date} {name} {{booking_link}}\n[first step]\nOur team\nCan I share the catalogue?"
    )
    assert (
        "catalogue" in clean
        and "{" not in clean
        and "[" not in clean
        and "Our team" not in clean
    )


def test_read_only_plan_cannot_reopen_builders(monkeypatch):
    monkeypatch.setattr(llm, "real_available", lambda: True)
    for noun in [
        "script",
        "rewrite",
        "funnel",
        "email",
        "app",
        "webinar",
        "video",
        "landing page",
        "hook",
        "image",
        "checklist",
        "DM",
        "ad",
    ]:
        for no in [
            "don't write a",
            "do not build a",
            "never create a",
            "instead of a",
            "without a",
            "no",
            "not a",
        ]:
            q = f"Give me strategic advice, {no} {noun}"
            p, via = agent.plan(q, None, {"role": "owner"})
            assert via == "scoped" and p["calls"] == [
                {"tool": "answer", "scope": "constrained"}
            ]
    assert agent.plan("Give me 3 short ad hooks", None, {"role": "owner"})[0][
        "calls"
    ] == [{"tool": "answer", "scope": "hooks"}]


def test_local_http_bad_colour_is_400(chat, monkeypatch):
    monkeypatch.setattr(api_brand, "_on", lambda: None)
    r = chat.patch("/api/assistant/brand", json={"colours": {"accent": "not-a-colour"}})
    assert r.status_code == 400 and "colour" in r.json()["detail"]


def test_final_response_for_uploaded_sheet(chat, monkeypatch):
    from tests.test_chat_media_edits import upload

    seen = []
    monkeypatch.setattr(llm, "available", lambda: True)

    def reply(guidance, system, question, **kwargs):
        seen.append(json.loads(question))
        return "Revenue was $900. ROAS was 9x.", {}

    monkeypatch.setattr(member_method, "writer_chat", reply)
    data = b"date,spend,revenue,Currency\n2026-12-15,100,200,USD\n2026-12-16,200,400,USD\n2026-12-17,105,312,USD\n"
    fid = upload(chat, "DEMO.csv", data)
    _, m = post(
        chat, "What were my total spend, revenue and ROAS? Which day was best?", [fid]
    )
    assert "2026-12-16,200,400" in seen[-1]["attachment_data"]
    assert all(k in m["text"] for k in ("$405.00", "$912.00", "2.25x", "2026-12-17"))
    assert "$900" not in m["text"] and "9x" not in m["text"]


def test_pasted_copy_is_data_and_draft_labels_are_safe():
    assert not request_scope.purpose(
        "What’s wrong with my landing page?\nSubheadline: results without cold outreach"
    )
    assert (
        request_scope.purpose("Review my landing page without rewriting it")
        == "constrained"
    )
    text = member_face.presentation("Hi {first_name}.\n{{first_name}}")
    assert "{" not in text
    email = copywriter._rules(
        "email",
        {
            "store": True,
            "offer": "Ceramic cups",
            "niche": "shoppers",
            "promise": "a morning espresso",
        },
        3,
    )
    assert "Ceramic cups" in email and "Book a call" not in email and "{" not in email


def test_progress_and_inventory_are_readable(monkeypatch):
    from operator_ai import creatives

    for label in ("Pulling the audio from the video", "Planning the webinar"):
        assert member_face.displayed({"label": label})["label"] == label
    monkeypatch.setattr(
        creatives,
        "done",
        lambda: [{"kind": "image", "model": "Higgsfield", "file": "ad.png"}],
    )
    monkeypatch.setattr(creatives, "pending", lambda: [])
    doc = creatives.section(workspace=True)
    assert "Higgsfield" not in doc and "[Open creative]" in doc


def test_text_and_upload_obey_the_same_negative_constraint(chat, monkeypatch):
    from tests.test_chat_media_edits import upload
    from operator_ai import attached_creative, photo_placement

    monkeypatch.setattr(llm, "available", lambda: True)
    seen = []

    def writer(notes, system, question, **kw):
        seen.append(json.loads(question))
        return "Use a tighter crop on the cup.", {}

    def forbidden(*args):
        pytest.fail("Negative constraint reached an edit action")

    monkeypatch.setattr(member_method, "writer_chat", writer)
    monkeypatch.setattr(attached_creative, "handle", forbidden)
    monkeypatch.setattr(photo_placement, "handle", forbidden)
    fid = upload(chat, "DEMO.txt", b"Shot: Ceramic cup beside the lamp.")
    _, m = post(chat, "How should I film this? Do not write a script.", [fid])
    assert "tighter crop" in m["text"] and "Ceramic cup" in seen[0]["attachment_data"]


def test_specific_entity_and_category_needed():
    for title in ("UK B2B SaaS Market", "Meta Ads Trends", "TEST", "Q4"):
        assert not agent_deep_research.wants_deep(f'Research competitor "{title}"')
    q = 'Compare "Clay & Crema" ceramic cups'
    assert not agent_web.consistent_sources(
        q,
        [
            {
                "title": "Ceramic cups by Clay and Cremation",
                "url": "https://example.org/?q=clayandcrema",
            }
        ],
    )
    assert agent_web.consistent_sources(
        q, [{"title": "Ceramic cups", "url": "https://claycrema.example"}]
    )


def test_old_reports_and_render_metadata_are_projected_without_renaming_internal_metrics():
    from operator_ai import weekly_report as wr, creative_cut

    metric = {"name": "GoHighLevel bookings", "source": "GHL", "value": 0}
    raw = {"numbers": [metric], "markdown": "GoHighLevel bookings 0"}
    shown = wr.workspace_report(raw)
    assert "CRM bookings" in shown["markdown"] and "GoHighLevel" not in json.dumps(
        shown
    )
    assert (
        metric["name"] == "GoHighLevel bookings" and shown["numbers"][0]["value"] == 0
    )
    assert member_face.displayed(raw)["numbers"][0]["name"] == "CRM bookings"
    cut = creative_cut.public(
        {
            "status": "blocked",
            "capabilities": {"ffmpeg": "unavailable"},
            "estimate": {"provider": "higgsfield", "credits_total": 45},
            "plan": {"shots": []},
            "message": "ffmpeg: unavailable",
        }
    )
    shown = member_face.displayed(cut)
    assert "charged" in shown["message"] and shown["estimate"] == {"credits_total": 45}
    assert "ffmpeg" not in json.dumps(shown) and "higgsfield" not in json.dumps(shown)
    assert (
        member_face.presentation("[See it](/api/mbang/deliverables/73)")
        == "[See it](#/deliverables?id=73)"
    )


def test_currency_headers_ignore_case_and_refuse_mixed_codes():
    mixed = "date,spend,revenue,currency\n2026-12-17,10,20,usd\n2026-12-18,20,30,gbp\n"
    assert not request_scope.csv_report(mixed)
    assert "$30.00" in request_scope.csv_report(mixed.replace("gbp", "USD"))


@pytest.mark.parametrize(
    "topic", ["no-shows", "reminders", "old leads", "onboarding", "enquiries"]
)
def test_text_message_copy_has_no_missing_greeting_or_dropped_opt_out(topic):
    from operator_ai import job_noun

    _, rows = job_noun.sms_sequence(
        "Write a 5-message SMS sequence for " + topic, "DEMO Shop"
    )
    assert "STOP" in rows[0]["text"]
    for row in rows:
        t = row["text"]
        assert len(t) <= 160 and t[0].isalpha() and "{" not in t and "}" not in t


@pytest.mark.parametrize(
    "written,grounding,mention",
    [(True, [], True), (False, [], False), (True, ["Private title"], False)],
)
def test_copywriter_describes_only_the_inputs_used(
    monkeypatch, written, grounding, mention
):
    import re
    from operator_ai.roles import chat as roles

    steps = []
    text = []
    turn = SimpleNamespace(
        user_text="Write a headline for our shop selling $48 cups",
        step=lambda sid, **kw: steps.append(kw),
        say=text.append,
    )
    monkeypatch.setattr(
        roles.CW,
        "write",
        lambda *_: ("hooks", "Hooks", "Glazed espresso cups", grounding, written),
    )
    monkeypatch.setattr(roles.core, "save", lambda *args, **kwargs: 42)
    monkeypatch.setattr(roles.core, "emit_deliverable", lambda *_: None)
    roles.t_copywriter(turn, "draft", {}, {"username": "DEMO"})
    assert (
        "written from the business details you gave me" in steps[-1]["detail"]
    ) == mention
    assert "Glazed espresso cups" in text[0]
    assert not re.search(
        r"(?i)private title|playbook|sources|the method", json.dumps([steps, text])
    )


def test_queue_history_is_distinct_from_the_active_approval():
    original = "Hi {first name}, thanks for asking.\nLessons: Private title"
    previous = {"by": "DEMO", "at": 1, "instruction": "warmer", "body": original}
    row = member_face.displayed({"body": original, "meta": {"versions": [previous]}})
    assert "{first name}" not in row["body"]
    assert "thanks for asking" in row["body"]
    assert row["meta"]["versions"][0]["body"].startswith("Hi {first name}, thanks")
    assert "Private title" not in json.dumps(row)
    assert previous["body"] == original
