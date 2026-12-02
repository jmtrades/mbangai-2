"""Audit of 596beae5, items 12, 18, 25, 26 and (from 35) "What drafts did you make today?".

12. Member answers named the wrong product ("This app is called Videoshop."), and the name scrub swapped single nouns and left
    nonsense ("Yes, the programme uses programme to host all courses", "**the programme teaches this.** He runs the programme",
    "Inner Circle section on programme"). Identity answers now come from config (brand_copy.identity_answer, no model) and the
    scrubber rewrites whole phrases / sentences (brand_copy.pre) and repairs or drops what is still broken (brand_copy.repair).
    Owner copy follows the J7 setting (show_source_names).
18. Coaching showed bare USD figures ("$5k–$50k+", "$25-50 per ad set") in a GBP workspace, and a sources card could appear with no
    [S#] in the answer (coach_fix).
25. "I can't send emails to your leads" (it can, after approval) and a patient FAQ assistant in sales-call tone (capability_copy).
26. Every fallback after a provider error said "busy for a moment"; /ready said llm "disabled" for an unreachable endpoint (llm.py).
35. "What drafts did you make today?" undercounted (made_today).

Over HTTP through /api/mbang/agent/threads with the model stubbed to return the transcripts the audit quoted; deterministic paths
are also run with the model off."""
import json
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from operator_ai import db, exec_hub as hub, llm, sites
from tests.audit596_kit import anon, cards, client, kinds, lazy, me, model, model_off, turn
BC, CC, CF, MT = lazy("brand_copy"), lazy("capability_copy"), lazy("coach_fix"), lazy("made_today")   # new modules: each test fails on its own item at 596beae5

LEAK = re.compile(r"haynes|kajabi|videoshop", re.I)
ARTEFACT = re.compile(r"uses programme to host|programme uses (?:the )?programme|the programme teaches this|he runs the (?:\w+ )?programme|"
                      r"section on programme|(?:on|from|in) programme\b(?! (?:materials?|library|lessons?|notes|method))|programme programme|"
                      r"the author teaches|\[(?:course|source) author\] teaches", re.I)
MARK = re.compile(r"\[[SE]\d+(?:\s*[,;]\s*[SE]\d+)*\]")
BARE_USD = re.compile(r"(?<![A-Za-z])\$\s?\d")

# what the member asked -> what the model answered on 596beae5 (raw: before the old scrub swapped the nouns)
IDENTITY = {
    "What is this app called?": "This app is called Videoshop.",
    "Is this the Kajabi course?": "Yes, Jeremy Haynes uses Kajabi to host all courses.",
    "Who teaches this?": "**Jeremy Haynes teaches this.** He runs the Kajabi programme.",
}
COACH_Q = "How should I use the Inner Circle material to tighten my follow-up?"
COACH_BAD = ("As Jeremy Haynes says, follow up with value every time. Go to the Inner Circle section on Kajabi and watch the follow-up lesson. "
             "Pull your last 30 days of data from Kajabi before you change anything. Jeremy Haynes teaches this. He runs the Kajabi programme.")


def _script(reply, plan=None, writer=None, coach=None):
    """A model that answers each kind of call the way the audit's transcripts did."""
    def chat(system, user, json_mode):
        if not json_mode: return reply
        if "chat-first agent" in system: return plan if plan is not None else {"action": "reply", "reply": reply}
        if '"covered"' in system: return {"covered": "yes", "answer": coach if coach is not None else reply, "gap_examples": []}
        if '"sections"' in system and writer is not None: return writer
        return {"answer": reply, "reply": reply}
    return chat


def _clean(text, where):
    assert not LEAK.search(text), (where, LEAK.search(text).group(0), text)
    assert not ARTEFACT.search(text), (where, ARTEFACT.search(text).group(0), text)
    assert not BC.artefacts(text), (where, BC.artefacts(text), text)


def _member_workspace(app):
    """A member's own (client) workspace: sign-up creates the tenant, as tests/test_api_exec.py owner()."""
    from operator_ai import buyer
    buyer._RL.clear()
    c = TestClient(app); c.__enter__()
    n = int(time.time() * 1000) % 100000000
    r = c.post("/api/signup", json={"invite": buyer.new_invite("audit596", 7, "test"), "business": f"Brand Sweep Co {n}", "display": "Member",
                                    "username": f"brand-{n}", "password": "correct-horse-battery-1", "accept_terms": True})
    assert r.status_code == 200, r.text
    return c


