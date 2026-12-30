"""PR 74 v16. All writes stay in isolated DEMO stores."""
from types import SimpleNamespace
import json

import pytest
from operator_ai import (agent, agent_memory, agent_methodlab, agent_research, advice_math,
                         chat_capture, claim_check, claim_clean, client_memory, coach_fix,
                         db, guardrails, inhouse_ad, llm, mbang, member_context, member_face,
                         member_memory, memory_recall, ops_features, output_guard, request_scope,
                         scenario_math, sites, studio, thread_followups, told_numbers, tools_builder,
                         webinar_copy)
from operator_ai.roles import core
from tests.audit596_kit import A, me, turn
from tests.test_astra_v13_p0 import demo  # noqa: F401
from tests.test_astra_v14_pr72 import HEADLINE, READING
from tests.test_chat_media_edits import chat, photo  # noqa: F401


def test_mini_app_edit_never_changes_webinar(demo):
    u = me(demo)
    with db.use(db.DEMO_DB):
        first = agent.new_thread(u)
        second = agent.new_thread(u)
        page = sites.build("webinar", u, "Learn to draw", "DEMO Drawing", thread_id=first)
        before = sites._meta(page["slug"])
        assert sites.edit_target(u, second) is None
        spec = tools_builder.build(u, "Build a pottery studio calculator with monthly spend and estimated leads", second)
        assert sites.edit_target(u, second)["slug"] == spec["slug"]
        assert "pottery" in json.dumps(spec).lower()
        assert "spend / cpl" in json.dumps(spec)
        answer = []
        t = SimpleNamespace(tid=second, user_text="Change the main headline on that page", say=answer.append)
        agent.TOOLS["funnel_edit"](t, 1, {}, u)
        assert "mini-app" in answer[0]
        assert sites._meta(page["slug"]) == before


@pytest.mark.parametrize("ask", ["What does the headline say?", "Read the exact headline word for word"])
def test_unlabelled_image(chat, monkeypatch, ask):
    monkeypatch.setattr(llm, "vision", lambda *a, **k: READING.replace("Headline: ", ""))
    monkeypatch.setattr(llm, "real_available", lambda: True)
    fid = chat.post(A + "/uploads?review=true&name=DEMO.png", content=photo((55,55,55))).json()["id"]
    tid, m = turn(chat, ask, attachments=[fid])
    assert HEADLINE in m["text"]
    assert HEADLINE in chat.get(f"{A}/threads/{tid}").json()["messages"][-1]["text"]


@pytest.mark.parametrize("ext", ["txt","md","docx","pdf"])
def test_read_brief(chat, ext):
    data = ("Headline: " + HEADLINE + "\nOffer: DEMO").encode()
    if ext == "docx":
        from tests.test_opus_v7_docx import docx, p
        data = docx(p("Headline: " + HEADLINE))
    if ext == "pdf":
        from tests.test_ah_pdf_decks import pdf
        data = pdf([["Headline: " + HEADLINE]])
    fid = chat.post(A + "/uploads?name=DEMO." + ext, content=data).json()["id"]
    _, msg = turn(chat, "Read this brief and quote the exact headline", attachments=[fid])
    assert HEADLINE in msg["text"]
    assert "review_work" not in str(msg["meta"]["events"])


def test_angle_compare(chat):
    data = b"Angle,Spend (GBP),Leads,Revenue (GBP)\nClay,120,4,750\nGlaze,60,1,0\n"
    upload = chat.post(A + "/uploads?name=DEMO.csv", content=data).json()
    assert upload["rows"] == 2 and upload["columns"] == 4
    reply = request_scope.csv_report(data.decode())
    for x in ("Clay", "Glaze", "30.00", "60.00", "6.25x", "0.00x"):
        assert x in reply


