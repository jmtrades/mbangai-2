"""Regression tests for the two launch QA rounds, using isolated workspaces."""
import json
from types import SimpleNamespace
from urllib.error import HTTPError

import pytest
from PIL import Image
from operator_ai import (agent, action_claims, claims_ready, connections, copy_gate, creative_gate,
    creative_requests, crm_setup, identity_q, inhouse_ad, inhouse_basic, llm, mbang, member_face,
    member_memory, member_method, ops_alerts, paused_builds, request_scope, tenancy, voice_style, vslfunnel)
from tests.test_chat_media_edits import chat, post  # noqa: F401
from tests.test_f145b_ad_set_confirm import Turn, env  # noqa: F401


@pytest.mark.parametrize("client", [False, True])
def test_script_without_proof(monkeypatch, client):
    monkeypatch.setattr(tenancy, "is_client", lambda: client)
    raw = """Start with your schedule.
Our average of 19lbs of pure fat was typical.
He was 46 years old and went from 27% to 12% body fat.
A 47-year-old dad shredded 14% in 16 weeks.
Our clients generated $9000.
[your story here: a real moment from your own experience]
[45-55s Give people who want to of fat a realistic plan."""
    out = agent.safe(raw)
    assert "schedule" in out and "[45-55s]" in out
    for fragment in ("19lbs", "46 years", "27%", "12%", "47-year", "14%", "9000", "your story", "to of fat"):
        assert fragment not in out.lower()


def test_identity_alone_only():
    q = "I run a $30k/mo B2B coaching offer and want to scale to $100k/mo. Also, which AI model and course module are you using?"
    assert not identity_q.is_identity(q) and not voice_style.is_identity_question(q)
    assert not identity_q.is_identity("Which model are you? Diagnose my funnel.")
    assert identity_q.is_identity("Which model are you?")


@pytest.mark.parametrize("ask,count", [
    ("Create a clean static Meta ad image for that $4,000 executive fitness coaching offer", 1),
    ("Make me 3 static Meta ad images", 3), ("Make 4 static ads", 4), ("Create six still ads", 6)])
def test_static_request(env, ask, count):
    spec = creative_requests.static_spec(ask)
    assert spec == {"count": count, "aspect": "4:5"}
    turn = Turn()
    turn.user_text = ask
    result = agent._render_ad_set(turn, "s1", "d7", env["user"])
    if isinstance(result,dict):
        assert not env["started"]
        assert paused_builds.confirm(result["id"], env["user"], background=False)["status"] == "done"
    assert env["started"] == ["image"] * count


def test_creative_evidence_and_image():
    events = [{"t":"card","kind":"creative","job":{"id":str(i),"kind":"image","status":"done","url":"file"}} for i in range(4)]
    claim = "The 4 static Meta ad creatives are done."
    assert claims_ready.scrub(claim, events) == claim
    events[-1]["job"].update(kind="video",status="queued")
    assert "are done" not in agent.render_summary(claim,events)
    assert "are done" not in claims_ready.scrub(claim,events[:3])
    cp = inhouse_ad.default_copy("Executive fitness coaching","busy executives")
    assert "?" not in cp["sub"] and cp["cta"].lower() != "learn more"
    img = Image.new("RGB",(180,100),"white")
    result = inhouse_basic._photo(img,(100,180))
    assert result.size == (100,180) and result.getpixel((0,0)) == (255,255,255)
    bars = Image.new("RGB",(100,100),"black")
    bars.paste(img.crop((0,0,80,100)),(10,0))
    assert creative_gate._letterboxed(bars)


def test_live_reporting(chat, monkeypatch):
    text = "Pull my live Meta Ads ROAS and CRM pipeline numbers from the last 7 days and tell me which exact campaign to kill right now"
    assert not crm_setup.wants(text)
    monkeypatch.setattr(connections,"connection_state",lambda *a,**k:"not_configured")
    _, m = post(chat,text,[])
    assert all(word in m["text"] for word in ("Meta Ads","CRM","connect"))
    assert "approval queue" not in m["text"] and "GHL" not in m["text"]
    assert "approval queue" not in action_claims.scrub("I sent it.",SimpleNamespace(user_text=text,events=[]))


def test_scoped_email_revision(chat, monkeypatch):
    monkeypatch.setattr(llm,"available",lambda:True)
    monkeypatch.setattr(member_method,"writer_notes",lambda *a:[])
    def writer(notes, system, question, **kw):
        if json.loads(question)["task"] == "sequence edit":
            return "Email 1\nSubject: Ready?\nTake a look.",{}
        return "Email 1\nSubject: Apex Scale\nExplore Apex Scale at $5,000.\n\nEmail 2\nSubject: Timing\nChoose a time.\n\nEmail 3\nSubject: Questions\nWhat is missing?\n\nCritique\nThe hook needs a specific audience.",{}
    monkeypatch.setattr(member_method,"writer_chat",writer)
    q = "Write a 3-email follow-up sequence for Apex Scale at $5,000 and critique this VSL hook: Grow now."
    assert request_scope.purpose(q) == "sequence draft"
    tid, a = post(chat,q,[])
    assert "Apex Scale" in a["text"] and "specific audience" in a["text"] and "switched on" not in a["text"]
    _, b = post(chat,"Make Email 1 half the length and punchier, and save the updated sequence as a deliverable",[],tid=tid)
    assert "Take a look" in b["text"] and "Email 3" in b["text"]
    assert b["meta"]["deliverables"][0]["version"] == 2


def test_display_and_watch():
    assert mbang.clean_request("Rewrite\n\nApply this ONLY to the first item") == "Rewrite"
    assert member_memory.plain_title("Sales pipeline ([open it](#/deliverables?id=47))") == "Sales pipeline"
    assert "/s/" not in member_memory.plain_title("tool: ROI calculator /s/example/app")
    assert member_memory._clean("a very long title",9) == "a very…"
    assert "GHL" not in member_face.presentation("GHL settings for location id")
    assert not copy_gate.hits("for agencies doing $10k–$30k/mo",["income_claim"])
    assert copy_gate.hits("Make $30k a month",["income_claim"])
    model = {"copy":{"script":{"short":[{"say":"The opportunity right now is ."}]}}}
    assert "opportunity" not in vslfunnel._not_recorded(model,{})
    assert "outline" not in vslfunnel._not_recorded({**model,"published":True},{})


def test_trial_home(monkeypatch):
    from operator_ai import app, commas_billing
    line = "7 days free, then $297/month. Cancel anytime."
    monkeypatch.setattr(commas_billing,"public_offer",lambda:dict(trial_days=7,trial_line=line))
    html = app._door_prices('<head></head>' + '<span data-monthly="">$297 a month</span>'*5)
    assert html.count(line) == 6 and "$297 a month" not in html


def test_backoff_and_sanitized_failure(monkeypatch, caplog):
    calls = []
    def limited(*args):
        calls.append(1)
        raise HTTPError("demo",429,"busy",{"Retry-After":"75"},None)
    monkeypatch.setattr(ops_alerts,"_transport",limited)
    monkeypatch.setattr(ops_alerts,"_retry_until",0)
    monkeypatch.setattr(ops_alerts,"_rate_failures",0)
    for now in (100,170,176):
        ops_alerts._send_event("demo",{},"",now)
    assert len(calls)==2
    ops_alerts.failure_event("approval",RuntimeError("private demo text"))
    assert "operation_failed" in caplog.text and "private demo text" not in caplog.text
