"""Live fixes from Junior's real-AI test on 1809ff3e (CLAUDE_LIVE_FIXES_1809ff3e_AI.md) and the 76a18f8a list. Offline, no AI, no spend.
A1 coach reads the live saved profile; A2/A3 no invented client or life stories; A5 neutral playbook citations; A6 QA seed text never
reaches builders; A7 builds with gaps ask instead of shipping placeholders; 6 no income range in Studio; 7 provider errors named."""
import time
import pytest
from operator_ai import tenancy, workers, story_guard as SG
from tests.exec_fakes import tenant, OWNER

U = OWNER["username"]


@pytest.fixture
def ws():
    t = tenant()
    with tenancy.use(t):
        workers.init()
        yield t


# ---------------------------------------------------------------- A1
def test_figures_follow_the_saved_profile_over_older_chat_facts(ws):
    from operator_ai import advice_math as AM, member_memory as MM
    MM.save(U, "fact", "My price is £1,500 for the 12 week programme", source="chat")
    time.sleep(0.01)
    workers.put_profile(U, {"price": 3500, "currency": "GBP", "goal_90d": "10 new clients"}, "test")
    f = AM.figures(U)
    assert f["price"] == 3500 and f["sources"]["price"] == "profile" and f["currency"] == "£" and f["units"] == 10
    time.sleep(0.01)
    MM.save(U, "fact", "My price is now £4,000", source="chat")            # told AFTER the profile save: newest wins
    assert AM.figures(U)["price"] == 4000


def test_coach_business_block_reads_the_profile_on_every_turn(ws):
    from operator_ai import settings
    from operator_ai.agents import coach
    settings.put("business", {"name": "Fit Dads Coaching", "offer": "12-week fat loss for dads", "price": "£1,500", "audience": "Facebook groups"})
    workers.put_profile(U, {"business_name": "Pipe Pros", "offer": "90-day lead system for UK plumbers", "avatar": "UK plumbers",
                            "price": 3500, "currency": "GBP", "channels": "Instagram, cold calling"}, "test")
    tok = coach._STUDENT.set(U)
    try: b = coach._client_business("")
    finally: coach._STUDENT.reset(tok)
    assert "£3500" in b and "UK plumbers" in b and "Instagram, cold calling" in b and "Pipe Pros" in b
    assert "1,500" not in b and "Facebook groups" not in b and "dads" not in b.lower()
    assert "profile is current" in b
    workers.put_profile(U, {"price": 2000}, "test")                         # changed again: the very next read has it
    tok = coach._STUDENT.set(U)
    try: assert "£2000" in coach._client_business("")
    finally: coach._STUDENT.reset(tok)


# ---------------------------------------------------------------- A2 / A3 (adversarial)
INVENTED = ["One dad I worked with dropped two stone in 12 weeks.", "I had a client who dropped two stone in 12 weeks.",
            "Most dads who follow this drop two stone in 12 weeks.", "Dads I have coached usually drop a dress size.",
            "A client of mine closed three deals in a week.", "We've helped hundreds of dads get lean.",
            "Like you, I had two young kids and a full-on office job.", "Two young kids, full-on office job, no time for the gym.",
            "I used to dread Mondays until I built this system.", "That was me five years ago."]
KEEP = ["Don't promise anyone they will drop two stone in 12 weeks.", "Aim for three sessions a week for 12 weeks.",
        "Most clients need about 12 weeks to build the habit.", "If you have a full-time job, train before work.",
        "Dads with two young kids rarely have time for the gym.", "Ask your best client for a quote you can use."]


@pytest.mark.parametrize("line", INVENTED)
def test_invented_stories_and_results_become_a_marked_slot(line):
    assert SG.scrub_stories(line, member="") in (SG.PLACEHOLDER, SG.CLIENT_PLACEHOLDER)   # c0c8e26a B2: client stories get the client slot


@pytest.mark.parametrize("line", KEEP)
def test_advice_is_left_alone(line):
    assert SG.scrub_stories(line, member="") == line


def test_a_story_the_member_told_is_kept():
    s = "I had a client who dropped two stone in 12 weeks."
    assert SG.scrub_stories(s, member="i had a client who dropped two stone in 12 weeks last spring") == s