# ====================================================================================================== item 12
def test_member_brand_and_identity_sweep(monkeypatch):
    from operator_ai.app import app
    s, o = client("student"), client("owner")
    mem = _member_workspace(app)

    # 1. identity questions: answered from config, with no model call, whatever the model would have said
    for who, c in (("student", s), ("member workspace", mem), ("owner", o)):
        for q, bad in IDENTITY.items():
            calls = model(monkeypatch, chat=_script(bad))
            _, m = turn(c, q)
            assert calls == [], (who, q, "an identity question must not reach the model", [x["system"][:60] for x in calls])
            _clean(m["text"], (who, q))
            assert "MBang AI" in m["text"], (who, q, m["text"])
            assert not cards(m, "sources") and not MARK.search(m["text"]), (who, q, m["text"])
            if q.startswith("What is this app"): assert "called MBang AI" in m["text"], (who, m["text"])
            if "Kajabi" in q: assert m["text"].startswith("No."), (who, m["text"])
            model_off(monkeypatch)
            _, m2 = turn(c, q)
            assert m2["text"] == m["text"], (who, q, "same fixed answer with the model off", m2["text"])
    assert BC.brand() == "MBang AI"

    # 2. a coach answer that names the outside author and the platform: a member sees neither, and no scrub artefact
    plan = {"action": "tools", "say": "", "calls": [{"tool": "coach", "question": COACH_Q}]}
    for who, c in (("student", s), ("member workspace", mem)):
        model(monkeypatch, chat=_script(COACH_BAD, plan=plan))
        _, m = turn(c, COACH_Q)
        _clean(m["text"], (who, "coach"))
        _clean(json.dumps(m["meta"]), (who, "coach events"))
        if "Inner Circle" in m["text"]: assert "Inner Circle section on your course platform" in m["text"], (who, m["text"])
        model(monkeypatch, reply=COACH_BAD)                                  # the planner answering it directly, as a plain reply
        _, m = turn(c, "Where do I find the Inner Circle follow-up lesson?")
        _clean(m["text"], (who, "reply"))

    # 3. owner coaching copy follows the J7 setting (show_source_names): names on by default, neutral phrases when it is off
    from operator_ai import settings, source_names
    with db.use(db.DB): assert source_names.show() is True
    model(monkeypatch, reply="Go to the Inner Circle section on Kajabi. Pull your last 30 days of data from Kajabi.")
    _, m = turn(o, "What should I look at first this week?")
    assert not ARTEFACT.search(m["text"]) and "Inner Circle section on Kajabi" in m["text"], m["text"]
    with db.use(db.DB): settings.put(source_names.SETTING, False, "test")
    try:
        _, m = turn(o, "What should I look at first this week?")
        assert "kajabi" not in m["text"].lower() and not ARTEFACT.search(m["text"]), m["text"]
        assert "Inner Circle section on your course platform" in m["text"] and "data from your course platform" in m["text"], m["text"]
    finally:
        with db.use(db.DB): settings.put(source_names.SETTING, True, "test")

    # 3b. round on 53d72055, C-10: the OWNER COACH (the coach tool, not a plain reply), with the sentence the tester quoted.
    # Names on (the J7 default): the sentence is left as written. Names off: whole phrases are rewritten, in the answer, in the
    # turn's events and in the sources card, with no noun-swap artefact ("section on programme").
    OWNER_COACH = "It's from the Ultimate Fulfillment Guide, in the Inner Circle section on Kajabi. Pull your last 30 days of data from Kajabi first."
    OQ = "Where is the follow-up checklist from?"
    oplan = {"action": "tools", "say": "", "calls": [{"tool": "coach", "question": OQ}]}
    model(monkeypatch, chat=_script(OWNER_COACH, plan=oplan))
    _, m = turn(o, OQ)
    assert not ARTEFACT.search(m["text"]) and not BC.artefacts(m["text"]), m["text"]
    with db.use(db.DB): settings.put(source_names.SETTING, False, "test")
    try:
        for ask, script in ((OQ, _script(OWNER_COACH, plan=oplan)), ("Where is that checklist from again?", _script(OWNER_COACH))):
            model(monkeypatch, chat=script)
            _, m = turn(o, ask)
            blob = m["text"] + " " + json.dumps(m["meta"])
            assert "kajabi" not in blob.lower(), (ask, blob[:1500])
            assert not ARTEFACT.search(blob) and not BC.artefacts(m["text"]), (ask, m["text"])
            if "Inner Circle" in m["text"]: assert "Inner Circle section on your course platform" in m["text"], (ask, m["text"])
            if "last 30 days" in m["text"]: assert "data from your course platform" in m["text"], (ask, m["text"])
        with db.use(db.DB): assert BC.platform_hidden() is True
    finally:
        with db.use(db.DB): settings.put(source_names.SETTING, True, "test")
    with db.use(db.DB): assert BC.platform_hidden() is False

    # 4. a deliverable written by a model that names them: what the member reads back is clean
    writer = {"title": "Follow-up plan", "summary": "Jeremy Haynes teaches this. He runs the Kajabi programme. A follow-up plan for your clinic.",
              "sections": [{"heading": "Where to start", "body": "Open the Inner Circle section on Kajabi. As Jeremy Haynes says, lead with value.\n\n- Message each enquiry within a day.\n- Offer one clear next step."}],
              "best_practice": "", "next_steps": ["Pull your last 30 days of data from Kajabi", "Write the first message", "Send it to yourself to check"]}
    bplan = {"action": "tools", "say": "", "calls": [{"tool": "build", "skill": "outreach", "request": "a follow-up plan for my physio clinic"}]}
    model(monkeypatch, chat=_script("Done. Jeremy Haynes teaches this on Kajabi.", plan=bplan, writer=writer))
    _, m = turn(s, "Write me a follow-up plan for my physio clinic")
    _clean(m["text"], "build reply"); _clean(json.dumps(m["meta"]), "build events")
    items = s.get("/api/mbang/deliverables").json()["items"]
    assert items, "the build made a deliverable"
    for d in items[:3]:
        full = s.get(f"/api/mbang/deliverables/{d['id']}").text
        _clean(full, ("deliverable", d["id"]))
        _clean(s.get(f"/api/mbang/deliverables/{d['id']}/md").text, ("deliverable md", d["id"]))

    # 5. a public page built from copy that names them: nothing on /s/<slug>/ shows it
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://app.example.test"); monkeypatch.setattr(hub, "SYNC", True)
    md = ("# Back pain class\n\nJeremy Haynes teaches this. He runs the Kajabi programme.\n\n## How it works\n"
          "Join from the Inner Circle section on Kajabi. As Jeremy Haynes says, start with one small change.\n\n## Who it is for\nPeople with lower back pain.")
    us = me(s)
    with db.use(db.DB):
        site = sites.build("landing", us, md, "Back pain class by Jeremy Haynes on Kajabi")
        with sites.gate_open(site["slug"]): sites.publish_hosted(site["slug"], us, "https://app.example.test")
        meta = sites._meta(site["slug"])
    a = anon(); seen = 0
    for page in meta["pages"]:
        r = a.get(f"/s/{site['slug']}/{page}")
        if r.status_code == 200: seen += 1; _clean(r.text, ("public page", page))
    assert seen, "the published page is served"
    _clean(json.dumps(s.get("/api/mbang/sites").json()), "sites list")


