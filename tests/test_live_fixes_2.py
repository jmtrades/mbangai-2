"""live-fixes-2 (signed-in check on 46129fd5 as a test member, 2 Dec 2026). Each test drives the production path a member hits (the chat
API -> agent.run_turn, the coach, the member JSON whitelabel pass) with the live prompts word for word. Offline: AI off or a fixture
model, fixture web reply, fixture transcripts (written for these tests, not course text). Nothing is sent, published or charged for real.

1  "In two sentences, what is the first step to land a growth partner client?" -> one sentence + "Your move today:", 0 citations
   (the answer rested on the method's Client-fit framework, whose lessons were never cited). Now two sentences and the lessons cited.
2  "What's the latest news about OpenAI? Include links." -> prompt, title and header said "the AI model", hrefs had o\u2060penai.com.
3  The sources list read [1] 1 ... [7] 7 (the live web's annotations carry the number as the title).
4  "Make me a simple spreadsheet of a 4-week content calendar." -> PRACTICE content-calendar agent, empty table, no .xlsx.
5  "Make me a one-page Word doc outlining a client onboarding checklist." -> the VSL funnel intake form.
6  AI paused / out of credits: a member saw raw call-transcript lines. 7  a contact's name was web-searched. 9  SMS asks got emails.
10 website / booking page asks went to the VSL funnel. 11 "Set up my CRM pipeline" dead-ended with AI off."""
import io, json, re
from pathlib import Path

import pytest

from operator_ai import config
from tests.test_buyer_isolation import env, signup  # noqa: F401
from tests.test_member_office_cards import turn, A
from tests.test_fixall_core_topics_cited import _wire, ws  # noqa: F401

PKG_METHOD = Path(__file__).resolve().parents[1] / "operator_ai" / "method_data" / "mbang_method.json"
WJ = "\u2060"


@pytest.fixture
def member(env, monkeypatch):
    monkeypatch.setattr(config, "METHOD_FILE", PKG_METHOD)   # the package copy of the method layer (no store view in a sparse checkout)
    from operator_ai import llm, mbang_method
    mbang_method.load.cache_clear()
    llm._OFF.on = True
    i = member.n = getattr(member, "n", 0) + 1
    from operator_ai import buyer
    code = buyer.new_invite("test", 7, "test")
    c, tn = signup(env, code, "Alpha Physio DEMO", f"alpha-lf2-{i}")
    yield c, tn
    llm._OFF.on = False
    mbang_method.load.cache_clear()


