"""w3 research-first ads: parser, structure extraction, ranking, sources (ok / blocked / timeout / empty), originality, claims guard,
buyer name scrub, routing and the chat tools. Offline: the browser is a fake that serves CAPTURED PUBLIC PAGES (tests/fixtures)."""
import datetime, json, os, re, time, uuid, pytest
from operator_ai import ad_research as AR, agent_research_ads as ARA, tenancy

FIX = os.path.join(os.path.dirname(__file__), "fixtures")
META = json.load(open(os.path.join(FIX, "meta_adlib_business_coach.json")))
TT = json.load(open(os.path.join(FIX, "tiktok_topads_gb.json")))
TODAY = datetime.date(2026, 10, 31)
OWNER = {"role": "owner", "username": "boss"}

def fake_reader(meta_text=None, tt_text=None, landing=None, slow=0, calls=None):
    def read(url, shots, timeout_s):
        if calls is not None: calls.append(url)
        if slow: time.sleep(slow)
        if "facebook.com/ads/library" in url: return {"text": META["text"] if meta_text is None else meta_text, "shots": {"desk": "/api/assistant/agent/shots/0123456789abcdef_desk.jpg"}}
        if "tiktok.com" in url: return {"text": TT["text"] if tt_text is None else tt_text}
        return landing or {"title": "Art Therapy Coach Certification", "text": "Become a certified coach\nOnline course with live sessions\nGet started today\nWatch the free class", "final_url": url}
    return read

class Turn:
    def __init__(self, text, tid="t1"):
        self.user_text, self.tid, self.steps, self.cards, self.said, self.text = text, tid, [], [], [], ""
    def step(self, sid, label="", status="", detail=""): self.steps.append({"label": label, "status": status, "detail": detail})
    def emit(self, ev, save=True): self.cards.append(ev); return {"at": len(self.cards)}
    def say(self, s): self.said.append(s); self.text += s

@pytest.fixture(autouse=True)
def fresh_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(AR, "_dir", lambda: tmp_path)
    monkeypatch.setenv("OPERATOR_ADLIB_WEB_SCRAPE", "1")   # these tests replay CAPTURED fixtures through the legacy reader (no network)

# ---------------- parser ----------------
def test_parse_meta_ad_library_page():
    ads = AR.parse_adlib(META["text"], today=TODAY)
    assert len(ads) >= 10
    a = ads[0]
    assert a["library_id"] == "660862413460475" and a["advertiser"] == "Dan Lok" and a["started"] == "2025-05-14"
    assert a["days"] == (TODAY - datetime.date(2025, 5, 14)).days and a["multi_versions"] and a["video"] and a["cta"] == "Learn more"
    assert a["url"].endswith("?id=660862413460475") and a["body"].startswith("How can I attract")
    ec = next(x for x in ads if x["advertiser"] == "Efficient Coach" and x["domain"])
    assert ec["domain"] == "efficientcoach.com" and ec["headline"] and not ec["video"]
    assert all("Sorry, we're having trouble" not in x["body"] and "See ad details" not in x["body"] for x in ads)

def test_parse_handles_empty_and_garbage():
    assert AR.parse_adlib("") == [] and AR.parse_adlib("Log in to continue\nLibrary ID: 1\n") == []

def test_hook_types_and_structure():
    assert AR.hook_type("How can I attract the top 1% of my market?") == "question"
    assert AR.hook_type("Don’t call yourself a Coach.") == "contrarian"
    assert AR.hook_type("How to transform dreaded sales calls into effortless closings.") == "how-to"
    assert AR.hook_type("5 mistakes coaches make with ads") == "list"
    assert AR.hook_type("I used to post every day and get nothing.") == "story"
    ad = AR.parse_adlib(META["text"], today=TODAY)[0]
    st = AR.structure(ad)
    assert st["hook_type"] == "question" and st["angle"].startswith("positioning") and st["format"].startswith("video")
    assert st["length"].startswith("long-form") and st["offer"] == "free training video" and st["cta"] == "Learn more"
    assert "talking-head" in st["visual_style"] and "535 days" in st["longevity"]