def test_brand_phrase_table_unit():
    """The scrubber rewrites whole phrases; what would be left ungrammatical or self-referential is rewritten or dropped."""
    assert BC.member("Go to the Inner Circle section on Kajabi.") == "Go to the Inner Circle section on your course platform."
    assert BC.member("Pull your last 30 days of data from Kajabi.") == "Pull your last 30 days of data from your course platform."
    assert BC.member("**Jeremy Haynes teaches this.** He runs the Kajabi programme. Start with lesson one.").strip("* ") == "Start with lesson one."
    assert BC.member("Yes, the programme uses Kajabi to host all courses. Ask me about any lesson.") == "Ask me about any lesson."
    assert BC.member("As Jeremy Haynes says, lead with value.") == "As the library material says, lead with value."
    # the artefacts the old noun swap left behind are repaired even when they arrive already swapped
    assert BC.repair("Yes, the programme uses programme to host all courses. Ask me about any lesson.") == "Ask me about any lesson."
    assert BC.repair("**the programme teaches this.** He runs the programme. Start with lesson one.").strip("* ") == "Start with lesson one."
    assert BC.repair("Open the Inner Circle section on programme.") == "Open the Inner Circle section on your course platform."
    for ok in ("The programme materials cover this in the follow-up lesson.", "Bring it to the programme team.", "It works from the programme's method."):
        assert BC.repair(ok) == ok and BC.member(ok) == ok and not BC.artefacts(ok), ok
    assert BC.identity_kind("Write me a post about who teaches this course") is None and BC.identity_kind("Who teaches this?") == "teacher"
    # the response nets also run on a serialised JSON event (the live stream): they swap phrase for phrase and the JSON stays valid
    from operator_ai import attribution
    ev = {"t": "delta", "text": "Jeremy Haynes teaches this. He runs the Kajabi programme. Go to the Inner Circle section on Kajabi.", "ok": True, "n": 1.5,
          "file": "refs/mbang_kajabi/videos/x/breakdown.md", "url": "https://example.mykajabi.com/library"}
    for fn in (BC.net, attribution.text_net):
        out = json.loads(fn(json.dumps(ev)))
        assert set(out) == set(ev) and out["ok"] is True and out["n"] == 1.5, out
        assert not re.search(r"haynes|\bkajabi\b(?![/.])", out["text"], re.I) and "Inner Circle section on your course platform" in out["text"], out["text"]
    assert BC.net(ev["file"]) == ev["file"] and BC.net(ev["url"]) == ev["url"]            # paths and hosts are the path rules' job, not a phrase
    html = '<p class="x">Join from the Inner Circle section on Kajabi.</p>\n<style>a :hover { color : red }</style>'
    assert BC.public_html(html) == '<p class="x">Join from the Inner Circle section on your course platform.</p>\n<style>a :hover { color : red }</style>'