def _xlsx_rows(b):
    """Sheet 1 of an .xlsx as rows of strings (stdlib only: shared strings + inline strings + numbers)."""
    import zipfile, xml.etree.ElementTree as ET
    z = zipfile.ZipFile(io.BytesIO(b)); ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    ss = [("".join(t.text or "" for t in si.iter("{%s}t" % ns["m"]))) for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", ns)] if "xl/sharedStrings.xml" in z.namelist() else []
    sheet = sorted(n for n in z.namelist() if n.startswith("xl/worksheets/sheet"))[0]
    out = []
    for row in ET.fromstring(z.read(sheet)).iter("{%s}row" % ns["m"]):
        vals = []
        for cel in row.findall("m:c", ns):
            t = cel.get("t"); v = cel.find("m:v", ns); is_ = cel.find("m:is", ns)
            vals.append(ss[int(v.text)] if t == "s" and v is not None else "".join(x.text or "" for x in is_.iter("{%s}t" % ns["m"])) if is_ is not None else (v.text if v is not None else ""))
        out.append(vals)
    return out


def _docx_text(b):
    import zipfile, xml.etree.ElementTree as ET
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    root = ET.fromstring(zipfile.ZipFile(io.BytesIO(b)).read("word/document.xml"))
    return "\n".join("".join(t.text or "" for t in p.iter(w + "t")) for p in root.iter(w + "p"))


def _events(m): return m["meta"].get("events") or []
def _cards(m): return [e for e in _events(m) if e.get("t") == "card"]


# ------------------------------------------------------------------ 4 / 5: file asks are files, from the chat
def test_live_spreadsheet_prompt_builds_a_real_calendar_xlsx(member):
    c, _ = member
    _, m = turn(c, "Make me a simple spreadsheet of a 4-week content calendar.")
    kinds = [e.get("kind") for e in _cards(m)]
    assert "files" in kinds and "content_calendar" not in kinds and "vsl_intake" not in kinds, kinds
    assert "PRACTICE" not in json.dumps(m) and "drafts are waiting" not in m["text"]
    f = next(x for x in next(e for e in _cards(m) if e.get("kind") == "files")["files"] if x["fmt"] == "XLSX")
    r = c.get(f["url"]); assert r.status_code == 200
    rows = _xlsx_rows(r.content)
    head = [str(v or "") for v in rows[0]]
    assert {"Week", "Date", "Post idea", "Hook"} <= set(head), head
    pi, hk = head.index("Post idea"), head.index("Hook")
    assert all(r[pi] and not r[pi].startswith("(") and r[hk] and not r[hk].startswith("(") for r in rows[1:13]), rows[1:4]   # real ideas, not placeholders
    assert len({r[pi] for r in rows[1:13]}) >= 10
    body = [r_ for r_ in rows[1:] if any(v not in (None, "") for v in r_)]
    assert len(body) >= 12, len(body)   # 4 weeks x 3 posts, every row filled in
    wk = head.index("Week"); idea = head.index("Post idea")
    assert {re.sub(r"\D", "", str(r_[wk])) for r_ in body} >= {"1", "2", "3", "4"} and all(str(r_[idea] or "").strip() for r_ in body[:12])


def test_live_word_doc_prompt_builds_a_checklist_docx_not_the_vsl_intake(member):
    c, _ = member
    _, m = turn(c, "Make me a one-page Word doc outlining a client onboarding checklist.")
    kinds = [e.get("kind") for e in _cards(m)]
    assert "files" in kinds and "vsl_intake" not in kinds and "vsl_funnel" not in kinds, kinds
    assert "VSL" not in m["text"]
    f = next(x for x in next(e for e in _cards(m) if e.get("kind") == "files")["files"] if x["fmt"] == "DOCX")
    r = c.get(f["url"]); assert r.status_code == 200
    text = _docx_text(r.content)
    assert re.search(r"onboarding checklist", text, re.I), text[:300]
    assert len(re.findall(r"(?im)^\s*(?:\u2610|\[ \]|☐)?\s*\S.{8,}$", text)) >= 8, text[:600]
    assert re.search(r"(?i)welcome|kick-?off|access|payment|contract", text), text


# ------------------------------------------------------------------ 2 / 3: OpenAI news through the member JSON
def _fake_live(q, **k):
    from operator_ai import grok_web
    urls = ["https://openai.com/index/openai-aws-reinvent-2026/", "https://www.bloomberg.com/news/articles/2026-12-02/openai-rolls-out-its-always-on-agent-dots-to-more-users",
            "https://www.reuters.com/technology/openai-expects-cash-burn-surge-45-billion-2026-information-reports-2026-12-01/"]
    text = ("OpenAI announced a partnership with AWS at re:Invent [[1]](%s). OpenAI is rolling out Dots to more users [[2]](%s). "
            "OpenAI is projected to burn about $45 billion this year [[3]](%s).\n\nOfficial OpenAI AWS announcement: openai.com/index/openai-aws-reinvent-2026/" % tuple(urls))
    j = {"output": [{"type": "message", "content": [{"type": "output_text", "text": text,
                                                     "annotations": [{"type": "url_citation", "url": u, "title": str(i + 1)} for i, u in enumerate(urls)]}]}],
         "usage": {"input_tokens": 900, "output_tokens": 300, "server_side_tool_usage_details": {"web_search_calls": 3}}}
    return {**grok_web.parse(j), "cost_usd": 0.0, "secs": 1.0, "mode": "live_web"}


def test_openai_news_prompt_title_links_and_sources_are_untouched(member, monkeypatch):
    from operator_ai import grok_web, agent_web
    c, _ = member
    monkeypatch.setattr(grok_web, "enabled", lambda: True)
    monkeypatch.setattr(grok_web, "ask", _fake_live)
    monkeypatch.setattr(agent_web.bs, "run_in_thread", lambda fn, *a, **k: fn(*a, **k))
    q = "What's the latest news about OpenAI? Include links."
    c.headers["X-Confirm-Credits"] = "160"   # live-fixes-3: a live-web question is confirmed in the cost dialog first (the app resends with this header)
    tid, m = turn(c, q)
    raw = json.dumps(m, ensure_ascii=False)
    assert WJ not in raw and "\\u2060" not in json.dumps(m), "no zero-width characters anywhere"
    assert "the AI model" not in raw, m["text"][:400]
    assert "OpenAI announced a partnership with AWS" in m["text"]
    assert "burn about $45 billion this year" in m["text"], "a cited third-party figure is sourced, never dropped as an invented claim"
    hrefs = re.findall(r"\]\((https?://[^)\s]+)\)", m["text"])
    assert "https://openai.com/index/openai-aws-reinvent-2026/" in hrefs, hrefs
    assert not re.search(r"\[\d\] \d\b", m["text"]), "sources must show page titles, not bare numbers"
    assert "[1] [openai.com: openai aws reinvent 2026](https://openai.com/index/openai-aws-reinvent-2026/)" in m["text"], m["text"][-600:]
    web = next(e for e in _cards(m) if e.get("kind") == "web")
    assert all(not re.fullmatch(r"\[\d+\] \d+", i["title"]) for i in web["items"]) and "bloomberg.com" in web["items"][1]["title"]
    th = c.get(f"{A}/threads/{tid}"); body = th.text
    assert WJ not in body and "\\u2060" not in body and "the AI model" not in body
    user_msgs = [x for x in th.json()["messages"] if x["role"] == "user"]
    assert user_msgs[0]["text"] == q
    lst = c.get(f"{A}/threads").text
    assert "the AI model" not in lst and "\\u2060" not in lst and "OpenAI" in lst


def test_claim_guard_keeps_cited_web_figures_but_not_personal_ones():
    from operator_ai import claim_check as CC
    prof = {"business": "Alpha Physio DEMO", "price": "£300"}
    t, _ = CC.check("OpenAI is projected to burn about $45 billion this year [3].", prof, "", money=True)
    assert "$45 billion" in t
    t2, _ = CC.check("Our clients made $45,000 in their first month [1].", prof, "", money=True)
    assert "$45,000" not in t2


def test_self_reference_is_still_white_labelled():
    from operator_ai import whitelabel as W
    assert "OpenAI" not in W.text("I'm built on OpenAI's models.")
    assert W.text("OpenAI announced a partnership with AWS.") == "OpenAI announced a partnership with AWS."
    assert W.text("Read it at https://openai.com/index/x and openai.com/blog") == "Read it at https://openai.com/index/x and openai.com/blog"
    assert WJ not in W.text("x" + WJ + "y") and W.obj({"role": "user", "text": "Tell me about OpenAI"})["text"] == "Tell me about OpenAI"
    assert W.obj({"title": "What's the latest news about OpenAI?"})["title"] == "What's the latest news about OpenAI?"


def test_numeric_annotation_titles_become_page_titles():
    from operator_ai import grok_web as G
    assert G.source_title("1", "https://www.reuters.com/technology/openai-expects-cash-burn/") == "reuters.com: openai expects cash burn"
    assert G.source_title("[2]", "https://example.com/") == "example.com"
    assert G.source_title("OpenAI unveils GPT-5.5", "https://x.com/a") == "OpenAI unveils GPT-5.5"


# ------------------------------------------------------------------ 1: the course question
TXT = {"transcripts/as6456f843.txt": (436, "Spot the right client first: the owner has urgency and the right mindset, can fund the growth and has high value per customer."),
       "transcripts/0ayitm2bhk.txt": (22, "Client fit comes before price: a slow, scared owner is a poor fit whatever the fee, so score each prospect before you pitch.")}


def _transcripts(tmp_path):
    for f, (line, s) in TXT.items():
        p = tmp_path / f; p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("\n".join(["filler line about something else entirely"] * (line - 1) + [s] + ["more filler words here"] * 30))
    return str(tmp_path) + "/"


LIVE_ANSWER = ("The first step is to score your prospect on value per customer, funding ability, audience closeness and speed to act, because a slow "
               "scared owner is a poor fit whatever the fee.\n\nYour move today: Pick one potential growth partner and run them through the four-point client-fit screen right now.")
Q1 = "In two sentences, what is the first step to land a growth partner client?"


def _split(a):
    from operator_ai import member_method
    body = "\n".join(l for l in a.split("\n") if not re.match(r"^\s*_.*_\s*$", l))
    return member_method._split_sents(body)


def test_course_question_is_two_sentences_and_cites_the_method_lessons(ws, tmp_path, monkeypatch):
    from operator_ai import member_method, mbang_method
    from operator_ai.agents import coach
    monkeypatch.setattr(config, "METHOD_FILE", PKG_METHOD); mbang_method.load.cache_clear()
    root = _transcripts(tmp_path)
    notes = [("Unique Mechanism Mastery", "Name the mechanism your offer runs on and repeat it in every ad and on every page.")]   # the live retrieval: off-topic notes
    _wire(monkeypatch, notes, LIVE_ANSWER, True)
    monkeypatch.setattr(member_method, "_roots", lambda: (root,))
    from types import SimpleNamespace as NS
    from operator_ai import index
    monkeypatch.setattr(index, "get_index", lambda *a, **k: NS(search=lambda *a, **k: [], idf=lambda t: 1.0))   # the member's own (empty) library
    out = coach.run(Q1, [], "priya")
    a = out["answer"]
    assert len(_split(a)) == 2, a
    assert "Your move today" not in a and "client-fit screen" in a
    assert out["citations"], out.get("citations")
    assert not out.get("general_advice"), out
    assert any("client" in (c_.get("title") or "").lower() for c_ in out["citations"])
    mbang_method.load.cache_clear()


def test_course_question_with_ai_off_answers_from_the_method_not_not_covered(ws, tmp_path, monkeypatch):
    """Local repro on the real pack (AI off): 'The programme doesn't cover this.' although the Client-fit framework answers it."""
    from operator_ai import member_method, mbang_method
    from operator_ai.agents import coach
    monkeypatch.setattr(config, "METHOD_FILE", PKG_METHOD); mbang_method.load.cache_clear()
    root = _transcripts(tmp_path)
    _wire(monkeypatch, [("Unique Mechanism Mastery", "Name the mechanism your offer runs on and repeat it in every ad.")], "unused", True)
    from operator_ai import llm
    monkeypatch.setattr(llm, "available", lambda: False)   # AI off (no key / paused)
    monkeypatch.setattr(member_method, "_roots", lambda: (root,))
    from types import SimpleNamespace as NS
    from operator_ai import index
    monkeypatch.setattr(index, "get_index", lambda *a, **k: NS(search=lambda *a, **k: [], idf=lambda t: 1.0))
    out = coach.run(Q1, [], "priya")
    a = out["answer"]
    assert "doesn't cover" not in a and not out.get("not_covered_honest"), a
    body = re.sub(r"^\s*_[^_\n]+_\s*", "", a)
    assert len(_split(body)) == 2, a
    assert "value per customer" in a and out["citations"], a      # grounded in the method; the evidence stays internal (owner log)
    assert "From your playbook" not in a and "From your programme" not in a, a   # live-fixes-4: a member is never told which lesson
    mbang_method.load.cache_clear()


@pytest.mark.parametrize("ans,n,want", [
    ("One. Two. Three.\n\nYour move today: act.", 2, 2),
    ("Just one sentence here.\n\nYour move today: do the thing now.", 2, 2),
    ("A. B.\n\n_From your playbook: X_", 1, 1),
])
def test_fit_sentences(ans, n, want):
    from operator_ai import member_method
    out = member_method.fit_sentences(ans, n)
    assert len(_split(out)) == want, out
    assert member_method.sentence_ask("In two sentences, what is it?") == 2 and member_method.sentence_ask("What is a sentence?") is None


# ------------------------------------------------------------------ 6: AI paused / out of credits never shows raw transcript lines
def test_member_with_ai_paused_gets_no_raw_transcript_lines(ws, monkeypatch):
    from operator_ai import llm, tools, index, retrieval
    from operator_ai.agents import coach
    raw = ("So the first thing you do to get clients is you send ten direct messages a day to business owners in your niche. "
           "You offer them a free audit of their ads, and you book the call yourself instead of waiting for inbound leads.")
    _wire(monkeypatch, [("Prospecting", raw)], "unused", True)
    ev = [{"ref": "S1", "quote": raw, "title": "Prospecting", "quality": "ok", "kind": "lesson", "file": "x", "lines": "L1-L2"}]
    monkeypatch.setattr(tools, "evidence_from", lambda *a, **k: ev)
    from types import SimpleNamespace as NS
    hit = {"chunk": NS(id="c1", doc_id="tx:1", path="x/lesson_1.txt", title="Prospecting", text=raw, quality="ok", line_start=1, line_end=2), "score": 9.0, "via": ["bm25"]}
    monkeypatch.setattr(retrieval, "recall", lambda *a, **k: [hit])
    monkeypatch.setattr(retrieval, "rerank", lambda sub, cands, keep=6, use_llm=True: ([hit], "none"))
    monkeypatch.setattr(index, "get_index", lambda *a, **k: NS(search=lambda *a, **k: [{"score": 99.0, "coverage": 1.0}], idf=lambda t: 1.0))   # the passages cover it
    def blocked(*a, **k): raise llm.LLMError("AI budget exhausted")
    monkeypatch.setattr(llm, "chat", blocked)
    out = coach.run("How do I get my first clients?", [], "priya")
    a = out["answer"]
    assert "ten direct messages a day" not in a and "what the lessons say" not in a.lower() and "about this:\n-" not in a, a   # no raw transcript lines
    assert "paused" in a.lower() or "credits" in a.lower(), a          # says why there is no full answer
    assert "don't cover this" not in a, a                              # the lessons do cover it; never claim otherwise
    assert "Prospecting" not in a and "lesson" not in a.lower(), a    # live-fixes-4: grounded, but never names the lesson that covers it


def test_member_out_of_credits_gets_the_plain_out_of_credits_line(ws, monkeypatch):
    from operator_ai import credits
    from operator_ai.agents import coach
    monkeypatch.setattr(credits, "empty", lambda *a, **k: True)
    assert coach._client_ai_paused("How do I get my first clients?", [{"title": "Prospecting"}]) == credits.OUT_MSG


# ------------------------------------------------------------------ 7: a contact's name is not a web search
@pytest.mark.parametrize("q,web", [("What did Tom say about price?", False), ("When is Sarah's call?", False), ("Is Tom Hill a good fit for my offer?", False),
                                   ("What did Sarah Jones say yesterday?", False), ("Who is Sarah Jones?", True),
                                   ("What's the latest news about OpenAI? Include links.", True), ("What is the capital of France?", True),
                                   ("What's new with Nike this week?", True)])
def test_names_are_only_searched_when_asked(q, web):
    from operator_ai import agent_deep_research as D
    assert D.needs_web(q) is web


def test_contact_question_never_reaches_the_web_in_chat(member, monkeypatch):
    from operator_ai import grok_web
    c, _ = member
    called = []
    monkeypatch.setattr(grok_web, "enabled", lambda: True)
    monkeypatch.setattr(grok_web, "ask", lambda *a, **k: called.append(a) or _fake_live("x"))
    _, m = turn(c, "What did Tom say about price?")
    assert not called and not any(e.get("kind") == "web" for e in _cards(m))


# ------------------------------------------------------------------ 9: SMS asks are texts
def test_sms_sequence_prompt_returns_texts_not_emails(member):
    c, _ = member
    _, m = turn(c, "Write a 5-message SMS sequence for no-shows")
    t = m["text"]
    texts = re.findall(r"\*\*Text (\d+) \(day \d+, (\d+) chars\):\*\* (.+)", t)
    assert len(texts) == 5, t[:600]
    assert all(int(n) <= 160 and len(x) <= 160 for _, n, x in texts)
    assert not re.search(r"(?i)\bsubject\b|email 1", t) and "STOP" in texts[0][2]


# ------------------------------------------------------------------ 10: website / booking page are pages, not the VSL funnel
@pytest.mark.parametrize("ask,yes", [("Build me a website for my physio clinic", "Yes, build my website"), ("Make me a booking page", "Yes, build my booking page")])
def test_website_and_booking_page_are_not_the_vsl_funnel(member, ask, yes):
    from operator_ai import tenancy, credits
    c, tn = member
    with tenancy.use(tn): credits.grant(5000, by="test", why="live-fixes-2 test")
    tid, m = turn(c, ask)
    kinds = [e.get("kind") for e in _cards(m)]
    assert "vsl_intake" not in kinds and "VSL" not in m["text"], (kinds, m["text"][:300])
    assert re.search(r"booking-request page", m["text"])
    _, m2 = turn(c, yes, tid)
    site = next(e for e in _cards(m2) if e.get("kind") == "site")["site"]
    labels = [p["label"] for p in site["pages"]]
    assert "VSL page" not in labels and any("Booking" in x or "Application" in x for x in labels), labels
    assert "/s/" in m2["text"] and "VSL" not in m2["text"]


# ------------------------------------------------------------------ 11: CRM pipeline with AI off
@pytest.mark.parametrize("ask", ["Set up my CRM pipeline", "Build me a CRM pipeline for my leads"])
def test_crm_pipeline_setup_is_not_a_dead_end_with_ai_off(member, ask):
    c, _ = member
    _, m = turn(c, ask)
    t = m["text"]
    assert "What do you want me to build" not in t and "What do you sell" not in t, t[:300]
    for s in ("Lead", "Contacted", "Call booked", "Proposal", "Won", "Lost"): assert s in t
    assert "Nothing was created there" in t or "haven't created or changed anything" in t