def test_winners_dedupe_rank_and_variety():
    ads = AR.parse_adlib(META["text"], today=TODAY)
    ws = AR.winners(ads, "business coach")
    assert 1 <= len(ws) <= 5
    from collections import Counter
    assert max(Counter(w["advertiser"] for w in ws).values()) <= 2
    keys = [(w["advertiser"], AR._norm(AR.first_line(w["body"]))[:80]) for w in ws]
    assert len(keys) == len(set(keys))
    assert ws == sorted(ws, key=lambda g: (g["relevance"] > 0, g["score"]), reverse=True)
    w = ws[0]; why = AR.why(w)
    assert any("Running" in x for x in why) and all("guarantee" not in x.lower() for x in why)

def test_tiktok_public_preview_parser():
    cards = AR.parse_tiktok(TT["text"])
    assert len(cards) == 4 and cards[2]["industry"] == "Higher Education" and cards[2]["ctr"] == "Top 59%"
    assert AR.tiktok_relevant(cards[2], "business coach") and not AR.tiktok_relevant(cards[1], "business coach")

def test_keywords():
    assert AR.keywords("online business coaches for women")[0] == "business coach"
    assert AR.keywords("") == ["business coach"]

# ---------------- sources ----------------
def test_research_ok_with_cited_evidence_and_cache():
    calls = []
    r = AR.research("business coach", "Scale Club", reader=fake_reader(calls=calls), searcher=lambda q: [], use_cache=True)
    st = {s["source"]: s["status"] for s in r["sources"]}
    assert st["Meta Ad Library"] == "ok" and st["TikTok Creative Center"] == "ok"
    assert r["winners"] and all(w["url"].startswith("https://www.facebook.com/ads/library/?id=") for w in r["winners"])
    assert all(w["structure"]["hook_type"] and w["why"] for w in r["winners"]) and r["patterns"]["hook_types"]
    assert all("login" not in u.lower() for u in calls)
    n = len(calls)
    r2 = AR.research("business coach", "Scale Club", reader=fake_reader(calls=calls), searcher=lambda q: [])
    assert r2["cached"] and len(calls) == n

def test_research_blocked_source_stops_without_login():
    r = AR.research("business coach", reader=fake_reader(meta_text="You must log in to continue.", tt_text="Log in to continue"), searcher=lambda q: [], use_cache=False)
    st = {s["source"]: s["status"] for s in r["sources"]}
    assert st["Meta Ad Library"] == "blocked" and st["TikTok Creative Center"] == "blocked" and r["winners"] == []

def test_research_no_results_tries_next_keyword_then_reports_empty():
    calls = []
    r = AR.research("artisan cheese makers", reader=fake_reader(meta_text="~0 results", tt_text="", calls=calls), searcher=lambda q: [], use_cache=False)
    metas = [s for s in r["sources"] if s["source"] == "Meta Ad Library"]
    assert metas and all(s["status"] == "empty" for s in metas) and len([c for c in calls if "facebook" in c]) >= 2
    concepts = AR.adapt(r, "Cheese Club", "artisan cheese makers")
    assert concepts and concepts[0]["copy"]["headline"]   # still builds from principles, never crashes

def test_research_timeout_is_reported(monkeypatch):
    monkeypatch.setattr(AR, "_timed", lambda fn, secs: (_ for _ in ()).throw(TimeoutError("no answer within 1s")))
    r = AR.research("business coach", reader=fake_reader(), searcher=lambda q: [], use_cache=False)
    assert {s["status"] for s in r["sources"]} == {"timeout"} and r["winners"] == []

def test_research_reader_error_never_raises():
    def boom(url, shots, t): raise RuntimeError("browser crashed")
    r = AR.research("business coach", reader=boom, searcher=lambda q: [], use_cache=False)
    assert all(s["status"] == "error" for s in r["sources"])

# ---------------- adapt / originality / claims ----------------
def _res():
    return AR.research("business coach", "Scale Club", reader=fake_reader(), searcher=lambda q: [], use_cache=False)

