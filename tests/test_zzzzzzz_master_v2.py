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
