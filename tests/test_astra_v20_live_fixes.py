"""Live workflow regressions using isolated DEMO workspaces and scripted writers."""
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from operator_ai import (
    ads_intent, agent, api_ops, chat_capture, claim_check, client_memory, copy_gate,
    db, export_clean, fallback, guardrails, job_noun, llm, member_context, profile_fields,
    reporting, request_scope, sites, studio, tenancy, vslfunnel, workers,
)
from tests.audit596_kit import A, me, model, turn
from tests.exec_fakes import tenant
from tests.test_astra_v13_p0 import demo  # noqa: F401
from tests.test_chat_media_edits import chat, photo  # noqa: F401
from tests.test_f145b_ad_set_confirm import Turn, env  # noqa: F401

WEB = Path(__file__).parents[1] / "web" / "src"
AUDIT = "Audit this ad creative and CSV performance data — what's our exact ROAS and what single change should we test first?"
HOOKS = "Our Meta Ads are at £18 CPL with 0.8% CTR on a £2,800 offer — write 3 new hooks to fix the CTR."


@pytest.mark.parametrize("ask", [AUDIT, "Review the ad creative I asked you to make", "Inspect the CSV and calculate ROAS"])
def test_read_only_ads(ask):
    assert not ads_intent.wants(ask)
    assert agent.plan(ask + "\n[Attached ad creative]", None, {})[1] == "file_question"
    assert ads_intent.wants("Review these and also generate new ads")


def test_audit_with_sheet_and_image(chat, monkeypatch):
    model(monkeypatch, "Test a clearer call to action first.")
    monkeypatch.setattr(llm, "real_available", lambda: True)
    monkeypatch.setattr(llm, "vision", lambda *a, **k: "TEXT ON IMAGE:\nTry the DEMO workshop")
    monkeypatch.setattr(agent, "_render_ad_set", lambda *a, **k: pytest.fail("render during audit"))
    image = chat.post(A + "/uploads?review=true&name=DEMO.png", content=photo((88, 55, 55))).json()["id"]
    data = b"Angle,Spend (GBP),Revenue (GBP)\nFirst_Test,1200,7500\nSecond_Test,1800,0\n"
    sheet = chat.post(A + "/uploads?name=DEMO.csv", content=data).json()["id"]
    reply = turn(chat, AUDIT, attachments=[image, sheet])[1]["text"]
    assert re.search(r"2\.50?x", reply) and "1,800" in reply and "£0 revenue" in reply
    assert "Second Test" in reply and "Second_Test" not in reply and "Starting your ads" not in reply


def test_small_paid_chat_batch_requires_consent(env, monkeypatch):
    monkeypatch.setattr(agent, "_render_credits", lambda: 11)
    t = Turn()
    t.raw_text = "Create ads"
    assert agent._render_ad_set(t, "s", "v20", env["user"], chat=True)["awaiting_confirm"]
    assert not env["started"]


@pytest.mark.parametrize("raw,expected", [("£2,200 knee", "2200"), ("$500 kit", "500"),
                                           ("€1,500 kitchen", "1500"), ("£5k", "5000"), ("£5K", "5000")])
def test_word_after_money(raw, expected):
    assert claim_check._allowed_numbers({}, raw) == {expected}


@pytest.mark.parametrize("constraint", ["zero fake guarantees", "without any unrealistic guarantees", "omit money-back guarantees"])
def test_offer_export(constraint):
    request = "Build a stronger £2,200 knee rehab offer with risk reversal and " + constraint
    assert claim_check.NO_GUARANTEE.search(request)
    md = ("# Offer\nThe price is £2,200.\n## Risk reversal\n_(add your actual guarantee terms, or remove it)_\n"
          "## Extra plays\nState the price early.\n## Next steps\n_(add a real result)_")
    clean = export_clean.clean(claim_check.check(md, member_text=request)[0], own=request)
    assert "£2,200" in clean and "milestone" in clean.split("Risk reversal")[1]
    assert not re.search(r"Extra plays|Next steps|_\(add|State the price", clean)


def test_diagnostic_hooks(demo, monkeypatch):
    calls = model(monkeypatch, '1. “This already generated leads at just £18 each. Want in?”\n\n2. An £18 click.\n\n3. Check your booking page.')
    assert request_scope.purpose(HOOKS) == "hooks"
    reply = turn(demo, HOOKS)[1]["text"]
    assert any("number of hooks" in call["system"] for call in calls)
    assert re.findall(r"(?m)^(\d+)\.", reply) == ["1", "2", "3"]
    assert "Want in" not in reply and "£18" not in reply and "booking page" in reply


def test_atomic_redaction(monkeypatch):
    monkeypatch.setattr(guardrails, "teaches_tactic", lambda text: "bad" if "Invent" in text else "")
    assert guardrails.redact_deceptive("1. “Invent evidence. Want in?”\n2. See how it works.")[0] == "2. See how it works."


