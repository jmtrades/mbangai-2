"""Offline regression coverage for the post-release workflows."""
import re
from types import SimpleNamespace

import pytest

from operator_ai import (
    action_claims, ads_intent, agent, agent_exec, api_ops, api_v3, chat_capture,
    claim_check, client_memory, connections, cost_confirm, db, export_clean,
    grounding, guardrails, job_noun, member_face, office_chat, outreach_loop,
    paused_builds, positioning, profile_fields, reporting, request_scope, signoff,
    told_numbers, turn_evidence, vslfunnel,
)
from tests.audit596_kit import A, me, model, turn
from tests.test_astra_v13_p0 import demo  # noqa: F401
from tests.test_f145b_ad_set_confirm import Turn, env  # noqa: F401


AD = "Write 2 Meta ad primary texts for our £3,750 garden design offer targeting homeowners in York on a £70/day budget."


def test_copy_does_not_buy_media(demo, monkeypatch):
    calls = model(monkeypatch, "1. Make space for a garden you love.\n2. What would you grow in your garden?")
    monkeypatch.setattr(agent, "_render_ad_set", lambda *a, **kw: pytest.fail("unrequested render"))
    assert not ads_intent.wants(AD)
    assert ads_intent.without_media_budget("Homes in York on a £70 a day budget.", AD) == "Homes in York."
    assert agent.plan(AD, None, me(demo))[0]["calls"][0]["scope"] == "inline copy"
    assert job_noun.counted_pieces(AD) == [("Primary text", 2)]
    text = turn(demo, AD)[1]["text"]
    assert "1. Make space" in text and "2. What would" in text
    assert any("advertiser" in c["system"] for c in calls)
    p = ads_intent.profile_for(AD, {"offer": "old", "niche": "old"})
    assert "garden design" in p["offer"] and p["niche"] == "homeowners in York"


@pytest.mark.parametrize("ask", ["Give me five hooks for my ads", "Write 3 Meta ad headlines"])
def test_specialist_copy_does_not_trigger_ad_pack(ask):
    assert ads_intent.copy_only(ask)
    assert not ads_intent.inline_ad(ask)
    assert not ads_intent.wants(ask)


def test_copy_for_ads_keeps_campaign_context_separate():
    ask = "Write the copy for my static ads promoting interior design targeting tenants with a media budget of €60/week"
    assert ads_intent.inline_ad(ask) and not ads_intent.wants(ask)
    p = ads_intent.profile_for(ask, {"offer": "stale", "audience": "other"})
    assert p["offer"] == "interior design" and p["audience"] == "tenants"
    assert ads_intent.without_media_budget("Tenants on €60 a week.", ask) == "Tenants."


def test_ad_copy_feedback_is_not_a_writing_or_render_request():
    ask = "Give me feedback on this ad copy: Our doors are open!"
    assert ads_intent.analysis_only(ask)
    assert not ads_intent.inline_ad(ask) and not ads_intent.wants(ask)


def test_zero_quote_holds_batch(env, monkeypatch):
    monkeypatch.setattr(agent, "_hf_route", lambda user: (True, False, None))
    tr = Turn()
    result = agent._render_ad_set(tr, "s1", "zero", env["user"], chat=True)
    assert result["awaiting_confirm"] and not env["started"]
    assert tr.cards[-1]["credits"] == paused_builds.get(result["id"])["need"] == 0
    assert cost_confirm.confirm_ad_set(0, 2, chat=True)
    monkeypatch.setattr(agent, "_render_credits", lambda: 0)
    monkeypatch.setattr(agent, "_hf_route", lambda user: (False, False, None))
    assert paused_builds.confirm(result["id"], env["user"], background=False)["status"] == "done"
    assert len(env["started"]) == 4


@pytest.mark.parametrize("ask", ["Build a 15-second video ad for our coaching offer", "Make me a video ad using my product photo"])
def test_explicit_video(ask):
    assert ads_intent.wants(ask) and ads_intent.video_request(ask)
    assert not ads_intent.video_request(ask + " script")