def test_adapt_borrows_structure_not_words():
    r = _res(); cs = AR.adapt(r, "Scale Club", "business coaches")
    assert cs and all(not c.get("blocked") for c in cs)
    for c in cs:
        assert c["from"]["url"].startswith("https://www.facebook.com/ads/library/?id=") and c["borrowed"] and c["claims_check"] == "passed"
        assert AR.originality(json.dumps(c["copy"]), r) == []
        assert "dan lok" not in json.dumps(c["copy"]).lower() and "efficient coach" not in json.dumps(c["copy"]).lower()

def test_originality_rejects_verbatim_and_brand():
    r = _res(); w = r["winners"][0]
    assert AR.originality(w["body"][:200], r)
    assert AR.originality(f"Learn from {w['advertiser']} today", r)
    assert AR.originality("A calm, simple plan for coaches who want clearer messaging", r) == []

def test_llm_verbatim_or_claims_copy_is_replaced(monkeypatch):
    from operator_ai import llm
    r = _res(); src = r["winners"][0]["body"]
    outs = iter([{"headline": "Make $10k/month guaranteed", "primary_text": "Only 3 spots left. \"Changed my life\" - Sarah", "cta": "Book now"},
                 {"headline": src[:80], "primary_text": src[:600], "cta": "Learn more"}, {"headline": "Fine hook for coaches", "primary_text": "Clear words.", "cta": "Watch now"}])
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: (next(outs), {}))
    cs = AR.adapt(r, "Scale Club", "business coaches")
    blob = json.dumps([c.get("copy") for c in cs]).lower()
    assert "$10k" not in blob and "guarantee" not in blob and "sarah" not in blob and "only 3 spots" not in blob
    assert all(AR.originality(json.dumps(c["copy"]), r) == [] for c in cs if c.get("copy"))

@pytest.mark.parametrize("bad", ["Make $10k/month from home", "Results guaranteed in 30 days", "Only 5 spots left", "Money-back promise, risk-free",
                                 "Learn the MBang method", "Here's what my clients say"])
def test_preflight_blocks_claims(bad):
    ok, why = AR.preflight({"headline": bad, "bullets": [], "hook_lines": []})
    assert not ok and why

def test_preflight_passes_clean_copy():
    ok, why = AR.preflight({"headline": "Stop guessing your message", "sub": "A clear plan, step by step", "cta": "Watch the free training", "bullets": ["One offer"], "hook_lines": []})
    assert ok, why

# ---------------- buyer tenant ----------------
def test_buyer_never_sees_programme_names():
    t = f"w3{uuid.uuid4().hex[:8]}"; tenancy.provision(t, "Buyer Co", "client", owner_username="boss", owner_password="correct-horse-battery-1")
    text = META["text"].replace("Dan Lok", "Jeremy Haynes", 1)
    with tenancy.use(t):
        r = AR.research("business coach", reader=fake_reader(meta_text=text), searcher=lambda q: [], use_cache=False, buyer=True)
        assert all("haynes" not in (w["advertiser"] + w["body"]).lower() for w in r["winners"])
        pr = AR.principles(OWNER)
        assert pr and not re.search(r"mbang|haynes|fladlien|devin", json.dumps(pr), re.I)
        card = ARA._card(r, AR.adapt(r, "Offer", "coaches"), pr)
        assert not re.search(r"m-?bang|haynes|fladlien|devin", json.dumps(card), re.I)

# ---------------- routing + tools ----------------
@pytest.mark.parametrize("q,tool", [("research winning ads in my niche", "ad_research"), ("what ads are working for business coaches?", "ad_research"),
                                    ("show me the top ads in the meta ad library for life coaches", "ad_research"),
                                    ("make me ads based on what's working in my niche", "research_ads"),
                                    ("research the best ads for golf coaches and make me 3 ads", "research_ads")])
def test_routes(q, tool):
    p = ARA.fast(q, "t", OWNER)
    assert p and p[0]["calls"][0]["tool"] == tool

