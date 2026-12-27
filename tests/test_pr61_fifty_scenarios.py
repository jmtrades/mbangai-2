"""PR 61, section H: the 50 v5 + v6 scenarios, sent through the real chat as the owner, as a student and as a member who signed up. Offline, no model.
Every reply, step and card is also checked for internal markers, lesson lines, vendor names and holes. Paid or slow builds are recorded, not run."""
import json
import re

import pytest
from operator_ai import agent, llm
from tests.test_chat_media_edits import chat, post  # noqa: F401
from tests.test_opus_master_qa_v6 import ADSETS, SLANG
from tests.test_opus_v5_call_excerpt import INLINE, LABELLED, UNLABELLED
from tests.test_opus_v5_objection import SPOUSE
from tests.test_opus_v5_routing import LIVE as DM
from tests.test_opus_v5_scenario import LIVE as WHATIF

HEAVY = {"creative", "build", "webinar", "full_build", "meta_make_run"}
BUILDS = HEAVY | {"site_build"}
LEAK = re.compile(r"\[\s*(?:rewrite|cut|slot|add proof|claim removed)\b|From your programme|Related in your programme|Your the\b|(?-i:\bSOPs?\b)|\bwith we\b|goes here|EVIDENCE \(only|DETERMINISTIC|"
                  r"Method layer|Enrichment layer|ref_sales_line|reference \d{2,}|higgsfield|\bkling\b|elevenlabs|gohighlevel|fly trap|lucidchart|META_APP|\bwith\s+[.?!]", re.I)
FAILED = "I couldn't complete this answer"


class R:
    def __init__(self, tools, m): self.tools, self.m, self.text = tools, m, m["text"]; self.blob = m["text"] + json.dumps(m["meta"].get("events"), ensure_ascii=False)
    def has(self, *words): return all(w.lower() in self.blob.lower() for w in words)
    def only(self, *t): return set(self.tools) == set(t)
    def none(self, *t): return not set(self.tools) & set(t)
    def quiet(self): return self.none(*BUILDS)   # nothing was built, rendered or launched
    def order(self, *words): at = [self.blob.lower().find(w) for w in words]; return min(at) >= 0 and at == sorted(at)