@pytest.mark.parametrize("amount", ["£2,200", "€500", "$1,200"])
@pytest.mark.parametrize("word", ["knee", "kit", "kitchen", "marketing", "members"])
def test_price_boundary(amount, word):
    request = f"our {amount} {word} service"
    number = amount[1:].replace(",", "")
    assert positioning.member_numbers({}, request) == {float(number)}
    assert positioning._fig_num(request) == float(number)
    assert claim_check._allowed_numbers({}, request) == {number}
    for regex in (turn_evidence._RAW, outreach_loop._MONEY, vslfunnel._MONEY_RX, told_numbers._AMT):
        assert re.search(regex, request)[0] == amount
    sentence = f"The price is {amount}. That's the investment."
    assert positioning.facts_guard(sentence, {}, request=request)[0] == sentence


def test_offer_resources():
    ask = "Improve our £2,250 knee recovery programme with three practical bonuses"
    profile = {}
    positioning.offer_terms("", ask, profile)
    assert profile["price"] == "£2,250"
    for invented in ("member portal", "online portal", "client portal", "Slack channel", "Discord server"):
        md = export_clean.offer_copy("The price is £2,250.\nAccess to the " + invented, ask)
        assert "£2,250." in md and invented not in md and "## Bonuses" in md
        assert len(re.findall(r"(?m)^\d+\. ", md)) == 3
        assert export_clean.offer_copy(md, ask) == md
    assert positioning.member_numbers({"price": "£5K"}) == {5000}


def test_pricing_comparison(demo, monkeypatch):
    ask = "Should we charge a flat £2,000/month retainer or £1,500 setup + 20% of added revenue? Give me pros, cons and exact math if we add £15k/mo."
    assert office_chat._own_figures(ask)
    assert not office_chat._own_figures("Give me our Stripe revenue report")
    model(monkeypatch, "Compare the monthly retainer with the first month's setup and share.")
    out = turn(demo, ask)[1]["text"]
    assert "retainer" in out and "Pipeline:" not in out and "Stripe" not in out


def test_cross_channel(demo, monkeypatch):
    ask = "Write a 3-touch no-show recovery sequence (1 SMS immediately, 1 email 2 hours later, 1 WhatsApp tomorrow) for mechanics"
    assert not job_noun.is_sms_sequence(ask)
    model(monkeypatch, "SMS immediately: Shall we rebook?\nEmail 2 hours later: Pick a time.\nWhatsApp tomorrow: Still interested?")
    out = turn(demo, ask)[1]["text"]
    assert all(s in out for s in ("SMS", "Email", "WhatsApp"))


def test_booking_coaching():
    tr = SimpleNamespace(raw_text="40 leads, 18 book calls, 6 show up. Fix my show rate.", events=[], user_text="")
    sample = '1. Instant confirmation: “Your call is booked. Reply YES to confirm. Reply RESCHEDULE to change.”'
    assert action_claims.scrub(sample, tr) == sample
    assert "I booked" not in action_claims.scrub("I booked your appointment.", tr)


@pytest.mark.parametrize("prefix", ["For", "Update for", "Quick update for"])
@pytest.mark.parametrize("kind", ["main", "new", "current", "core", "primary", "flagship", "updated"])
def test_workspace_update(prefix, kind):
    facts = chat_capture.facts(f"{prefix} North Clinic: our weekly ad budget is £900/week and our {kind} offer is a £2,400 6-week recovery package for runners in Bath.")
    assert "£900/week" in facts["budget"] and "£2,400" in facts["price"]
    assert "6-week recovery" in facts["offer"] and "Bath" in facts["location"]


def test_client_facts_and_brief(demo):
    user = me(demo)
    with db.use(db.DEMO_DB):
        cid = client_memory.add(user, "DEMO North", research=False)[0]["id"]
        assert api_v3.prefill("ads_brief", user, cid)["brief"] == ""
        chat_capture.capture(SimpleNamespace(tid=None), user, "Quick update for DEMO North: our weekly ad budget is £900/week and our main offer is a £2,400 6-week recovery package for runners in Bath.", cid)
        assert "recovery package" in api_v3.prefill("ads_brief", user, cid)["brief"]
    thread = demo.post(A + "/threads", json={"for_client": cid}).json()["id"]
    assert demo.get(f"{A}/threads/{thread}").json()["for_client"] == cid
    assert member_face.scrub_run_output({"for_client": cid, "text": cid}) == {"for_client": cid, "text": "Client"}
    result = demo.get(A + "/memory/all?client_id=" + cid)
    assert result.status_code == 200
    items = str(result.json()["items"])
    assert all(value in items for value in ("900/week", "2,400", "Bath", "recovery package"))
    assert demo.get(A + "/memory/all?client_id=cl_nonexistent").status_code == 404