@pytest.mark.parametrize("date", ["Thursday 21 January 2027, 7pm", "Friday, January 22, 2027 at 8:00 pm", "2027-01-21"])
def test_date(date):
    assert webinar_copy.clean(date, "") == "date to be confirmed"
    assert webinar_copy.clean(date, date) == date
    assert "who want" not in webinar_copy.clean("People who want date: " + date, "")


@pytest.mark.parametrize("bad", ["house rule (ours, not from his SOPs)", "esbupucpql:545-615", "0ayitm2bhk:118-124",
                                 "template draft","Template copy","on the offer's method","GHL","GoHighLevel","HighLevel",
                                 "Higgsfield", "Kling", "Claude", "GPT", "Grok", "Anthropic", "OpenAI", "xAI", "ffmpeg",
                                 "Jeremy Haynes", "Haynes", "SOP", "SOPs","programme","[E1]","[S2]","[method]"])
def test_member_surfaces(bad):
    for key in ("why", "earlier_sequence", "purpose", "guidance", "rules", "recommended_timing", "subtitle", "text"):
        result = member_face.displayed({key: "DEMO " + bad})[key]
        assert bad.lower() not in result.lower()
    assert bad.lower() not in member_face.public_html("<p>DEMO " + bad + "</p>").lower()


@pytest.mark.parametrize("verb", ["renamed", "rebranded", "changed"])
def test_client_contradiction_and_boundaries(demo, verb):
    u = me(demo)
    with db.use(db.DEMO_DB):
        name = u["username"]
        cid = client_memory.add(u, "DEMO Studio", research=False)[0]["id"]
        member_memory.save(name, "fact", "Offer: OwnerSecretBrand", "auto", None, "offer")
        token = member_context.FOR_CLIENT.set(cid)
        try:
            t = SimpleNamespace(user=u, tid=None)
            chat_capture.capture(t, u, "Our offer is Old Summit", cid)
            chat_capture.capture(t, u, "Our founder is Sam and our team has 3 setters", cid)
            t.user_text = f"Update: we {verb} our flagship offer to Apex Summit and raised the price to £2,400/month"
            saved = chat_capture.capture(t, u, t.user_text, cid)
            assert set(saved) >= {"offer", "price"}
            recalled = chat_capture.recall(u,"What is our offer, cost, founder and team?",cid)
            for v in ("Apex Summit", "£2,400/month", "Sam", "3 setters"):
                assert v in recalled
            for result in (advice_math.numbers_block(name), memory_recall.answer(u), member_memory.constraints(name),
                           member_memory.recall_answer(name), core.memory_facts(name), core.memory_lines(name),
                           core._biz_name(), agent_memory.context(name), coach_fix._member_text(t)):
                assert "OwnerSecretBrand" not in str(result) and "Old Summit" not in str(result)
        finally:
            member_context.FOR_CLIENT.reset(token)
        assert "OwnerSecretBrand" in chat_capture.current(name)["offer"]


@pytest.mark.parametrize("ask", ["Write a VSL hook and 3 cold DM openers", "Write a 60-second Loom outreach script for a dental clinic owner",
                                  "Give me 2 hooks plus a headline", "Review the brief and draft a sales script",
                                  "Draft a caption and a landing page", "Make a custom ad script specific to this offer"])
def test_custom_writing(ask):
    assert agent_methodlab.fast(ask, None, {}) is None


def test_inline_drafts():
    assert thread_followups.inline_edit("Now rewrite this headline to be punchier: 'Get more bookings today'",None)
    assert thread_followups.inline_edit("Make it half as long and warmer",{"text":"Subject: DEMO audit\nYour audit is ready."})
    assert not thread_followups.inline_edit("Edit that page",{"text":"Subject: Other"})


@pytest.mark.parametrize("price,amount", [("close on £2,500 upfront plus £1,000/month",3500),("close on £2,500",2500),("£200 up front and £300 per month",500)])
def test_first_payment(price, amount):
    assert scenario_math.numbers(price)["price"] == amount