@pytest.mark.parametrize("q", ["make me an ad", "make me ads and run them", "how are my ads doing", "don't research ads, just make one"])
def test_does_not_steal_other_routes(q):
    assert ARA.fast(q, "t", OWNER) is None

def test_member_gets_research_not_make():
    p = ARA.fast("make me ads based on what's winning in my niche", "t", {"role": "member", "username": "m"})
    assert p[0]["calls"][0]["tool"] == "ad_research"

def test_fast_plan_chain_routes_research():
    from operator_ai import agent_plus
    p = agent_plus.fast_plan("research winning ads in my niche", "t", OWNER)
    assert p and p[0]["calls"][0]["tool"] == "ad_research"

def test_tool_ad_research_emits_cited_card(monkeypatch):
    monkeypatch.setattr(AR, "_read", fake_reader()); monkeypatch.setattr("operator_ai.browse.search", lambda q, n=6: [])
    turn = Turn("research winning ads for business coaches")
    r = ARA.t_ad_research(turn, "s1", {}, OWNER)
    assert r["status"] == "ok" and r["winners"] > 0
    card = next(c for c in turn.cards if c.get("kind") == "ad_research")
    assert card["winners"][0]["url"].startswith("https://www.facebook.com/ads/library/?id=") and card["winners"][0]["why"] and card["winners"][0]["borrow"]
    assert card["sources"] and card["concepts"] and card["label"].startswith("Public, read-only")
    assert any("Researching winning ads" in s["label"] for s in turn.steps)

def test_tool_research_ads_queues_launch_behind_approval(monkeypatch):
    from operator_ai import agent_meta, creative_jobs
    monkeypatch.setattr(ARA.member_context, "profile", lambda *a, **kw: {
        "offer": "Sales practice lab", "niche": "business coaches", "mechanism": "Rehearse a discovery call"})
    monkeypatch.setattr(AR, "_read", fake_reader()); monkeypatch.setattr("operator_ai.browse.search", lambda q, n=6: [])
    jobs = {}
    def start(kind, aspect=None, prompt=None, user="-", copy=None, inhouse=False, **k):
        jid = f"j{len(jobs)}"; jobs[jid] = {"id": jid, "kind": kind, "status": "done", "file": f"{jid}.png", "copy": copy, "source": "inhouse" if inhouse else "higgsfield", "inhouse": inhouse}; return jobs[jid]
    monkeypatch.setattr(creative_jobs, "start", start); monkeypatch.setattr(creative_jobs, "get", lambda j: jobs.get(j))
    monkeypatch.setattr(agent_meta, "creative_inputs", lambda tid, user, job_ids=None, limit=4: [{"kind": "image", "path": "/x.png", "headline": jobs[j]["copy"]["headline"], "text": "", "cta": "LEARN_MORE", "job": j} for j in job_ids][:limit])
    seen = {}
    def propose(turn, sid, user, text, crs): seen["crs"] = crs; return {"tool": "meta_launch", "status": "awaiting_approval", "final": True}
    monkeypatch.setattr(agent_meta, "_propose_launch", propose)
    turn = Turn("make me ads based on what's working for business coaches")
    r = ARA.t_research_ads(turn, "s1", {}, OWNER)
    assert r["status"] == "awaiting_approval" and seen["crs"] and all(x["text"] for x in seen["crs"])
    assert sum(1 for j in jobs.values() if not j["inhouse"]) <= 1          # at most one Higgsfield hero, the rest in-house
    assert any(c.get("kind") == "ad_research" for c in turn.cards) and any(c.get("kind") == "creative" for c in turn.cards)

def test_research_ads_is_owner_only():
    turn = Turn("make me ads based on what's working")
    r = ARA.t_research_ads(turn, "s1", {}, {"role": "member", "username": "m"})
    assert r["status"] == "not_allowed"

def test_brief_context_uses_cache_only(monkeypatch):
    assert ARA.brief_context() == ""
    _res()
    ctx = ARA.brief_context()
    assert ctx.startswith("WHAT'S WINNING") and "never the words" in ctx