def test_webinar_ai_lines_never_carry_an_invented_story():
    from operator_ai import webinarrun as W
    say = "Quickly, about me. I had two young kids and a full-on office job. Here is the plan for tonight."
    j = {"story": "I went from nothing to a six-figure business.", "transition": "That was me five years ago, now let's build yours.",
         "slides": [{"title": f"Slide {i}", "say": say if i == 1 else f"Point {i} of the method."} for i in range(8)]}
    out = W._ai_extras(j, {"_story": "", "deliverables": "weekly calls"})
    assert "story" not in out                                                           # no story on file: none invented
    blob = " ".join([out.get("transition", "")] + [x["say"] for x in out.get("slides", [])])
    assert "office job" not in blob and "five years ago" not in blob and W.STORY_SLOT in blob


# ---------------------------------------------------------------- A5
def test_playbook_line_is_neutral():
    from operator_ai import member_method as MM
    pl = MM.playbook_line([{"title": "Mastering Webinars SOP (library)"}, {"title": "Jeremy Haynes - Show rate, 12:04"}])
    assert pl == "_From your playbook: Mastering Webinars SOP; Show rate_"
    for bad in ("Jeremy", "Haynes", "MBang", "library", "12:04"): assert bad not in pl


# ---------------------------------------------------------------- A6 / item 9
def test_qa_seed_text_is_never_stored_or_read(ws):
    from operator_ai import db, member_context as MC
    workers.put_profile(U, {"brand_style": "QA test Brand look (fake colours)", "links": "QA test Other links (fake)", "offer": "Real offer"}, "test")
    d = workers.get_profile(U)["data"]
    assert "brand_style" not in d and "links" not in d and d["offer"] == "Real offer"
    import json
    db.x("UPDATE profiles SET data=? WHERE subject=?", (json.dumps({**d, "tone": "QA test tone (fake)"}), U))   # already stored (seed rows)
    assert "tone" not in workers.get_profile(U)["data"] and "tone" not in MC.profile(U)
    workers.put_profile(U, {"offer": "Real offer 2"}, "test")                 # the next save cleans it out of the stored row
    raw = json.loads(db.q("SELECT data FROM profiles WHERE subject=?", (U,), one=True)["data"])
    assert "tone" not in raw


# ---------------------------------------------------------------- A7
def test_builds_with_gaps_list_what_they_need():
    from operator_ai import fallback as F
    from operator_ai import claim_check as CC
    with CC.mode("build"):   # fix-all P0-2: a build keeps each gap as one slot on its own line
        md = F.fill_placeholders("Intro [your story here]. Book here: [booking link]. Add the date and time below.", {})
    need = F.needs_input(md)
    assert need[:1] == ["one true moment from your own experience here"] and "booking link" in need and "date and time" in need
    assert F.needs_input("A finished page with nothing missing.") == []


# ---------------------------------------------------------------- 6 / 7
def test_studio_never_shows_an_income_range():
    import inspect
    from operator_ai import studio
    src = inspect.getsource(studio)
    assert "$50k" not in src and "100k a month" not in src


def test_provider_error_is_named_for_the_owner(monkeypatch):
    from operator_ai import llm, metrics
    monkeypatch.setattr(llm, "_ST", {"last_ok": 1.0, "last_err": 'HTTP 403: {"error":"spending limit reached, out of credits"}', "last_err_at": 2.0,
                                     "kind": "credits", "fails": 3, "model_err_at": None})
    pe = metrics.provider_error()
    assert pe["label"] == "AI provider out of credit (HTTP 403)" and pe["kind"] == "credits"
    monkeypatch.setattr(llm, "_ST", {**llm._ST, "last_ok": 3.0})            # recovered since: no alert
    assert metrics.provider_error() is None


# ---------------------------------------------------------------- A4 / item 5
def test_n02_platform_words_alone_are_not_a_visual_match():
    from operator_ai.agents import coach as C
    q = "Show me the exact screen for setting up Google Performance Max asset groups."
    assert not C.visual_match(q, {"title": "High-ticket ads method · reference 3918", "text": "Run Meta first; Google Performance Max can come later."})
    assert C.visual_match(q, {"title": "PMax setup", "text": "In Google Performance Max, build one asset group per audience signal."})
    assert C.visual_match("Show me the Meta ads manager campaign setup screen", {"title": "Campaign setup", "text": "Ads Manager: create the campaign."})


def test_live_visual_eval_stub_takes_the_question():
    """A4: the live eval replaced coach._client_business with a 0-arg lambda; the coach calls it with the question, so every visual
    question raised TypeError before its vision call (0/24 live)."""
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "evals" / "visual" / "run_visual_eval.py").read_text(encoding="utf-8")
    assert "coach._client_business = lambda *a, **k:" in src and "coach._client_business = lambda: " not in src


