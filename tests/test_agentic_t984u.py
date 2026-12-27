"""t984u agentic audit (live 7515175e): sourced web research keeps its figures, ad headlines clip at a word, setup grammar, setter answer."""
from operator_ai import ad_strategies as AS, setter_answer as SA, output_guard as og, story_guard as sg

RES = ("### 1. Gym Profits Co\n- Pricing: from £500/month.[1]\n- **Results**: clients report going from £7.5k to £15k a month.[1]\n"
       "- **@coachacct** scales owners to $10K–$30K months.[2]\n")
PROF = {"offer": "12 week coaching programme", "price": 3000, "avatar": "gym owners"}


def test_unsourced_figures_still_dropped_without_source():
    t, _, _ = og.guard(RES, PROF, "research competitors")
    assert "£500" not in t   # the claim check itself is unchanged


def test_sourced_research_keeps_figures():
    tok = sg.MEMBER_TEXT.set(RES)
    try: t, _, _ = og.guard(RES, PROF)
    finally: sg.MEMBER_TEXT.reset(tok)
    assert "£500/month" in t and "£15k" in t and "$10K–$30K" in t and "Gym Profits Co" in t


def test_say_sourced_sets_and_resets_member_text():
    from operator_ai import agent_web
    seen = []
    class T:
        def say(self, text): seen.append((text, sg.MEMBER_TEXT.get())); return text
    before = sg.MEMBER_TEXT.get()
    agent_web.say_sourced(T(), "hello £500", "src £500")
    assert "src £500" in seen[0][1] and sg.MEMBER_TEXT.get() == before


def test_headline_clips_at_word():
    h = AS.clip_words("Gym owners: still stuck at the same revenue month after month?")
    assert len(h) <= 40 and not h.endswith("reve") and h.split()[-1].lower() not in ("the", "at", "same")
    assert AS.clip_words("Short one") == "Short one"
    assert AS.clip_words("Book your free strategy call with our team today") == "Book your free strategy call"


def test_launch_spec_headline_word_clipped():
    from operator_ai import meta_ads
    import inspect
    assert "AS.clip_words(c.get(\"headline\") or biz)" in inspect.getsource(meta_ads)


def test_setup_needed_reads_right():
    from operator_ai import exec_hub
    area = next(k for k, a in exec_hub.AREAS.items() if a.get("conn") == "google_calendar")
    m = str(exec_hub.SetupNeeded(area))
    assert "needs the Google account that owns" in m or "signed in but not finished" in m


def test_setter_answer():
    assert SA.reply("Turn on the appointment setter so it replies to my new leads and books them onto calls.")
    assert SA.reply("can you reply to my new leads and book them in automatically?")
    for t in ("write an appointment setter script", "I want to hire an appointment setter", "what does a setter do", "how do I set up a setter team"):
        assert SA.reply(t) is None, t
    a = SA.ANSWER
    assert all(x in a for x in ("Autopilot", "Take over", "recorded consent", "Approvals", "Nothing was sent"))


def test_webapp_named_fields():
    from operator_ai import webapp_spec as S
    d = S.draft_from_text("Build me a web app with a database to track my gym leads: name, email, status, next follow-up date.")
    e = d["entities"]; assert len(e) == 1 and e[0]["name"] == "lead"
    f = {x["name"]: x["type"] for x in e[0]["fields"]}
    assert f == {"full_name": "text", "email": "email", "status": "choice", "next_follow_up_date": "date"}
    d = S.draft_from_text("make an app to track workouts with fields: exercise, sets, reps, date")
    assert d["entities"][0]["name"] == "workout" and [x["name"] for x in d["entities"][0]["fields"]] == ["exercise", "sets", "reps", "date"]
    d = S.draft_from_text("an app to track clients, bookings and invoices")   # unchanged: no field list -> the hints
    assert [x["name"] for x in d["entities"]] == ["client", "booking", "invoice"]


def test_site_thread_id_from_go_ahead_card_is_int():
    from operator_ai import sites
    assert sites._tid_int({"thread_id": "926"})["thread_id"] == 926
    assert sites._tid_int({"thread_id": 926})["thread_id"] == 926
    assert sites._tid_int({"thread_id": None})["thread_id"] is None
    assert sites._tid_int({"thread_id": "abc"})["thread_id"] == "abc"


def test_bare_publish_it_is_not_ads_outside_an_ads_chat(monkeypatch):
    from operator_ai import agent_meta
    monkeypatch.setattr(agent_meta, "_ads_thread", lambda tid: False)
    assert agent_meta.fast("publish it", 1, {"role": "owner", "username": "o"}) is None
    monkeypatch.setattr(agent_meta, "_ads_thread", lambda tid: True)
    r = agent_meta.fast("publish it", 1, {"role": "owner", "username": "o"})
    assert r and r[0]["calls"][0]["tool"] == "meta_launch"
    assert agent_meta.fast("launch my meta ads", 1, {"role": "owner", "username": "o"})[0]["calls"][0]["tool"] in ("meta_launch", "meta_make_run")


class _T:
    def __init__(self): self.said, self.events, self.deliverables = [], [], []
    def emit(self, e): self.events.append(e)
    def step(self, *a, **k): pass
    def say(self, t): self.said.append(t)


def test_chat_undo_nothing_changed(monkeypatch):
    from operator_ai import agent, sites, thread_followups
    monkeypatch.setattr(agent, "_latest_deliverable", lambda tid: None)
    monkeypatch.setattr(sites, "mine", lambda u: [])
    monkeypatch.setattr(thread_followups, "last_artefact", lambda tid, kinds=None: None)
    t = _T()
    assert agent.chat_undo(t, 5, {"username": "m"}, "undo that") is True
    assert "nothing to undo" in t.said[0] and "all undone" not in t.said[0].lower()
    assert agent.NOTHING_MADE.search(t.said[0])   # free
    assert agent.chat_undo(_T(), 5, {"username": "m"}, "make it shorter") is False