@pytest.mark.parametrize("noun", ["word-for-word objection responses", "objections", "follow-up emails"])
def test_counted_script_parts(noun):
    assert job_noun.counted_pieces("Write 3 " + noun)[-1][1] == 3


def test_cold_call_and_loom(demo, monkeypatch):
    calls = model(monkeypatch, "Opener: Hello, is this a good time?\nObjection 1: Too busy — When works?\nObjection 2: Email me — What should I include?")
    reply = turn(demo, "Write a 60-second cold call opener and 3 word-for-word objection responses.")[1]["text"]
    assert "3. " in reply and "When works?" in reply
    assert any("130–150" in c["system"] for c in calls)
    calls = model(monkeypatch, "Hi, I'm Alex. We get 20 to 25% fewer missed appointments. Look at your booking page.")
    reply = turn(demo, "Write a 45s cold Loom script for dentists.")[1]["text"]
    assert "Alex" not in reply and "25%" not in reply and "booking page" in reply
    assert any("100–115" in c["system"] for c in calls)


@pytest.mark.parametrize("claim", ["We get 4-6 extra new patients per month.", "Most clients don't see consistent closes until week 4-6.",
                                  "We see 65-75% capacity.", "You'll get 20 to 25% fewer missed appointments."])
def test_ungrounded_stats(claim):
    assert claim_check.check(claim)[1]


def test_ops_client_and_reporting(demo, monkeypatch):
    u = me(demo)
    with db.use(db.DEMO_DB):
        cid = client_memory.add(u, "DEMO Clinics", research=False)[0]["id"]
        monkeypatch.setattr(api_ops.F, "fs_tasks", lambda *_: [{"client": cid}])
        assert api_ops.fs_tasks(cid, u)[0]["client"] == "DEMO Clinics"
    for period, label in [("month_to_date", "this month"), ("rolling_90d", "last 90 days")]:
        result = str(reporting.total("ad_spend", [], {"kind": period}))
        assert "ad spend" in result and label in result and "ad_spend" not in result


def test_prefill_sync(demo):
    u = me(demo)
    old = {"offer": "Offer: Offer: a 8-week plan", "audience": "Target audience: Audience: runners"}
    assert profile_fields.clean(old) == profile_fields.clean(profile_fields.clean(old)) == {"offer": "an 8-week plan", "audience": "runners"}
    with db.use(db.DEMO_DB):
        workers.put_profile(u["username"], {"offer": "Old plan", "avatar": "Old audience"}, u["username"])
        chat_capture.capture(SimpleNamespace(tid=None), u, "Our offer is an 8-week recovery plan for runners in York.", None)
        p = member_context.profile(u)
        assert "recovery" in p["offer"] and p["avatar"] == "runners in York"
        assert vslfunnel.prefill(u, "Build a funnel for DEMO Clinic")["who"] == "runners in York"
    assert not vslfunnel.parse_free("Build a funnel for Red Kite", brand="Red Kite").get("who")


def test_retention_arithmetic(demo):
    ask = "My client is panicking in week 3 because they've spent £1,500 and only closed 1 deal at £2,200. Write the exact WhatsApp message to calm them down."
    reply = turn(demo, ask)[1]["text"]
    assert all(x in reply for x in ("£1,500", "£2,200", "£700", "1.47x", "before other costs")), reply
    assert "most clients" not in reply.lower()
    assert not request_scope.retention_message(ask.replace("£2,200", "$2,200"))


def test_memory_calculation_and_cadence():
    assert chat_capture.facts("I spend £50 a day on ads and get 3 leads a day. What's my CPL?") == {}
    for ask in ("My daily ad budget is £50.", "I spend £50 a day on ads.", "My ad budget is £50 per day."):
        assert chat_capture.facts(ask)["budget"] == "Budget: £50/day"
    f = chat_capture.facts("Our offer is CAD 2,500 with a USD 800/mo ad budget")
    assert "offer" not in f and "CAD 2,500" in f["price"] and "USD 800/mo" in f["budget"]
    assert "physio clinics" in chat_capture.facts("We help physio clinics get bookings.")["audience"]


def test_funnel_quality_gate(monkeypatch):
    from tests.test_vslfunnel import _build
    from operator_ai import paused_builds
    monkeypatch.setattr(paused_builds, "needs_confirm", lambda action: 0.0)
    monkeypatch.setattr(llm, "budget_zero", lambda: True)
    with tenancy.use(tenant()):
        f, _ = _build()
        m = sites._meta(f["slug"])
        m["copy"]["who"] = m["copy"]["brand"]
        m["copy"]["headline"] = "We help DEMO North with Offer: a 8-week plan"
        qa = vslfunnel.qa_score(m)
        assert qa["score"] < 85 and qa["grade"] == "blocked" and qa["hard_fails"]
    assert copy_gate.hard_fails("where Audience: runners could help")