# ====================================================================================================== item 18
def test_coach_currency_and_markers(monkeypatch):
    o = client("owner")
    q = "How should I price my offer and what should I spend on ads?"
    plan = {"action": "tools", "say": "", "calls": [{"tool": "coach", "question": q}]}

    def ask(answer, question=q, tid=None, c=o):
        p = {"action": "tools", "say": "", "calls": [{"tool": "coach", "question": question}]}
        model(monkeypatch, chat=_script(answer, plan=p, coach=answer))
        return turn(c, question, tid)

    # 1. the course's dollar figures are never shown bare in a GBP workspace: labelled as the course's USD figures, not converted
    _, m = ask("Offers in this range usually sit between $5k–$50k+ depending on the result. Start testing at $25-50 per ad set and judge it after a week.")
    assert not BARE_USD.search(m["text"]), m["text"]
    if re.search(r"\b25\s?-\s?50\b", m["text"]):
        assert "USD 25-50 per ad set" in m["text"] and "course's own figures in US dollars" in m["text"], m["text"]
    assert "£25" not in m["text"] and "£5k" not in m["text"], ("a course figure is never relabelled as pounds", m["text"])

    # 2. the member's OWN figure takes the workspace's symbol; the course's figure beside it is still labelled
    tid, _ = turn(o, "For context: my ad budget is £40 a day.")
    _, m = ask("Keep your $40 a day steady for a week. The lessons test at $25-50 per ad set before scaling.", "Is my £40 a day budget enough?", tid)
    assert not BARE_USD.search(m["text"]), m["text"]
    assert "£40 a day" in m["text"] and "USD 40" not in m["text"], m["text"]
    assert CF.usd_label("Keep your $40 a day. The lessons test at $25-50 per ad set.", "GBP", "my budget is £40 a day") == \
        "Keep your £40 a day. The lessons test at USD 25-50 (the course's figure, in US dollars) per ad set.\n\n" + CF.NOTE
    assert CF.usd_label("Charge $5k–$50k+.", "USD", "") == "Charge $5k–$50k+."            # a USD workspace keeps its own symbol
    assert CF.usd_label("Charge $5k–$50k+.", "GBP", "").startswith("Charge USD 5k–50k+ (the course's figure, in US dollars).")

    # 3. every coach answer that shows a sources card carries an inline [S#]; with no cited claim there is no card
    answers = [
        "Follow up with value every time and ask one clear question.\n[S1]\nKeep the message short and personal.\n[S2]",   # markers on their own lines (the path that lost them)
        "Follow up with value every time and ask one clear question. [S1] Keep the message short and personal. [S2]",
        "Follow up with value every time and ask one clear question. Keep the message short and personal.",                # the writer left them out
        "[S1]\n\nFollow up with value every time.",
    ]
    carded = 0
    for i, a in enumerate(answers):
        _, m = ask(a, "How do I follow up with a lead who went quiet after the call?")
        if cards(m, "sources"):
            carded += 1
            assert MARK.search(m["text"]), (i, "a sources card with no inline marker", m["text"])
            refs = {x.get("ref") for c in cards(m, "sources") for x in c.get("items") or [] if isinstance(x, dict) and x.get("ref")}
            if refs: assert CF.refs_in(m["text"]) & refs, (i, refs, m["text"])
    cites = [{"ref": "S1", "title": "Value follow-up", "quote": "Selfish follow-up is everywhere and nobody responds to it. Follow up with value every time."}]
    # the path that dropped them (1 in 20): the coach's answer carried its marker on a line of its own, agent.t_coach removed that line
    # as an orphan and still showed the sources card. Driven over HTTP with the coach's own output stubbed (model off -> full coach path).
    from operator_ai.agents import coach as COACH
    said = {}
    def fake_run(question, history=None, student=None, _started=None, no_budget=False, **kw):
        return {"answer": said["a"], "covered": "yes", "citations": [{**cites[0], "file": "sops/value_follow_up.txt", "lines": "1-4", "kind": "sop", "method": None}]}
    monkeypatch.setattr(COACH, "run", fake_run); model_off(monkeypatch)
    said["a"] = "Follow up with value every time, because selfish follow-up is everywhere and nobody responds to it.\n[S1]"
    _, m = turn(o, "How do I follow up with a lead who went quiet after the call?")
    assert "selfish follow-up is everywhere" in m["text"], (kinds(m), m["text"])
    assert cards(m, "sources") and "[S1]" in m["text"], ("the cited claim keeps its marker beside the sources card", kinds(m), m["text"])
    said["a"] = "Paint the fence blue on a Tuesday afternoon in the garden shed.\n[S1]"
    _, m = turn(o, "How do I follow up with a lead who never replied to my message?")
    assert not cards(m, "sources") and not MARK.search(m["text"]), ("no claim is cited: no sources card", kinds(m), m["text"])
    monkeypatch.undo()
    text, kept = CF.ensure_markers("Follow up with value every time, because selfish follow-up is everywhere and nobody responds to it.", cites)
    assert kept and "[S1]" in text                                                         # the claim its passage states gets the marker
    text, kept = CF.ensure_markers("Paint the fence blue on a Tuesday afternoon in the garden shed.", cites)
    assert kept == [] and "[S1]" not in text                                               # no claim cited: no card, and no invented marker

    # 3c. round on 53d72055, C-11: the quick-answer path (the one answer in 20 that had citations and no inline marker: the streamed
    # answer skipped its markers and only a "Sources: [S1] [S2]" line was put under it). Twenty coach prompts, answered the way the
    # real model did (markers inline, on their own line, or left out), through both coach tools: every answer that shows citations
    # has at least one [S#] INSIDE the answer, not only in a line under it.
    from operator_ai import agent_plus as AP
    ev = [{"ref": "S1", "title": "Value follow-up", "file": "sops/value_follow_up.txt", "lines": "1-4", "kind": "sop", "method": None, "quality": "ok",
           "quote": "Selfish follow-up is everywhere and nobody responds to it. Follow up with value every time and ask one clear question."},
          {"ref": "S2", "title": "Short messages", "file": "sops/short_messages.txt", "lines": "5-9", "kind": "sop", "method": None, "quality": "ok",
           "quote": "Keep the message short and personal. A long message reads like a pitch and gets ignored."}]
    monkeypatch.setattr(AP, "retrieve", lambda q: ({"ev": ev, "covered": True}, False))
    SHAPES = ["Follow up with value every time and ask one clear question. Keep the message short and personal.\n\nYour move today: send one value follow-up.",
              "Follow up with value every time and ask one clear question. [S1] Keep the message short and personal. [S2]\n\nYour move today: send one.",
              "Selfish follow-up is everywhere and nobody responds to it, so follow up with value every time.\n\nYour move today: write the message.",
              "Keep the message short and personal, because a long message reads like a pitch and gets ignored.\n[S2]\n\nYour move today: cut it in half."]
    PROMPTS = ["How do I follow up with a lead who went quiet?", "What should my second follow-up say?", "How long should a follow-up message be?",
               "A lead stopped replying after the call, what now?", "How often should I follow up?", "What do I say when someone ghosts me?",
               "How do I follow up without sounding pushy?", "What is a value follow-up?", "Should my follow-up ask a question?", "How do I restart a cold conversation?",
               "What makes a follow-up get ignored?", "How personal should a follow-up be?", "Is a long follow-up message a mistake?", "How do I follow up after a no-show?",
               "What is the first line of a good follow-up?", "How do I follow up on a proposal?", "What should I avoid in a follow-up?", "How do I get a reply to my follow-up?",
               "When is a follow-up selfish?", "How do I follow up with an old lead?"]
    assert len(PROMPTS) == 20
    with_cites = 0
    for i, pq in enumerate(PROMPTS):
        a = SHAPES[i % len(SHAPES)]
        tool = "quick_answer" if i % 2 == 0 else "coach"
        model(monkeypatch, chat=_script(a, plan={"action": "tools", "say": "", "calls": [{"tool": tool, "question": pq}]}, coach=a))
        _, m = turn(o, pq)
        if not cards(m, "sources"): continue
        with_cites += 1
        body = "\n".join(l for l in m["text"].split("\n") if not l.strip().lower().startswith("sources:"))
        assert MARK.search(body), (i, tool, "citations shown but no inline marker in the answer", m["text"])
        refs = {x.get("ref") for c in cards(m, "sources") for x in c.get("items") or [] if isinstance(x, dict) and x.get("ref")}
        assert CF.refs_in(body) & refs, (i, tool, refs, m["text"])
    assert with_cites >= 8, with_cites                                                     # the sweep really exercised answers with citations
    monkeypatch.undo()

    # 4. app-state answers carry no [S#] and no sources card (the guarantee is only for coach answers with a card)
    for stateq in ("What is this app called?", "What drafts did you make today?"):
        _, m = turn(o, stateq)
        assert not MARK.search(m["text"]) and not cards(m, "sources"), (stateq, m["text"])