def test_short_followup(demo):
    tid, m = turn(demo,"help")
    assert turn(demo,"?",tid)[1]["text"] != m["text"]


@pytest.mark.parametrize("promise", ["40% lower CPL", "increase bookings by 25%", "cut CPA by 30%", "3x more bookings",
                                      "2X your calls", "double your leads", "triple your bookings", "quadruple your revenue",
                                      "twice as many clients", "half the CPL", "return covers the fee in the first 30 days",
                                      "pays for itself in weeks", "recoup your investment", "or we don't take the client",
                                      "or you don't pay", "work for free until", "only pay if", "only pay when"])
def test_claims(promise):
    assert promise not in claim_check.generated("Our offer " + promise + ".")
    assert promise not in inhouse_ad.clean(promise)


@pytest.mark.parametrize("dash", ["-","–","—"])
def test_ranges(dash):
    t = "6" + dash + "10 new members in 30 days"
    assert "6" + dash not in guardrails.strip_result_promises(t)
    assert "6" + dash not in claim_clean.cut(t+" for your offer",2,len(t))


def test_niche(demo):
    u = me(demo)
    with db.use(db.DEMO_DB):
        cid = client_memory.add(u, "DEMO Studio", research=False)[0]["id"]
        client_memory.set_fields(u, cid, {"offer":"Pottery", "price":"£137/month"})
        token = member_context.FOR_CLIENT.set(cid)
        try:
            r = core.facts(u["username"],"Write a 15-minute script for B2B at £2,400/mo")
            assert "Pottery" not in str(r) and "2,400" in r["price"]
        finally:
            member_context.FOR_CLIENT.reset(token)


@pytest.mark.parametrize("cta", ["Book a discovery call","Request an audit"])
def test_ads(cta):
    body = str(studio._assets("ads", {"cta":cta,"mechanism":"the plan"}))
    assert cta in body and "free class" not in body and "The the" not in body
    assert "£137/month" in inhouse_ad.clean("Just £137/month", price="£137/month")
    assert "one seventy seven" not in told_numbers.fix("Just one seventy seven per month",known="£137/month")
    for suffix in (".co.uk",".com",".io"):
        assert "SwitchTest" not in output_guard.guard("Visit DEMOSwitchTest" + suffix)[0]
    assert "figure" not in member_face.public_html("<p>_(add the real figure)_</p>")


@pytest.mark.parametrize("skill",["webinar","playbook"])
def test_edit_version(demo, skill, monkeypatch):
    u = me(demo)
    with db.use(db.DEMO_DB):
        did = mbang.save(u["username"], skill,"DEMO title","Write a draft","# DEMO\n\nA business idea for beginners.",[],{"ai":True},None,True)
        monkeypatch.setattr(llm,"available",lambda: True)
        monkeypatch.setattr(llm,"chat",lambda *a,**kw: ({"edits":[{"find":"A business idea for beginners.","replace":"A business idea for founders."}]},{}))
        out = mbang.revise(did,"Address founders",u)
        assert "founders" in mbang.deliverable(out["deliverables"][0]["id"])["markdown"]
        assert "beginners" in mbang.deliverable(did)["markdown"]


def test_reporting_empty_and_scope(demo):
    u = me(demo)
    with db.use(db.DEMO_DB):
        cid = client_memory.add(u, "DEMO Report", research=False)[0]["id"]
        assert ops_features.rep_report(u,cid)
        with pytest.raises(ops_features.S.NotFound):
            ops_features.rep_report({"username":"other"}, cid)


def test_search_past_200_and_research_reply(demo):
    u = me(demo)
    with db.use(db.DEMO_DB):
        old = agent.new_thread(u, "Apex Workshop")
        for i in range(203):
            agent.new_thread(u, f"Apex weekly {i}")
        assert old in {t["id"] for t in agent.list_threads(u,q="Apex")}
    assert "Available in March" in agent_research.summary({"answer":"Available in March [1].","sources":[{"host":"example.org"}],"steps":[]})