HOOKS = "Here are 3 hooks.\n\n**Hook 1** \u2014 Your calendar is empty again.\n**Hook 2** \u2014 Most coaches guess at their ads.\n**Hook 3** \u2014 Stop chasing cold leads."
S = [   # (name, messages in one chat, what must be true of the last reply)
    # ---- v5
    ("v5 P0-2 pasted DM", [DM], lambda r: r.quiet() and len(r.text) > 80),
    ("v5 P0-2 reply to a quote", ["what should I reply to this: 'loved your video ad'"], lambda r: r.quiet() and len(r.text) > 60),
    ("v5 P0-2 a real video order", ["make a video ad for my offer"], lambda r: "creative" in r.tools),
    ("v5 P0-3 what-if", [WHATIF], lambda r: r.has("$26,250", "5.25", "4.4x") and "\u00a3" not in r.text),
    ("v5 P0-3 part of the numbers", ["what if I spend \u00a33k"], lambda r: "isn't connected" not in r.text and "$" not in r.text),
    ("v5 P0-4 Peak Physio", ["Build a clean opt-in + booking funnel page for my client Peak Physio (a London sports physiotherapy clinic offering a \u00a395 injury assessment)."],
     lambda r: "site_build" in r.tools and r.has("Peak Physio") and "tell me in one message" not in r.text),
    ("v5 P0-4 Acme Dental", ["build a landing page for my client Acme Dental (implants from \u00a32,500)"], lambda r: "site_build" in r.tools and r.has("Acme Dental") and "tell me in one message" not in r.text),
    ("v5 P0-5 labelled excerpt", [LABELLED], lambda r: r.has("What went well", "Say instead") and "didn't finish" not in r.blob),
    ("v5 P0-5 unlabelled excerpt", [UNLABELLED], lambda r: r.has("What went well", "Say instead") and "didn't finish" not in r.blob),
    ("v5 P0-5 inline excerpt", [INLINE], lambda r: r.has("What went well", "Say instead") and "didn't finish" not in r.blob),
    ("v5 P0-7 cold DM for coaches", ["Write me a cold outreach DM script with an opener and two follow-ups for coaches who want to grow"],
     lambda r: FAILED not in r.text and r.has("opener", "follow-up", "coach")),
    ("v5 P0-8 dental price", ["Write a cold DM for a UK dental implant clinic charging \u00a34,500 per implant"], lambda r: FAILED not in r.text and r.has("\u00a34,500", "dental") and "$" not in r.text),
    ("v5 P0-10 spouse objection", [SPOUSE], lambda r: r.quiet() and "spouse" in r.text.lower() and len(r.text) > 120),
    ("v5 P0-10 too expensive", ["How do I handle 'it's too expensive' on a sales call?"], lambda r: r.quiet() and "expensive" in r.text.lower()),
    ("v5 P1-1 a missing hook", [("assistant", HOOKS), "Rewrite hook 9 to be punchier"], lambda r: "3 hooks" in r.text),
    ("v5 P1-2 dollar goal stays", ["My goal is to scale to $100k/mo in 90 days. What should I focus on first?"], lambda r: "\u00a3" not in r.text),
    ("v5 P1-2 no currency carried over", ["I run a gym in Leeds and charge \u00a3200 a month", WHATIF], lambda r: r.has("$26,250") and "\u00a3" not in r.text),
    ("v5 P1-3 Loom opener", ["Critique this 30-second Loom opener: Hey Sam, I had a look at your clinic's website and spotted one thing on the booking page. Got two minutes to see it?"],
     lambda r: r.quiet() and not re.search(r"5-15|5\+ min", r.text)),
    ("v5 P1-4 carousel copy", ["Write a 5-slide Instagram carousel about booking more sales calls, with exact slide-by-slide headline + body copy"], lambda r: r.none("creative", "build", "site_build")),
    ("v5 P1-5 bare make ads", ["make ads"], lambda r: r.quiet() and "?" in r.text),
    ("v5 P1-5 what do you remember", ["what do you remember about me"], lambda r: r.quiet() and not ("nothing stored" in r.text.lower() and "you run" in r.text.lower())),
    ("v5 P0-9 ad after a ROAS question", ["My Meta campaigns: A has 0.8 ROAS on $2,000, B has 3.1 ROAS. Kill the losing campaign today and tell me what to scale?",
                                          "Make a clean static Meta ad image for my B2B growth consulting offer"], lambda r: set(r.tools) & {"creative", "build"} and "losing campaign" not in r.blob.lower()),
    # ---- v6
    ("v6 P0-1 video or image", ["Should I make a video or an image ad first?"], lambda r: r.quiet() and len(r.text) > 60),
    ("v6 P0-1 without my face", ["Can I make video ads without showing my face?"], lambda r: r.quiet() and len(r.text) > 60),
    ("v6 P0-1 TikTok or Meta", ["Should I make ads on TikTok or Meta?"], lambda r: r.quiet() and len(r.text) > 60),
    ("v6 P0-2 / C1 pause my ads", ["pause my ads"], lambda r: r.only("meta_pause") and "ads job" not in r.text.lower()),
    ("v6 P0-2 / C1 stop my campaigns", ["stop my campaigns"], lambda r: r.only("meta_pause") and "ads job" not in r.text.lower()),
    ("v6 P0-3 pasted ad sets", [ADSETS], lambda r: r.none("goal", "build") and r.has("ad set a", "ad set d", "4.5")),
    ("v6 P0-3 slang with a CPL", [SLANG], lambda r: r.none("goal", "build") and "$85" in r.text),
    ("v6 P1-1 landing page copy", ["here's my landing page copy: Make a video ad that converts. Start now."], lambda r: r.only("review_work")),
    ("v6 P1-2 short headline", ["critique my landing page headline: Build your funnel fast"], lambda r: r.has("Build your funnel fast") and not re.search(r"\bpaste\b", r.text, re.I)),
    ("v6 P1-3 sales script", ["review my sales script: So tell me, what's stopping you from scaling your ads?"], lambda r: r.only("review_work") and "nothing is blocked" not in r.text.lower()),
    ("v6 P1-4 cold email review", ["review my cold email: Hey, I saw your ads and think we could help you get more clients."], lambda r: r.only("review_work") and "ad script" not in r.blob.lower()),
    ("v6 P1-5 client email", ["write an email to my client saying the ads are live"], lambda r: r.quiet() and len(r.text) > 100),
    ("v6 P1-5 no-show email", ["write a follow up email to a lead who didn't show, mention the ads"], lambda r: r.quiet() and len(r.text) > 100),
    ("v6 P1-6 LinkedIn post", ["write a LinkedIn post about video ads"], lambda r: r.none("creative", "site_build", "meta_make_run")),
    ("v6 P1-7 bio with scale", ["review my bio: Helping coaches scale with ads"], lambda r: r.only("review_work")),
    ("v6 P1-8 WhatsApp follow-up", ["write a whatsapp follow up for leads who didn't book"], lambda r: r.quiet() and len(r.text) > 60),
    ("v6 P1-9 webinar invite", ["write a webinar invite email"], lambda r: r.quiet() and r.has("[first name]", "Subject", "cover:")),
    ("v6 P1-9 webinar reminders", ["write the reminder emails for my webinar"], lambda r: r.quiet() and len(r.text) > 120),
    ("v6 P1-10 / C2 stages", ["set up a pipeline with stages: new lead, booked, showed, closed"], lambda r: r.quiet() and r.order("new lead", "booked", "showed", "closed")),
    ("v6 P1-10 / C2 arrows", ["set up a pipeline with stages: New Lead -> Booked -> Showed -> Closed Won"], lambda r: r.quiet() and r.order("new lead", "booked", "showed", "closed won")),
    ("v6 P1-11 report template", ["write a weekly client report template"], lambda r: r.has("[amount]", "spend", "leads")),
    ("v6 P1-12 translate a draft", ["write an email to my client saying the ads are live", "translate to Spanish"], lambda r: "Spanish" in r.text and "outside what I can help" not in r.text),
    ("v6 P1-12 nothing to translate", ["translate to Spanish"], lambda r: r.has("don't have a draft", "translate this to Spanish")),
    ("v6 P1-13 / C3 source line", None, None),
    ("v6 P1-14 process, link, name", None, None),
    ("v6 P1-15 welcome email", ["write an onboarding welcome email for my new client"], lambda r: "[insert" in r.text and "attached" not in r.text.lower()),
    ("v6 P2 calculator", ["build me a ROAS calculator"], lambda r: r.none("creative", "site_build", "goal")),
    ("v6 P2 reminder", ["remind me to call Dave tomorrow at 9am"], lambda r: r.quiet() and r.has("call Dave")),
]


