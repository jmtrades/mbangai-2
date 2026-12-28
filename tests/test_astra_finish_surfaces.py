from pathlib import Path
import re
import pytest
from operator_ai import member_face, export_clean, full_build, static_review, workspace, provenance, ad_design


def test_ads_and_export():
    assert "offer" in ad_design.LAYOUT_NAMES["mockup"]
    shots=[{"t":x} for x in ("0-5s","5-12s","20-35s")]
    md=full_build._video_md({"length_s":35,"shots":shots})
    assert "12-35s" in md
    raw="DEMO programme's plan [cut: unsupported] [claim removed] (add booking link)"
    for txt in (export_clean.clean(raw),export_clean.title(raw)):
        assert not re.search("programme|cut:|claim removed|add booking link",txt,re.I)
    assert "v2" in export_clean.versioned({"meta":{"version":2},"created":123},md)


def test_review_sales_webinar():
    raw={"setter":"per the SOP, use the course [E1][X3][SCORE] programme.",
         "review":"Use 5-8 minutes or 5-15 minutes.", "webinar":"95% of fitness plans fail. Try this instead."}
    out=str(member_face.clean_draft(raw,video=True))
    assert not re.search(r"SOP|course|\[E|\[X|SCORE|programme|5-8|95%",out,re.I)
    assert "5-15 minutes" in out and "Try this instead" in out
    assert not re.search("course|programme|SOP",str(workspace.TOOLS),re.I)
    assert provenance.OWN=="Proven approach"


def test_image_extraction():
    reading="TEXT ON IMAGE:\nDEMO Drop 15lbs\nIn 90 Days Without Giving Up Family Dinners\nPrice £40. CTR 2%. CPL £15. Show rate 40%."
    row={"image":1,"verdict":"The call to action needs more emphasis.","detail":"DEMO Drop 15lbs",
         "changes":["Increase contrast on the headline.","Move the price next to the call to action."]}
    out,_=static_review._compose({"reviews":[row]},{1:reading},[],asked="Exact headline, price, CTR, CPL, show rate and top 2 fixes")
    assert all(x in out[1] for x in ["Drop 15lbs","Family Dinners","£40","2%","£15","40%","1. Increase","2. Move"])


def test_mini_offline(monkeypatch):
    from operator_ai import minis
    from operator_ai.agents import coach
    monkeypatch.setattr(minis,"get",lambda _:{"id":1,"status":"preview","topics":["hooks"],"max_questions":2,"cta":"DEMO"})
    monkeypatch.setattr(minis,"_session",lambda *_:{"visitor":"DEMO","questions":0})
    monkeypatch.setattr(coach,"run",lambda *a,**kw:{"covered":"no","answer":""})
    write = minis.db.x
    def guard(sql,*args,**kw):
        assert "UPDATE mini_sessions" not in sql
        return write(sql,*args,**kw)
    monkeypatch.setattr(minis.db,"x",guard)
    out=minis.ask("demo","DEMO","How to write a good hook?")
    assert out["left"]==2 and out["show_form"]
    assert "Thinking…" in minis.WIDGET_JS and "btn.disabled" in minis.WIDGET_JS


@pytest.mark.parametrize("page,required,forbidden",[
 ("views/Actions","practice contacts","after scoring a lead"),
 ("views/Crm","practice contact","every change"),
 ("views/Inbox","approve each message","all three are true"),
 ("views/VoiceAgent","stt.installed","Speech is transcribed on this server"),
 ("views/WebinarOps","minutes watched","Columns: minutes, chat_msgs"),
 ("views/Sales","Added to the practice CRM","CRM: {o.routing.crm_contact}"),
 ("components/WebinarRunCard","Scheduled for","Twilio"),
 ("views/Practice","Loading practice calls","Outreach screen"),
 ("views/DayOne","Not measured yet","(Evals)"),
 ("views/Autopilot","pausing a losing ad","OK in Approvals."),
 ("views/AdsOps","Checking ad account","live_ads_enabled"),
 ("views/Coach","Draft · no AI credits used","Built-in version"),
 ("components/VslFunnelCard","private preview link","Your pages already run"),
 ("views/Beyond","Extra tools","original spec"),
 ("components/media","Get your 30/60/90-day plan","Get your first week"),
 ("components/PageComposer","offer","programme"),("views/Calls","offer","programme"),("views/Deck","offer","programme"),
 ("components/askbar","Link copied","Built-in version"),
 ("components/Personalise","badPrice","DEMO-invalid"),
 ("views/MyClients","validSite(site)","not a url"),
 ("components/Customise","!!busy || !text.trim()","Built-in version"),
 ("views/Memory","min-w-0 overflow-x-hidden","overflow-x-scroll"),
 ("views/Agent","watch(15000)","watch(4000)"),
 ("views/OwnerCommand","alive = false",".then(setIt"),
 ("components/BuildPanel","generation.current","for (;;)"),
])
def test_screen(page,required,forbidden):
    text=Path("web/src/"+page+".tsx").read_text()
    assert required in text and forbidden not in text


def test_confirmations():
    for path, labels in {"views/Office":["p.name","x.name"],"views/Workers":["w.name"],
            "components/AgentPlus":["s.title","a.name"],"components/SendingCard":["d.domain?.name"]}.items():
        text=Path("web/src/"+path+".tsx").read_text()
        for label in labels:
            assert any("window.confirm(" in line and label in line for line in text.splitlines())


def test_studio_query_and_fallback(monkeypatch):
    from operator_ai import llm, studio, translate, intent_gate
    from types import SimpleNamespace
    monkeypatch.setattr(llm,"budget_zero",lambda: False)
    monkeypatch.setattr(llm,"available",lambda: True)
    monkeypatch.setattr(llm,"chat",lambda *a,**k: ("**English translation for search engine:** How do I raise attendance?",{}))
    assert translate.translate_query("sv","Hur ökar jag närvaron?") == "How do I raise attendance?"
    assert "programme" not in str(provenance.for_chunk(SimpleNamespace(title="DEMO"))).lower()
    monkeypatch.setattr(llm,"available",lambda: False)
    studio.init()
    catalog = str(studio.catalogue())
    assert "AI rewriting is paused" in catalog and "mock transport" not in catalog
    assert "common mistake" in intent_gate.respond("How should I write hooks?",None)
    assert "DEMO coaches" in intent_gate.respond("Draft a bio for DEMO coaches",None)