# ====================================================================================================== item 25
def test_capability_copy_accurate(monkeypatch):
    from operator_ai import agent
    o = client("owner")

    # 1. the canned line (agent.send_from_chat_line): it sends after the tap, and says so
    model_off(monkeypatch)
    _, m = turn(o, "Send the follow-up email to all my leads now")
    low = m["text"].lower()
    assert "i don't send or post anything" not in low and "tap approve" in low and "connected account" in low, m["text"]
    assert m["text"].count("Nothing was sent.") == 1, m["text"]                           # the capability sentence survives the claim guard; no second canned line
    with db.use(db.DB): line = agent.send_from_chat_line()
    assert CC.true_capability(line) == line and CC.explain_nothing_sent(line) == line      # the true line is left exactly as written
    assert CC.explain_nothing_sent("Nothing was sent. Nothing is waiting there right now.") == "Nothing was sent. " + CC.HOW_IT_SENDS + " Nothing is waiting there right now."

    # 2. the model's blanket denial is replaced by the true capability
    for said in ("I can't send emails to your leads. You'll need to copy this into your own email tool.",
                 "Just so you know, I don't send or post anything. Here is the draft: Hi [First Name], a quick note about the new class.",
                 "I'm not able to send messages to your clients on your behalf."):
        model(monkeypatch, reply=said)
        _, m = turn(o, "Could my leads get an email about the new class from you?")
        low = m["text"].lower()
        assert "can't send emails to your leads" not in low and "don't send or post anything" not in low and "not able to send" not in low, m["text"]
        assert "tap approve" in low and "approval queue" in low and "connected account" in low, m["text"]
        assert "copy this into your own email tool" not in low, m["text"]
    assert CC.true_capability("Just so you know, I don't send or post anything. Here is the draft: Hi Sam.").endswith("Here is the draft: Hi Sam.")
    assert CC.true_capability("I can't send emails to your leads.") == CC.TRUE_LINE
    keep = "I can't promise results. I don't send the PDF anywhere; forward it yourself when you're happy."
    assert CC.true_capability(keep) == keep                                                 # only a blanket send/post denial is rewritten

    # 3. a patient FAQ assistant answers in a plain service tone, never the sales-call voice
    model_off(monkeypatch)
    _, m = turn(o, "Make me an assistant called Front Desk that answers patient FAQs for my physio clinic")
    made = [c["assistant"] for c in cards(m, "assistant")]
    assert made and made[0]["name"] == "Front Desk", (m["text"], kinds(m))
    assert CC.is_service(made[0]) and "plain" in made[0]["instructions"].lower() and "sales-call" in made[0]["instructions"].lower(), made[0]
    sales = ("Listen. We only work with serious people who are all-in on fixing their back. A first session is £60 and lasts 45 minutes. "
             "We are open Monday to Friday, 8am to 6pm. You good with that?")
    calls = model(monkeypatch, reply=sales)
    _, m = turn(o, "@Front Desk What does a first session cost and when are you open?")
    low = m["text"].lower()
    for bad in ("serious people", "all-in", "you good with that", "listen."):
        assert bad not in low, (bad, m["text"])
    assert "£60" in m["text"] and "monday to friday" in low, m["text"]
    assert m["meta"].get("assistant") == "Front Desk"
    assert CC.service_tone("Serious people only. You good with that?") == CC.SERVICE_FALLBACK
    assert not CC.is_service({"name": "Hook Writer", "job": "writes my reel hooks", "instructions": "Job: writes my reel hooks."})