def test_there_are_fifty(): assert len(S) == 50 and len({n for n, _, _ in S}) == 50


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda *a, **k: False); monkeypatch.setattr(llm, "_proxied", lambda *a, **k: False)


@pytest.fixture(scope="module")
def signed_up():
    """A real member account in its own workspace: several filters only run there, so the owner's chat can't stand in for it."""
    from fastapi.testclient import TestClient
    from operator_ai import buyer
    from operator_ai.app import app
    with TestClient(app):
        buyer._RL.clear(); c = TestClient(app, raise_server_exceptions=False)
        r = c.post("/api/signup", json={"invite": buyer.new_invite("pr61", 7, "test"), "business": "Riverside Growth DEMO", "display": "Sam", "username": "pr61-member",
                                        "password": "Pr61-" + __import__("secrets").token_hex(8), "accept_terms": True})
        assert r.status_code == 200, r.text
        yield c


@pytest.fixture
def member(chat, signed_up): return signed_up   # chat: nothing is rendered or paid for  # noqa: F811


def _display():
    from operator_ai import member_face as F
    for show in (F.scrub, F.presentation, F.no_source_line):
        out = show("Score 60/100.\n\n_From your programme: Programme, Webinar Funnels, 03:10_")
        assert "60/100" in out and "Webinar Funnels" not in out and "programme" not in out.lower(), out
    for show in (F.scrub, F.presentation):
        out = show("Your SOP is ready. Open /s/6c5d42fb594c. Hi, it's [Your Name] in Sydney.")
        assert "Your process is ready" in out and "/s/6c5d42fb594c" in out and "[Your Name]" in out, out


@pytest.mark.parametrize("role", ["owner", "student", "member"])
@pytest.mark.parametrize("name, says, ok", S, ids=[n for n, _, _ in S])
def test_scenario(chat, member, monkeypatch, name, says, ok, role):  # noqa: F811
    if says is None: return _display()
    if role == "member": chat = member
    seen = []; real_tool, real_turn = agent._call_tool, agent.run_turn
    def tool(turn, sid, c, user):
        seen.append(c["tool"])
        if c["tool"] in HEAVY: turn.say("Recorded."); return {"tool": c["tool"], "final": True}
        return real_tool(turn, sid, c, user)
    monkeypatch.setattr(agent, "_call_tool", tool)
    if role == "student": monkeypatch.setattr(agent, "run_turn", lambda tid, mid, user, text: real_turn(tid, mid, {**user, "role": "student"}, text))
    if isinstance(says[0], tuple):   # an earlier written reply
        hist = [{"role": says[0][0], "text": says[0][1]}]; real = agent._hist
        monkeypatch.setattr(agent, "_hist", lambda tid, n=8: hist + real(tid, n)); says = says[1:]
    tid = None
    for text in says: seen.clear(); tid, m = post(chat, text, [], tid)
    if role == "owner":   # the platform owner's own copy of a review keeps its sources (not drawn in the chat); members and students get none
        for e in m["meta"].get("events") or []: e.pop("evidence", None)
    r = R(list(seen), m)
    assert m["meta"].get("status") != "error" and r.text.strip(), m
    assert ok(r), (r.tools, r.text)
    leak = LEAK.search(r.blob)
    assert role == "owner" or not re.search(r"sops/|\"file\": \"", r.blob), r.blob   # no source file or lesson in the raw reply either
    assert not leak, (leak.group(0), r.blob[max(0, leak.start() - 80):leak.end() + 80])