def test_studio_and_queue():
    assets = studio._assets("ads", {"audience": "Audience: nurses in Bath", "outcome": "Book a consultation for £150"})
    assert all(studio.review(a)["rubric"] == "Ad copy" for a in assets[:3])
    meta = {"studio": "ads", "prospect_facing": True, "offer_price": "£150"}
    assert not guardrails.check_item(meta, "Ad", assets[0]["body"])["blocked"], guardrails.check_item(meta, "Ad", assets[0]["body"])
    assert guardrails.check_item(meta, "Ad", "Earn £150 per week!")["blocked"]
    assert guardrails.check_item(meta, "Ad", "Book for £250.")["blocked"]
    assert profile_fields.clip_words("A complete word before truncation", 14) == "A complete…"


def test_stage_and_workspace_controls():
    for cue in ("0:00 - open with high energy, big smile", "0:05 – slow your pace, use hand gestures"):
        assert fallback.STAGE.match(cue)
        assert "_(add" not in fallback.fill_placeholders("[" + cue + "]")
    for name in ("Diagnostic", "WebinarOps"):
        source = (WEB / "views" / (name + ".tsx")).read_text()
        assert "<ClientScope" in source and "key={scope.client}" in source and "encodeURIComponent(client)" in source
    formatter = (WEB / "lib/format.ts").read_text()
    assert 'PRODUCT_BRAND = "MBang AI"' in (WEB / "lib/brand.ts").read_text()
    assert 'productAgent = "MBang AI"' in formatter
    assert '[productAgent.toLowerCase().replace(/ /g, "_")]: productAgent' in formatter
    assert 'last?.kind !== "ordered"' in (WEB / "components/agent.tsx").read_text()
    assert "metricWords(asText(x))" in (WEB / "components/OpsKit.tsx").read_text()


def test_saved_offer_consistent_across_formats(demo):
    from io import BytesIO
    from zipfile import ZipFile
    from operator_ai import mbang
    user = me(demo)
    request = "Build a stronger £2,300 kitchen fitting offer with risk reversal and no fake guarantees."
    body = ("# Kitchen fitting\n\nYou need to raise the price first so the math works.\n\n"
            "Our price is £2,300.\n\n## Risk reversal\n\n_(add your actual guarantee terms, or remove it)_\n"
            "## Extra plays\nState the price early.\n## Next steps\n_(add an example)_")
    with db.use(db.DEMO_DB):
        did = mbang.save(user["username"], "offer", "Kitchen fitting", request, body, [], {"ai": True}, None, True)
        inline = agent.build_inline([{"id": did}], ask=request)
    route = f"/api/mbang/deliverables/{did}/"
    with ZipFile(BytesIO(demo.get(route + "docx").content)) as doc:
        word = doc.read("word/document.xml").decode()
    for value in (inline, demo.get(route + "md").text, demo.get(route + "print").text, word):
        assert "£2,300" in value and "milestone" in value
        assert not re.search("raise the price|Extra plays|State the price|Next steps|add your actual", value)


def test_selected_client_prefills(demo, monkeypatch):
    from operator_ai import bottleneck_scan
    user = me(demo)
    with db.use(db.DEMO_DB):
        cid = client_memory.add(user, "DEMO Hill", research=False)[0]["id"]
        client_memory.set_fields(user, cid, {"offer": "Old plan", "audience": "Old market"})
        chat_capture.capture(SimpleNamespace(tid=None), user, "Our offer is a £950 8-week plan for runners in Bath. My daily ad budget is £45.", cid)
        with member_context.for_saved_client(user, cid):
            p = member_context.profile(user)
            assert "8-week plan" in p["offer"] and p["avatar"] == "runners in Bath"
            assert p["budget"] == "£45/day" and p["price"] == "£950"
    scopes = []
    monkeypatch.setattr(bottleneck_scan, "gather", lambda *_: scopes.append(member_context.FOR_CLIENT.get()) or {})
    monkeypatch.setattr(bottleneck_scan, "form_input", lambda *_: {"label": "DEMO"})
    assert demo.get("/api/diagnostic/prefill", params={"client": cid}).status_code == 200
    assert demo.get("/api/diagnostic/prefill").status_code == 200
    assert scopes == [cid, None]
    assert demo.get("/api/diagnostic/prefill?client=cl_missing").status_code == 404
    assert demo.get("/api/prefill/webinar_ops", params={"client": cid}).json()["fields"]["title"] == "DEMO Hill webinar"
    assert demo.get("/api/prefill/webinar_ops?client=cl_missing").status_code == 404


def test_webinar_offer_label_stays_out_of_public_topic():
    from operator_ai import webinarrun
    fields = webinarrun.parse_free("Run a webinar on improving invoicing for shop owners for our offer: Monthly accounts")
    assert fields["offer"] == "Monthly accounts"
    assert fields["who"] == "shop owners"
    assert "offer:" not in fields["topic"]