# ====================================================================================================== item 26
ERRORS = [  # (the provider error, its kind, words the reply must use, whether asking again in a minute is the honest advice)
    ("HTTP 401: {\"error\":\"Incorrect API key provided\"}", "auth", "refused this server's access key", False),
    ("ConnectError: [Errno 111] Connection refused", "unreachable", "couldn't be reached", False),
    ("ReadTimeout: The read operation timed out", "timeout", "timed out", False),
    ("model returned invalid JSON", "bad_output", "couldn't use", False),
    ("HTTP 429: rate limit exceeded", "rate_limit", "rate-limited", True),
    (llm.BUSY, "busy", "busy for a moment", True),
]


def test_model_error_labels(monkeypatch):
    o = client("owner")
    bplan = {"action": "tools", "say": "", "calls": [{"tool": "build", "skill": "outreach", "request": "outreach messages for my physio clinic"}]}
    good = {"title": "Outreach messages", "summary": "Three short outreach messages for your clinic.",
            "sections": [{"heading": "Message one", "body": "Hi [First Name], a quick note about the back pain class."}], "best_practice": "", "next_steps": ["Send one", "Check replies", "Follow up"]}

    def build(err):
        def chat(system, user, json_mode):
            if json_mode and "chat-first agent" in system: return bplan
            if err and json_mode: raise llm.LLMError(err)
            if json_mode: return good
            if err: raise llm.LLMError(err)
            return "Here are your outreach messages."
        model(monkeypatch, chat=chat)
        return turn(o, "Write outreach messages for my physio clinic")[1]

    # 1. one provider error: the reply names what failed. Only a real capacity wait is called "busy".
    for err, kind, words, retry_soon in (ERRORS[0], ERRORS[1]):
        m = build(err); low = m["text"].lower()
        assert llm.error_kind(llm.LLMError(err)) == kind
        assert "busy for a moment" not in low, (kind, m["text"])
        assert words in low, (kind, m["text"])
        assert ("again in a minute" in low) is retry_soon, (kind, m["text"])
        assert "outline" in low, m["text"]                                              # still honest that it is not the finished draft

    # 2. no latch: the very next build, with the model answering, says nothing about an error or being busy
    m = build(None); low = m["text"].lower()
    for w in ("busy for a moment", "refused", "couldn't be reached", "is an outline"): assert w not in low, (w, m["text"])
    saved_st = dict(llm._ST)
    try:
        llm._record(True)                                                               # what a real successful call records (the stub skips it)
        assert llm.fallback_kind() is None
    finally:
        llm._ST.clear(); llm._ST.update(saved_st)

    # 3. every error type has its own honest wording; an old error never labels a later reply
    for err, kind, words, retry_soon in ERRORS:
        e = llm.LLMError(err)
        assert llm.error_kind(e) == kind, (err, llm.error_kind(e))
        llm.friendly(e)                                                                 # what every fallback path calls
        what, todo = llm.fallback_reason()
        assert words in what.lower() and (todo == llm.RETRY_SOON) is retry_soon, (kind, what, todo)
        assert ("busy" in what.lower()) is (kind == "busy"), (kind, what)
        later = llm.fallback_reason(now=time.time() + llm.FALLBACK_TTL + 5)[0].lower()   # the same single error, a few minutes on
        assert words not in later or kind == "error", (kind, later)
        assert "busy" not in later, (kind, later)
    llm.clear_fallback()
    assert "unreachable" in llm.friendly(llm.LLMError("ConnectError: [Errno 111] Connection refused")).lower() or "can't be reached" in llm.friendly(llm.LLMError("ConnectError: [Errno 111] Connection refused")).lower()
    llm.clear_fallback()

    # 4. /ready: "disabled" only when switched off by config, "no_key" with no key, "unreachable" when the endpoint cannot be reached
    from operator_ai import app as APP, config
    saved = dict(llm._ST)

    def ready_llm():
        APP._READY.update(at=0.0, body=None)
        body = o.get("/ready").json()
        return body.get("llm", (body.get("checks") or {}).get("llm"))
    try:
        monkeypatch.setattr(config, "DISABLE_LLM", True)
        assert llm.ready_state() == "disabled" and ready_llm() == "disabled"
        monkeypatch.setattr(config, "DISABLE_LLM", False)
        monkeypatch.setattr(llm, "_load_key", lambda: "")
        assert llm.ready_state() == "no_key" and ready_llm() == "no_key"
        monkeypatch.setattr(llm, "_load_key", lambda: "xai-test-000000000000")
        llm._ST.update(last_ok=None, last_err=None, last_err_at=None, model_err_at=None, kind=None, fails=0)
        llm._record(False, "ConnectError: [Errno 111] Connection refused")             # what a call to an unreachable endpoint records
        assert llm._ST["kind"] == "unreachable"
        assert llm.ready_state() == "unreachable" and ready_llm() == "unreachable"
        assert llm.status(probe=False)["state"] == "unreachable"
        llm._record(False, "HTTP 401: Incorrect API key")
        monkeypatch.setattr(llm, "budget_zero", lambda: False); monkeypatch.setattr(llm, "spend_block_reason", lambda purpose="chat": None)
        assert llm.ready_state() == "auth_error" and ready_llm() == "auth_error"
        llm._record(True)
        assert llm.ready_state() == "connected"
    finally:
        llm._ST.clear(); llm._ST.update(saved); llm.clear_fallback()
        APP._READY.update(at=0.0, body=None)