def test_chat_undo_restores_this_chats_page(monkeypatch):
    from operator_ai import agent, sites
    m = {"slug": "abc", "thread_id": 5, "username": "m", "versions": [{"at": 10.0, "copy": {}}]}
    monkeypatch.setattr(agent, "_latest_deliverable", lambda tid: None)
    monkeypatch.setattr(sites, "mine", lambda u: [{"slug": "abc"}])
    monkeypatch.setattr(sites, "_meta", lambda slug: m)
    got = {}
    monkeypatch.setattr(sites, "restore", lambda slug, u, i: got.update(slug=slug, i=i) or {"title": "My page", "slug": slug})
    t = _T()
    assert agent.chat_undo(t, 5, {"username": "m"}, "undo that") is True
    assert got == {"slug": "abc", "i": 0} and "back to the version before" in t.said[0]


def test_goal_run_icp_uses_profile_avatar():
    from operator_ai import goals
    assert goals._icp_from("research my market and report back", {"avatar": "gym owners"})["who"] == "gym owners"


def test_latest_in_a_funnel_chat_never_falls_back_to_another_page(monkeypatch):
    from operator_ai import sites
    rows = [{"slug": "vf1", "kind": "vslf", "title": "VSL funnel"}, {"slug": "ch1", "kind": "vsl", "title": "5-Day Challenge"}]
    metas = {"vf1": {"thread_id": 926, "username": "u"}, "ch1": {"thread_id": 900, "username": "u"}}
    monkeypatch.setattr(sites, "mine", lambda user: rows)
    monkeypatch.setattr(sites, "_meta", lambda slug: metas[slug])
    assert sites.latest({"username": "u"}, 926) is None
    assert sites.own_funnel_in_thread({"username": "u"}, 926)["slug"] == "vf1"
    assert sites.latest({"username": "u"}, 5)["slug"] == "ch1"


def test_publish_it_does_not_approve_the_funnel_when_another_card_is_open(monkeypatch):
    import json
    from operator_ai import vslfunnel
    card = json.dumps({"events": [{"t": "card", "kind": "ex_action", "action": {"status": "awaiting", "payload": {"slug": "ch1"}}}]})
    monkeypatch.setattr(vslfunnel.db, "q", lambda *a, **k: [{"text": "", "meta": "{}"}, {"text": "Publish '5-Day Challenge'", "meta": card}])
    assert vslfunnel._other_card_open(926, "vf1") is True
    assert vslfunnel._other_card_open(926, "ch1") is False
    monkeypatch.setattr(vslfunnel.db, "q", lambda *a, **k: [{"text": "Your funnel is built", "meta": "{}"}])
    assert vslfunnel._other_card_open(926, "vf1") is False


def test_sourced_reply_keeps_currency_and_figures_through_finish(monkeypatch):
    from operator_ai import agent, member_context as mc
    T = "- Mastermind: **£49/month**.\n- Higher tiers for £10k+ and £30k+ earners.\n- They set a daily ad budget of £20."
    relabelled = mc.ad_budget_currency(T, "USD")
    assert "ad budget of $20" in relabelled and "£49/month" in relabelled   # the relabel this skips: ad budgets only, never a price (v5 P1-2)
    monkeypatch.setattr(mc, "account_currency", lambda *a, **k: "USD")
    monkeypatch.setattr(mc, "ad_account_currency", lambda *a, **k: "USD")
    monkeypatch.setattr(agent.Turn, "persist", lambda self, *a, **k: None, raising=False)
    out = {}
    for src in (None, T):
        t = agent.Turn(None, None, {"username": "nobody@example.com", "role": "mbang"}); t.user_text = "research competitors"; t.text = T
        if src: t._sourced_text = src
        try: agent.Turn.finish(t)
        except Exception: pass
        out[bool(src)] = t.text
    assert "ad budget of $20" in out[False]   # proves finish ran its relabel on an unsourced reply
    assert "ad budget of £20" in out[True]    # a sourced reply is left as written
    for v in out.values(): assert "£49/month" in v and "£10k+" in v and "£30k+" in v and "$49" not in v   # prices and income keep their symbol either way


def test_review_reads_the_members_own_hosted_page_only(monkeypatch):
    from operator_ai import review_input as ri, sites, oauth_connect, browser_service as BS
    monkeypatch.setattr(oauth_connect, "public_base", lambda r=None: "https://mbangai.com")
    monkeypatch.setattr(sites, "mine", lambda u: [{"slug": "d44cfdd05388"}])
    seen = {}
    def _get(url, check_robots=True, **k): seen["robots"] = check_robots; return {"text": "<p>x</p>", "final_url": url}
    monkeypatch.setattr(BS, "_get", _get)
    monkeypatch.setattr(BS, "parse_html", lambda h, u: ("Gym", "We help gym owners get twenty more members in twelve weeks without expensive ads or broken promises today", {}, []))
    g = ri.own_hosted("https://mbangai.com/s/d44cfdd05388/watch", {"username": "u"})
    assert g and g["words"] >= ri.MIN_WORDS and seen["robots"] is False
    assert ri.own_hosted("https://mbangai.com/s/someoneelse1/watch", {"username": "u"}) is None   # not theirs: normal rules
    assert ri.own_hosted("https://evil.example/s/d44cfdd05388/watch", {"username": "u"}) is None