def test_counted_sections_preserve_paragraphs():
    output = request_scope.complete_sections(
        "**Primary text 1**\nGet started.\nTalk to us.\n**Primary text 2**\nView options.\nApply today.", [("Primary text", 2)])
    assert output == "1. Get started.\nTalk to us.\n\n2. View options.\nApply today."
    output = request_scope.complete_sections(
        "Follow-up emails\n1. First\n2. Second\nObjection responses\n1. Third\n2. Fourth\n3. Fifth",
        [("Follow-up email", 2), ("Objection response", 3)])
    assert "2. Second" in output and "3. Fifth" in output


def test_script_structure(demo, monkeypatch):
    assert job_noun.counted_pieces("Give me 2 follow-up emails and 3 objection responses.") == [("Follow-up email", 2), ("Objection response", 3)]
    calls = model(monkeypatch, "1 Opener\nIs now a good time?\n3 Objection response\n1. When works?\n2. What else?\n3. Which day?")
    out = turn(demo, "Write a 1-minute cold call opener and 3 word-for-word objection responses.")[1]["text"]
    assert any("130–150" in c["system"] and "one line per item" not in c["system"] for c in calls)
    assert "1 Opener" not in out and "3 Objection" not in out and "3. Which day?" in out
    assert "words" not in claim_check.public_copy("Loom Script (45 seconds – 108 words)\nHello there.", "", [])
    assert "added consistent" not in claim_check.generated("The clinics we work with had referrals but still added consistent patients.")


@pytest.mark.parametrize("name", ["[Your Name]", "[Name]", "[First Name]"])
@pytest.mark.parametrize("intro", ["Hi, it's", "Hey, this is", "Hello, I’m"])
@pytest.mark.parametrize("place", ["from here in York", "at North Studio", "with Green Homes"])
def test_natural_intro(name, intro, place):
    clean = signoff.clean_slots(f"{intro} {name} {place}. Quick question.")
    assert place in clean and "[" not in clean and intro not in clean


@pytest.mark.parametrize("verb", ["adds", "hits", "generates", "reached", "adding"])
def test_inflected_lift(verb):
    assert "500" not in guardrails.strip_result_promises(f"Our plan {verb} an extra £500/month in revenue.")


@pytest.mark.parametrize("metric", ["0.8% click", "1.2% click-through rate", "2% of leads book", "2.5x ROAS"])
def test_ad_metrics(metric):
    assert metric not in claim_check.public_copy(f"Only {metric}?", "", [], hooks=True)


def test_quotes_and_labels():
    for mode in ("chat", "prospect"):
        assert "Want in?" not in claim_check.check('1. "This ad already generated leads at just £18 each. Want in?"', mode=mode)[0]
    for clean in (member_face.scrub, export_clean.clean):
        assert "built-in version" not in clean("Built-in version for your use").lower()


def test_previews():
    for n in range(4, 46):
        s = profile_fields.clip_words("New plan (weekly cycle for new customers) to try first", n)
        assert len(s) <= n and s.count("(") == s.count(")")
    for noun in ("11-week", "18-day", "hour-long", "honest"):
        assert profile_fields.clean({"offer": "a " + noun})["offer"] == "an " + noun
    assert profile_fields.clean({"offer": "an sports plan"})["offer"] == "a sports plan"


def test_report_language():
    view = api_ops.operational_view({"unknowns": ["week_to_date.book_rate", "today.ad_spend"], "rate": reporting.rate(None, None, "calls")})
    assert view["unknowns"] == ["Week-to-date book rate", "Today ad spend"]
    assert "numerator" not in view["rate"]["reason"]
    report = reporting.build_report("cl_43d20a9", [], "2026-11-10T12:00:00Z", "UTC")
    rows = reporting.sheet_rows(report, "today", "North Clinic")
    assert rows and all(r[1] == "North Clinic" and "_" not in r[2] for r in rows)