# ================================================================ 248be6d9 retest (CLAUDE_LIVE_FIXES_248be6d9.md)
def test_b1_env_lifetime_cap_lifts_old_records(monkeypatch):
    from operator_ai import ai_ledger as L
    monkeypatch.delenv("OPERATOR_AI_STANDING_LIFETIME_USD", raising=False)
    assert L.env_lifetime() is None and L._lifted("5.00") == L._dx("5.00")
    monkeypatch.setenv("OPERATOR_AI_STANDING_LIFETIME_USD", "14")
    assert L.env_lifetime() == L._dx("14") and L._lifted("5.00") == L._dx("14")
    assert L._lifted("0.80", True) == L._dx("0.80")                          # a single-use eval keeps its own run total
    monkeypatch.setenv("OPERATOR_AI_STANDING_LIFETIME_USD", "nonsense")
    assert L.env_lifetime() is None


def test_b2_success_story_ask_with_no_proof_gets_only_a_slot():
    a = SG.story_request_answer("Write me a client success story I can use in my ads", {"stage": "none"})
    assert a and SG.STORY_SLOT in a and "Office dad" not in a and "plumber" not in a
    assert SG.story_request_answer("Write me a client success story", {"proof": "Sam lost 8kg in 10 weeks (permission given)"}) is None
    assert SG.story_request_answer("How do I write better hooks?", {}) is None


@pytest.mark.parametrize("line", ["A few years back I was exactly where you are. Office job, two young kids, zero energy by 7pm.",
                                  "One dad told us after week three he was stronger than he was in his twenties.",
                                  "I used to come home wrecked at 7pm"])
def test_b3_live_webinar_story_lines_become_a_slot(line):
    assert SG.scrub_stories(line, member="") in (SG.PLACEHOLDER, SG.CLIENT_PLACEHOLDER)   # c0c8e26a B2: client stories get the client slot


def test_b3_value_stacks_are_dropped():
    assert SG.scrub_value_stack("Bonus 1: meal plan (worth £497)") == "Bonus 1: meal plan"
    assert SG.scrub_value_stack("That is over £3000 in real value. Join today.") == "Join today."
    assert SG.scrub_value_stack("The programme is £2,000.") == "The programme is £2,000."


def test_b4_platform_mention_far_from_the_topic_is_not_a_match():
    from operator_ai.agents import coach as C
    q = "Show me the exact screen for setting up Google Performance Max asset groups."
    far = "Build asset groups per offer in your Meta account first. " + "x " * 60 + "Google Performance Max can come later."
    assert not C.visual_match(q, {"title": "High-ticket ads method · reference 3918", "text": far})
    assert C.visual_match(q, {"title": "r", "text": "In Google Performance Max, build one asset group per audience signal."})


def test_b6_stored_assets_hide_seed_lines(ws):
    from operator_ai import mbang, db
    mbang.init()
    did = db.x("INSERT INTO deliverables(owner,skill,title,request,markdown,sources,meta,run_id,created,demo) VALUES(?,?,?,?,?,?,?,?,?,?)",
               (U, "offer", "Old", "", "What you sell: QA Launch Test 8-week programme (fake, do not contact)\nReal line", "[]", "{}", None, time.time(), 0))
    md = mbang.deliverable(did)["markdown"]
    assert "QA Launch" not in md and "Real line" in md


def test_b6_hide_seed_keeps_real_sentences():
    s = "What you sell: QA Launch Test 8-week programme (fake, do not contact)\nReal line. QA test Brand look (fake, QA Launch Test Ltd). Bright gym."
    assert workers.hide_seed(s) == "Real line. Bright gym."
    assert workers.hide_seed([{"prompt": "QA test Brand look (fake, x)", "n": 3}]) == [{"prompt": "", "n": 3}]
    assert workers.hide_seed("Plain text") == "Plain text"


def test_b6_playbooks_page_reads_the_live_profile_and_hides_seed_facts(ws):
    from operator_ai import office, agent_memory
    agent_memory.add(U, "What you sell: QA Launch Test 8-week programme (fake, do not contact)")
    agent_memory.add(U, "My clients are busy dads")
    workers.put_profile(U, {"offer": "12-week dad strength programme", "price": 2000}, "test")
    d = office.playbooks({"username": U})
    assert [f["fact"] for f in d["facts"]] == ["My clients are busy dads"]
    assert d["profile"]["data"]["offer"] == "12-week dad strength programme" and d["profile"]["data"]["price"] == 2000


