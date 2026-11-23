"""CLAUDE_FIX_ALL_81b79317 P0-5: one lead-search path, qualifiers parsed out of the niche, off-niche and weak rows filtered, the honest
revenue line, and clean house openers (no "coaches in", no "/mo", no "[your name]", no question).

Live 81b79317: "find 10 fitness coaches doing $20k/mo on Instagram" sent the whole phrase to search, labelled "Colby Carter | Ecommerce
Coach" as fitness, and drafted "…while looking at coaches in fitness coaches doing /mo… [your name]". Everything here is faked: a stub
search, no network, no model."""
import json
import re
import uuid

import pytest
pytestmark = pytest.mark.usefixtures("lead_auto_add_on")   # JI-04: these tests cover leads already in Leads (owner auto-add on); the default is tests/test_ji04_lead_auto_add_off.py

from operator_ai import db, exec_hub as hub, llm, tenancy, workers
from operator_ai import lead_search as LS, prospect_finder as PF, outreach_loop as OL, agent_web as AW

PW = "correct-horse-battery-1"
ASK = "find 10 fitness coaches doing $20k/mo on Instagram"
PROF = {"business_name": "Funnel Fix Studio", "offer": "a done-for-you webinar funnel", "avatar": "fitness coaches doing $20k/mo",
        "result": "more booked calls from the content they already post", "pain": "a calendar that stays empty"}

HITS = [
    {"title": "Jane Doe | Online Fitness Coach (@janedoefit) • Instagram photos and videos", "url": "https://www.instagram.com/janedoefit/",
     "snippet": "Online fitness coach for busy mums. 12-week programme. Book a call: calendly.com/janedoe"},
    {"title": "Colby Carter | Ecommerce Coach (@colbycarter) • Instagram photos and videos", "url": "https://www.instagram.com/colbycarter/",
     "snippet": "Ecommerce coach helping store owners scale. Apply now: stan.store/colby"},
    {"title": "FitFuel Wear (@fitfuelwear) • Instagram photos and videos", "url": "https://www.instagram.com/fitfuelwear/",
     "snippet": "Fitness apparel brand. Shop the new drop. Free UK delivery."},
    {"title": "Mike Lift | Fitness Coach (@mikelift) • Instagram photos and videos", "url": "https://www.instagram.com/mikelift/",
     "snippet": "Fitness coach. Daily workouts and mindset."},
]
SEEN = []


def stub_search(q, n=10):
    SEEN.append(q)
    return [dict(h) for h in HITS]


class Turn:
    def __init__(self, text): self.user_text, self.events, self.text, self.tid = text, [], "", 1
    def emit(self, ev): self.events.append(ev); return ev
    def step(self, sid, **kw): return self.emit({"t": "step", "id": sid, **kw})
    def say(self, t, pace=True): self.text += t + "\n"
    def question(self, t, opts): self.text += t
    def cards(self, kind): return [e for e in self.events if e.get("t") == "card" and e.get("kind") == kind]


@pytest.fixture
def ws(monkeypatch):
    monkeypatch.setenv("OPERATOR_SEARCH_PROVIDER", "brave"); monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "test-not-real")
    monkeypatch.setattr(LS, "search", stub_search)
    with db.use(db.DB): db.init()
    t = f"ls{uuid.uuid4().hex[:8]}"
    owner = f"owner.{t}@fitfunnel.example"
    tenancy.provision(t, f"Lead search {t} (TEST DELETE ME)", "client", owner_username=owner, owner_password=PW)
    def no_network(*a, **k): raise AssertionError("a test touched the network")
    import urllib.request
    monkeypatch.setattr(urllib.request, "urlopen", no_network)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: (_ for _ in ()).throw(llm.LLMError("model faked off in tests")))
    monkeypatch.setattr(llm, "available", lambda: False)
    with tenancy.use(t):
        db.init(); hub.load_areas(); hub._init(); workers.init()
        workers.put_profile(owner, PROF, "test")
        yield {"t": t, "owner": owner, "user": {"username": owner, "role": "owner"}}


def _bad(text):
    """Every way a broken opener has shown up live."""
    t = text or ""
    out = [x for x in ("coaches in", "/mo", "[your name]", "?", "Add:", "_(add", "[First Name]", "  ") if x in t]
    if re.search(r"\$\s?\d|\b\d+k\b", t): out.append("a figure")
    return out


# ---------------------------------------------------------------- parsing
def test_qualifiers_are_parsed_out_of_the_niche():
    icp, plats, n = LS.parse_icp(ASK)
    assert icp["niche"] == "fitness coaches" and plats == ["instagram"] and n == 10
    assert icp["revenue_min"] == 20000 and icp["revenue_period"] == "month" and icp["revenue_text"] == "$20k/mo"
    icp, _, _ = LS.parse_icp("get me 5 business coaches making 20k a month on instagram")
    assert icp["niche"] == "business coaches" and icp["revenue_min"] == 20000 and icp["revenue_period"] == "month"
    icp, _, _ = LS.parse_icp("find 8 6-figure fitness coaches on tiktok")
    assert icp["niche"] == "fitness coaches" and icp["revenue_min"] == 100000 and icp["revenue_text"] == "6-figure"
    icp, _, n = LS.parse_icp("find 12 fitness coaches for busy dads on instagram with 10k+ followers")
    assert icp["niche"] == "fitness coaches for busy dads" and icp["min_followers"] == 10000 and n == 12 and "revenue_min" not in icp
    # the chat parser IS the lead-search parser (one path)
    assert AW.icp_from(ASK)[0]["niche"] == "fitness coaches" and AW.icp_from(ASK)[0]["revenue_text"] == "$20k/mo"