def test_docx_rewrite():
    body = "## Target Audience\n\n## Notes\nResults are not promised; language must remain compliant and realistic at all times.\n## Plan\nStart today."
    out = grounding.clean_rewrite(body, "Target Audience: busy UK professionals")
    assert "busy UK professionals" in out and "Start today." in out and "## Notes" not in out and "compliant" not in out


def test_crm_question():
    from operator_ai import exec_hub
    ask = "Compare the options and tell me whether I can connect GHL."
    assert agent_exec.connection_question(ask)
    assert agent_exec.fast(ask, None, {"role": "owner"}) is None
    assert not agent_exec.connection_question("Connect my CRM")
    exec_hub.load_areas()
    assert (exec_hub.AREAS["ghl_full"]["live_note"] + connections.CONN["ghl"]["how"]).count(connections.GHL_POLICY_TEXT) == 1


@pytest.mark.parametrize("clean", [agent.safe, member_face.scrub, member_face.clean_draft, export_clean.clean, member_face.displayed])
def test_unstructured_report_text(clean):
    link = "https://mbangai.com/s/demo-clinic/watch"
    text = clean("Built-in version for cl_3019ec72b0 has today.ad_spend, today.leads and week_to_date.show_rate. "
                 "The numerator has no record. abc1234ftb:4-14 " + link)
    assert link in text
    assert not re.search(r"(?i)built-in version|cl_|today\.|week_to_date|numerator|abc1234ftb", text)
    assert "ad spend" in text and "show rate" in text


def test_rewrite_document_turn(demo, monkeypatch):
    from io import BytesIO
    from zipfile import ZipFile
    buf = BytesIO()
    with ZipFile(buf, "w") as doc:
        lines = ["Getting started", "Target Audience: busy UK professionals", "Timeline: two days"]
        body = "".join(f"<w:p><w:r><w:t>{s}</w:t></w:r></w:p>" for s in lines)
        doc.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                     '<w:body>' + body + '</w:body></w:document>')
    upload = demo.post(A + "/uploads", params={"name": "DEMO-brief.docx"},
                       headers={"Content-Type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"},
                       content=buf.getvalue())
    assert upload.status_code == 200
    model(monkeypatch, "## Target Audience\n\n## Notes\nResults are not promised; language must remain compliant and realistic at all times.\n## Timeline\nTwo days.")
    text = turn(demo, "Rewrite this onboarding document to be client-ready.", attachments=[upload.json()["id"]])[1]["text"]
    assert "busy UK professionals" in text and "compliant" not in text and "Notes" not in text


def test_short_opener_expansion(demo, monkeypatch):
    def answer(system, user, json_mode):
        if "too short" in system:
            opening = " ".join(["Can I ask about your current process for new project enquiries?"] * 12)
            return f"Opener\n{opening}\nObjection Responses\n1. Not now.\n2. Monday?\n3. Tomorrow?"
    model(monkeypatch, "1 Opener\nCan we talk?\n3 Objection response\n1. Not now.\n2. Monday?\n3. Tomorrow?", chat=answer)
    text = turn(demo, "Write a 60-second cold call opener and 3 word-for-word objection responses for architects.")[1]["text"]
    assert 130 <= len(text.split("Objection")[0].split()) <= 150 and "3. Tomorrow?" in text


def test_connection_comparison_turn(demo, monkeypatch):
    model(monkeypatch, "Compare on price and the workflows your team uses. You can connect your CRM in Connections.")
    text = turn(demo, "Can I connect GHL and how does it compare with a spreadsheet?")[1]["text"]
    assert "Compare on price" in text and "GHL" not in text


def test_ops_visibility_after_router_import():
    # This module imports the Ops router before the app during collection.
    from operator_ai.app import client_path_ok
    assert client_path_ok("/api/ops/reporting")
    for owner_path in ("errors", "grok-parity", "ai-budget"):
        assert not client_path_ok("/api/ops/" + owner_path)