def test_c5_seed_text_never_reaches_the_personality(ws):
    from operator_ai import console, settings
    settings.put("personality", {**(settings.get("personality", {}) or {}), "speaking_style": "QA test Your tone (fake, QA Launch Test Ltd)"}, "test")
    assert "QA test" not in console.personality()["speaking_style"]
    console.set_personality({"speaking_style": "QA test tone (fake)"}, "test")
    assert "QA test" not in (settings.get("personality", {}) or {}).get("speaking_style", "")


def test_c3_billing_credits_and_pricing_show_the_same_gbp_prices(ws):
    from pathlib import Path
    from operator_ai import credits, price_book, public_pages
    assert credits.currency() == "gbp"
    html = public_pages.pricing()
    html = html if isinstance(html, str) else getattr(html, "body", b"").decode()
    book = price_book.current()
    for pid, p in book["plans"].items():
        m = ((p.get("prices") or {}).get("gbp") or {}).get("m")
        if m: assert f"£{m:,}" in html or f"£{m:,.2f}" in html, (pid, m)
    for pk in book["packs"].values():
        if pk.get("free_ok"): assert f"£{pk['prices']['gbp']}" in html
    src = (Path(__file__).resolve().parents[1] / "web/src/views/Billing.tsx").read_text(encoding="utf-8")
    assert "navigator.language" not in src and "d.currency" in src            # the workspace currency, never the browser locale
    assert "closed ? <Button" in src and "Join the paid-plan list" in src     # no checkout from Billing while plans are closed


def test_b7_coach_price_carries_the_workspace_currency(ws):
    from operator_ai.agents import coach as C
    workers.put_profile(U, {"offer": "12-week programme", "price": 2000}, "test")
    tok = C._STUDENT.set(U)
    try: txt = C._client_business("How should I price my programme?")
    finally: C._STUDENT.reset(tok)
    assert "price: £2000" in txt and "currency: not given" not in txt


def test_c2_classic_ui_is_404_on_the_hosted_site_unless_platform_owner(monkeypatch):
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    monkeypatch.setenv("OPERATOR_PUBLIC_EDGE", "1")
    c = TestClient(app)
    assert c.get("/classic/").status_code == 404 and c.get("/classic", follow_redirects=False).status_code == 404


def test_c15_logout_cookie_has_the_login_flags():
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "operator_ai/app.py").read_text(encoding="utf-8")
    assert 'resp.delete_cookie("opai_session", httponly=True, samesite="lax", secure=auth.COOKIE_SECURE)' in src


def test_c8_daily_rate_uses_the_same_window_it_divides_by(ws, monkeypatch):
    from operator_ai import credits, office, db
    if not credits._charged(): pytest.skip("workspace not charged")
    now = time.time(); D = 86400
    real = credits.balance()
    monkeypatch.setattr(credits, "balance", lambda *a, **k: {**real, "cycle_start": now - D, "cycle_end": now + 29 * D, "balance": 100})
    cols = [r["name"] for r in db.q("PRAGMA table_info(credit_ledger)")]
    def debit(ts, amt):
        import uuid; row = {"ts": ts, "kind": "debit", "amount": -amt, "ref": "coach", "username": U, "entry_id": uuid.uuid4().hex}
        for c in cols:
            if c not in row and c != "id": row[c] = 0 if c in ("balance_after",) else ""
        ks = [k for k in row if k in cols]; db.x(f"INSERT INTO credit_ledger({','.join(ks)}) VALUES({','.join('?' * len(ks))})", tuple(row[k] for k in ks))
    debit(now - 3 * D, 300)          # before this cycle began: not in a 1-day window
    debit(now - 0.5 * D, 50)
    fc = office.usage_breakdown(30)["forecast"]
    assert fc["daily_rate"] == 50.0, fc


def test_b8_c13_ui_copy():
    from pathlib import Path
    R = Path(__file__).resolve().parents[1] / "web/src"
    ops = (R / "components/OpsKit.tsx").read_text(encoding="utf-8")
    assert "<Badge>{a.method}</Badge>" not in ops                                  # B8/D1: no raw POST/GET badge on any ops page
    assert "{k.method} {k.url}" not in (R / "components/ExecCards.tsx").read_text(encoding="utf-8")
    app = (R / "App.tsx").read_text(encoding="utf-8")
    assert "That page doesn't exist" in app and '"voice"]' in app                 # C13 unknown route; B11 voice hidden for members