def test_research_before_writing_is_research_only_and_niche_is_clean():
    u = {"username": "owner", "role": "owner"}
    plan, _ = ARA.fast("Research winning ads for business coaches before we write anything", 1, u)
    assert plan["calls"][0]["tool"] == "ad_research"
    niche, *_ = ARA._niche_offer(u, "Research winning ads for business coaches before we write anything")
    assert niche == "business coaches"

def test_principles_drop_transcript_filler():
    assert not AR._principle_ok("So when I was talking about this year, especially the first two ones, it's pretty easy, it's literally the ad creative.")
    assert not AR._principle_ok("What is it that is not really getting these people to click on this ad on this link?")
    assert AR._principle_ok("Call out the exact person in the first line of the ad so the right people stop scrolling.")

def test_landing_pages_deduped_by_domain():
    calls = []
    res = AR.research("business coach", "Offer", "GB", use_cache=False, reader=fake_reader(calls=calls), searcher=lambda q: [])
    assert sum(1 for w in res["winners"] if w.get("domain")) >= 2
    lp = [u for u in calls if "facebook.com" not in u and "tiktok.com" not in u]
    assert lp
    hosts = [u.split("//")[-1].split("/")[0] for u in lp]
    assert len(hosts) == len(set(hosts))

def test_transient_browser_error_is_retried_once():
    calls, n = [], {"i": 0}
    base = fake_reader(calls=calls)
    def flaky(url, shots, timeout_s):
        if "facebook.com" in url and n["i"] == 0:
            n["i"] += 1; raise RuntimeError("chrome failed to start")
        return base(url, shots, timeout_s)
    res = AR.research("business coach", "Offer", "GB", use_cache=False, reader=flaky, searcher=lambda q: [])
    assert res["sources"][0]["status"] == "ok" and res["winners"]

def test_landing_headline_skips_cookie_banners():
    lp = AR.parse_landing({"title": "T", "text": "Keep Alison Free For All, Click Accept All\nGet App\nBecome a certified business coach in twelve weeks\nWatch the free class"})
    assert lp["headline"].startswith("Become a certified") and lp["cta"] == "Watch the free class"

def test_principles_drop_more_filler():
    for s in ("Obviously you have ad scripts, aka the copy for the ads, but also like where is it filmed.",
              "That’s why you need a systematic approach to test multiple creative variables at once.",
              "If you start being below like 1.7, let's say 1.5, then you might have a problem with the ad creative itself."):
        assert not AR._principle_ok(s)


def test_adlib_dates_in_uk_order():
    txt = META["text"]
    uk = re.sub(r"([A-Z][a-z]{2}) (\d{1,2}), (\d{4})", r"\2 \1 \3", txt)
    assert uk != txt
    a, b = AR.parse_adlib(txt, datetime.date(2026, 10, 31)), AR.parse_adlib(uk, datetime.date(2026, 10, 31))
    assert [x["days"] for x in a] == [x["days"] for x in b] and any(x["days"] for x in b)
    assert AR._dates("14 May 2025 - 2 Jun 2025") == [datetime.date(2025, 5, 14), datetime.date(2025, 6, 2)]


def test_off_niche_ads_dropped_when_enough_on_niche():
    ws = AR.winners(AR.parse_adlib(META["text"], datetime.date(2026, 10, 31)), "business coaches")
    assert len(ws) >= 3 and all(w["relevance"] > 0 for w in ws)
    assert ws[0]["relevance"] >= max(w["relevance"] for w in ws)


def test_unconfirmed_generic_offer_stops_before_any_render(monkeypatch):
    from operator_ai import creative_jobs
    monkeypatch.setattr(ARA.member_context, "profile", lambda *a, **kw: {})
    monkeypatch.setattr(AR, "_read", fake_reader())
    monkeypatch.setattr("operator_ai.browse.search", lambda q, n=6: [])
    monkeypatch.setattr(creative_jobs, "start", lambda *a, **kw: pytest.fail("no speculative render"))
    result = ARA.t_research_ads(Turn("make ads based on what's working for business coaches"), "s1", {}, OWNER)
    assert result["status"] == "needs_brief"