def test_search_query_never_carries_the_qualifier(ws):
    SEEN.clear()
    LS.find(ASK, user=ws["user"])
    assert SEEN and all("20k" not in q and "$" not in q and "/mo" not in q and "doing" not in q for q in SEEN), SEEN


# ---------------------------------------------------------------- filtering + honest revenue line
def test_only_matched_niche_rows_and_the_revenue_line(ws):
    r = LS.find(ASK, user=ws["user"])
    handles = [x["handle"] for x in r["rows"]]
    assert handles == ["janedoefit"], handles   # ecommerce coach (off-niche), fitness brand (not a coach), no-offer coach: all out
    assert all(x["niche"] == "fitness coaches" and x["fit"] >= LS.MIN_FIT for x in r["rows"])
    assert ("Revenue can't be verified from public profiles, so I didn't filter on $20k/mo; I kept profiles that show signs of an "
            "established offer (booking link, programme page).") in r["message"]
    assert "Nobody has been contacted" in r["message"]
    leads = db.q("SELECT name, answers FROM leads")
    assert [l["name"] for l in leads] == ["Jane Doe | Online Fitness Coach"] and "Colby" not in json.dumps(leads)


def test_off_niche_row_is_never_labelled_with_the_requested_niche():
    icp, plats, _ = LS.parse_icp(ASK)
    rows = PF.find(icp, plats, limit=10, enrich_pages=False, search=stub_search)
    colby = next(x for x in rows if x["handle"] == "colbycarter")
    brand = next(x for x in rows if x["handle"] == "fitfuelwear")
    assert colby["niche_match"] is False and colby["niche"] == "" and brand["niche_match"] is False and brand["niche"] == ""
    jane = next(x for x in rows if x["handle"] == "janedoefit")
    assert jane["niche_match"] is True and jane["niche"] == "fitness coaches"
    kept, notes = LS.qualify([dict(x) for x in rows], icp, 10)
    assert [x["handle"] for x in kept] == ["janedoefit"] and any("didn't clearly match" in n for n in notes)


def test_without_a_revenue_ask_no_revenue_line_and_no_offer_filter(ws):
    r = LS.find("find 10 fitness coaches on Instagram", user=ws["user"])
    assert sorted(x["handle"] for x in r["rows"]) == ["janedoefit", "mikelift"]
    assert "Revenue" not in r["message"]


# ---------------------------------------------------------------- openers
def test_openers_are_the_house_template_and_clean(ws):
    r = LS.find(ASK, user=ws["user"])
    assert len(r["openers"]) == 1
    q = db.q("SELECT body, meta FROM queue WHERE id=?", (r["openers"][0],), one=True)
    body = q["body"]
    assert not _bad(body), (_bad(body), body)
    # MASTER_f630 LB-12 (F-18): the house sentence is still one sentence; the spec adds the opt-out line after it
    head, _, tail = body.partition("\n\n")
    assert head.startswith("I help fitness coaches") and "Jane Doe" in head and head.count(".") == 1 and tail == LS.OPT_OUT, body
    assert json.loads(q["meta"])["prospect_facing"] is True


def test_member_text_keeps_the_members_own_figure_and_clean_strips_dangling_units():
    assert OL._clean("fitness coaches doing $20k/mo") == "fitness coaches"
    assert OL._clean("coaches making 20k a month") == "coaches"
    assert OL._clean("online coaches at £10k per month") == "online coaches"
    assert OL._clean("webinar funnels from £2,000") == "webinar funnels"
    assert "/mo" not in OL.member_voice(PROF)["who"]


def test_prospect_finder_opener_has_no_merge_field_question_or_niche_echo():
    r = {"platform": "instagram", "handle": "colbycarter", "name": "Colby Carter | Ecommerce Coach", "snippet": "Ecommerce coach.",
         "niche": "fitness coaches doing $20k/mo"}
    body = PF.draft_opener(r)
    assert not _bad(body), (_bad(body), body)
    assert "fitness" not in body and body.startswith("Let me help Colby Carter")
    body = PF.draft_opener(r, pitch="I help coaches get $50k months")
    assert not _bad(body), body


# ---------------------------------------------------------------- one path
def test_both_entry_points_give_the_same_rows(ws):
    from operator_ai import agent
    t1 = Turn(ASK)
    a = agent.t_find_leads(t1, "s1", {"query": ASK}, ws["user"])
    t2 = Turn(ASK)
    b = AW.t_prospect_find(t2, "s1", {}, ws["user"])
    rows_a = [(x["name"], x["url"], x.get("niche")) for x in t1.cards("leads")[0]["items"]]
    rows_b = [(x["name"], x["url"], x.get("niche")) for x in t2.cards("leads")[0]["items"]]
    assert rows_a == rows_b == [("Jane Doe | Online Fitness Coach", "https://www.instagram.com/janedoefit/", "fitness coaches")]
    assert b["final"] and b["tool"] == "prospect_find" and a["count"] == b["count"] == 1
    assert "Revenue can't be verified" in t2.text and "Nobody has been contacted" in t2.text
    assert "coaches in" not in t2.text and "[your name]" not in t2.text and "/mo;" not in t2.text.replace("$20k/mo;", "")
    # the chat intent is routed (agent_web.fast) and both tools share lead_search.find
    assert AW.fast(ASK, 1, ws["user"])[0]["calls"][0]["tool"] == "prospect_find"