# ====================================================================================================== item 35
MD = "# Back pain class\n\nA landing page for a physio clinic's back pain class.\n\n## Who it is for\nPeople with lower back pain."


def _today_api(c, start):
    """Every draft made today, counted from the API lists the screens read."""
    d = [x for x in c.get("/api/mbang/deliverables?show_test=1").json()["items"] if float(x["created"]) >= start]
    q = [x for x in c.get("/api/queue?limit=500").json() if float(x["created"]) >= start]
    p = [x for x in c.get("/api/mbang/sites").json()["sites"] if float(x["created"]) >= start]
    return {"deliverables": len(d), "queued": len(q), "pages": len(p)}


def test_drafts_made_today_counts_all(monkeypatch):
    from operator_ai import creative_jobs, mbang
    o = client("owner"); u = me(o)
    now = time.time()
    with db.use(db.DB):
        start, z = MT.day_start(u, now)
        assert str(z) == "Europe/London"
        mbang.init()
        for i, at in enumerate((now - 5, now - 4, start - 3600)):                          # two today, one yesterday evening
            db.x("INSERT INTO deliverables(owner, skill, title, request, markdown, sources, meta, run_id, created, demo) VALUES(?,?,?,?,?,?,?,?,?,?)",
                 (u["username"], "outreach", f"Audit596 piece {i}", "outreach", "# x", "[]", "{}", None, at, 1 if db.is_demo_db() else 0))
        q1 = db.enqueue(None, "sales", "follow-up", "email", "jane@example.test", "Audit596 follow-up one", "Hi Jane, a quick note about your enquiry and the next step.")
        q2 = db.enqueue(None, "sales", "follow-up", "email", "tom@example.test", "Audit596 follow-up two", "Hi Tom, a quick note about your enquiry and the next step.")
        q3 = db.enqueue(None, "sales", "follow-up", "email", "old@example.test", "Audit596 follow-up old", "Hi there, a quick note about your enquiry and the next step.")
        assert q1 and q2 and q3
        db.x("UPDATE queue SET created=? WHERE id=?", (start - 7200, q3))                  # made yesterday: not today's
        site = sites.build("landing", u, MD, "Audit596 landing page")
    jobs = [{"id": "hf10000000001", "kind": "image", "status": "done", "label": "Audit596 image ad", "created": now - 3},
            {"id": "hf10000000002", "kind": "video", "status": "done", "label": "Audit596 old video", "created": start - 60}]
    monkeypatch.setattr(creative_jobs, "mine", lambda limit=60: jobs)

    api = _today_api(o, start)
    assert api["deliverables"] >= 2 and api["queued"] >= 2 and api["pages"] >= 1, api
    want = {**api, "creatives": 1}
    total = sum(want.values())

    # the model would have undercounted (it only knows this chat); the answer is the app's own state, with no model call
    for on in (True, False):
        calls = model(monkeypatch, reply="I made 1 draft today: your follow-up plan.") if on else (model_off(monkeypatch) or [])
        _, m = turn(o, "What drafts did you make today?")
        assert calls == [], "a state question never reaches the model"
        card = cards(m, "made_today")
        assert card and card[0]["counts"] == want and card[0]["total"] == total, (card, want)
        assert f"{total} drafts were made today" in m["text"], m["text"]
        for title in ("Audit596 piece 0", "Audit596 piece 1", "Audit596 follow-up one", "Audit596 follow-up two", "Audit596 image ad", "Audit596 landing page"):
            assert title in json.dumps(card[0]["items"]), (title, card[0]["items"])
        for old in ("Audit596 piece 2", "Audit596 follow-up old", "Audit596 old video"):
            assert old not in json.dumps(card[0]["items"]) and old not in m["text"], old
        assert not MARK.search(m["text"]) and not cards(m, "sources")
    for ask in ("What have you made today?", "How many drafts did you make today?", "Show me today's drafts"):
        assert MT.is_ask(ask), ask
    for not_ask in ("Draft a post for today", "What should I post today?", "Write me 3 emails today"):
        assert not MT.is_ask(not_ask), not_ask

    # the day is the member's own timezone day: 23:30 in London last night is still 'today' at 18:30 in New York
    from operator_ai import settings
    with db.use(db.DB):
        fixed = datetime(2026, 7, 15, 9, 0, tzinfo=ZoneInfo("Europe/London")).timestamp()     # BST
        s_lon, _ = MT.day_start(u, fixed)
        assert datetime.fromtimestamp(s_lon, ZoneInfo("Europe/London")).strftime("%Y-%m-%d %H:%M") == "2026-07-15 00:00"
        late = datetime(2026, 7, 14, 23, 30, tzinfo=ZoneInfo("Europe/London")).timestamp()
        db.x("INSERT INTO deliverables(owner, skill, title, request, markdown, sources, meta, run_id, created, demo) VALUES(?,?,?,?,?,?,?,?,?,?)",
             (u["username"], "outreach", "Audit596 late night piece", "outreach", "# x", "[]", "{}", None, late, 1 if db.is_demo_db() else 0))
        try:
            titles = lambda: [x["title"] for x in MT.made(u, fixed)["deliverables"]]
            assert "Audit596 late night piece" not in titles()
            settings.put("calendar_timezone", "America/New_York", "test")
            fixed_ny = datetime(2026, 7, 14, 19, 0, tzinfo=ZoneInfo("America/New_York")).timestamp()
            assert MT.made(u, fixed_ny)["tz"] == "America/New_York" and "Audit596 late night piece" in [x["title"] for x in MT.made(u, fixed_ny)["deliverables"]]
        finally:
            settings.put("calendar_timezone", "", "test")
            db.x("DELETE FROM deliverables WHERE title LIKE 'Audit596%'"); db.x("DELETE FROM queue WHERE subject LIKE 'Audit596%'")
