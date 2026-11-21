"""CLAUDE_MASTER_FINAL batch 3: B9 (member objection role-play page + member-safe practice routes) and B14 (accountability: check-in
numbers mapped correctly, AI reply through the coach route charged once, targets from the member's own profile, a missed week reads
'no record', owner-role members check in). No model is called: every AI step is faked."""
import uuid
import pytest
from operator_ai import tenancy, db, credits, usage, workers, member_journey as MJ

PW = "correct-horse-battery-1"


def _ws(tag):
    t = f"{tag}{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, f"B9 B14 Co {t} (TEST DELETE ME)", "client", owner_username=f"a.{t}@example.invalid", owner_password=PW)
    return t


@pytest.fixture
def ws(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    with db.use(db.DB): db.init()
    t = _ws("bb")
    with tenancy.use(t):
        db.init(); workers.init()
        credits.set_plan("growth"); credits._wallet()
        yield {"t": t, "a": {"username": f"a.{t}@example.invalid", "role": "owner", "display": "Sam"},
               "b": {"username": f"b.{t}@example.invalid", "role": "setter", "display": "Bo"}}


PROFILE = {"offer": "12-week strength coaching for busy dads", "avatar": "dads over 40", "price": "2000", "currency": "GBP",
           "objections": "My wife will say no\nI tried a gym before and quit", "goal_90d": "6 new clients", "capacity": 10}


# ============================================================================================================ B9
def test_member_opens_roleplay_with_own_offer_and_objections(ws):
    from operator_ai import member_practice as MP, auth, app as A
    a = ws["a"]
    workers.put_profile(a["username"], PROFILE, "test")
    r = MP.roleplay(u=a)
    texts = [o["text"] for o in r["objections"]]
    assert texts[:2] == ["My wife will say no", "I tried a gym before and quit"]
    assert r["objections"][0]["source"] == "your profile" and any(o["source"] == MP.COMMON_SOURCE for o in r["objections"])
    st = r["objections"][0]["start"]
    assert st.startswith("Role-play practice:") and "busy dads" in st and "£2000" in st and "My wife will say no" in st and "score me" in st
    assert r["price"] == "£2000" and not r["missing"]
    # every role reaches the member-safe practice routes; a member session may call them, never the owner's /api/beyond
    for role in auth.ROLES: assert auth.allowed({"role": role, "demo": 0}, "practice")
    for p in ("/api/practice/roleplay", "/api/practice/drills", "/api/practice/roast", "/api/practice/rehearsal", "/api/practice/openers", "/api/journey/reply"):
        assert A.client_path_ok(p), p
    assert not A.client_path_ok("/api/beyond/drills")
    paths = set()
    def walk(rs):   # include_router mounts nest
        for r_ in rs:
            if getattr(r_, "endpoint", None) is not None: paths.add(getattr(r_, "path", "")); continue
            for k in ("routes", "router", "original_router"):
                sub = getattr(r_, k, None)
                if sub is not None and sub is not r_: walk(sub if isinstance(sub, list) else getattr(sub, "routes", [])); break
    walk(A.app.routes)
    assert {"/api/practice/roleplay", "/api/journey/reply"} <= paths


def test_no_price_or_currency_is_never_assumed(ws):
    from operator_ai import member_practice as MP
    workers.put_profile(ws["a"]["username"], {"offer": "Bookkeeping for plumbers", "price": "900"}, "test")
    r = MP.roleplay(u=ws["a"])
    assert r["price"] == "900" and "£" not in r["objections"][0]["start"] and "avatar" in r["missing"]


def test_practice_is_per_member_and_per_tenant(ws):
    from operator_ai import member_practice as MP
    a, b = ws["a"], ws["b"]
    workers.put_profile(a["username"], PROFILE, "test")
    talk = " ".join(["By the end of this call you'll leave with a plan. This is for dads who want strength back."] * 8)
    MP.rehearsal({"transcript": talk, "title": "A's run"}, u=a)
    MP.roast({"text": "We help dads get strong. Book a call today and we will show you everything we do for our clients.", "title": "A page"}, u=a)
    db.x("INSERT INTO channel_messages(channel,direction,username,text,status,created) VALUES('email','out',?,?,'draft',0)", (a["username"], "I help dads over 40 get strong again."))
    rb = MP.rehearsal({"transcript": talk, "title": "B's run"}, u=b)
    assert [h["title"] for h in rb["history"]] == ["B's run"]                     # B never sees A's rehearsal (was: every run in the workspace)
    assert [h["title"] for h in MP.rehearsals(u=b)["history"]] == ["B's run"]
    assert MP.roast_docs(u=b)["history"] == [] and MP.openers(u=b)["openers"] == []
    assert len(MP.openers(u=a)["openers"]) == 1
    assert "My wife will say no" not in [o["text"] for o in MP.roleplay(u=b)["objections"]]   # B's role-play is B's profile, not A's
    t2 = _ws("bx")
    with tenancy.use(t2):
        db.init(); workers.init()
        other = {"username": f"a.{t2}@example.invalid", "role": "owner"}
        assert MP.roast_docs(u=other)["history"] == [] and MP.rehearsals(u=other)["history"] == []
        assert "My wife will say no" not in [o["text"] for o in MP.roleplay(u=other)["objections"]]
        assert MP.drills(u=other)["member"] == other["username"]


def test_member_practice_still_reads_no_owner_data():
    src = open("operator_ai/member_practice.py", encoding="utf-8").read().split('"""', 2)[2]
    assert "live_data" not in src and "live_ops" not in src and "/workspace" not in src and "opener_lab" not in src


def _thread(user, first):
    from operator_ai import agent, threads
    tid = agent.new_thread(user, test=True)
    threads.add_message(tid, "user", first)
    threads.add_message(tid, "assistant", "Honestly, my wife will say no.")
    return tid


def test_roleplay_thread_stays_in_role_through_the_chat_planner(ws):
    from operator_ai import agent, agent_roleplay as RP, member_practice as MP
    a = ws["a"]
    workers.put_profile(a["username"], PROFILE, "test")
    start = MP.roleplay(u=a)["objections"][0]["start"]
    p, how = agent.plan(start, None, a)
    assert how == "roleplay" and p["calls"][0]["tool"] == "roleplay" and "roleplay" in agent.TOOLS
    tid = _thread(a, start)
    p, how = agent.plan("I hear you. What would she need to see to feel good about it?", tid, a)
    assert how == "roleplay" and p["calls"][0]["score"] is False
    p, _ = agent.plan("score me", tid, a)
    assert p["calls"][0]["tool"] == "roleplay" and p["calls"][0]["score"] is True
    assert RP.fast("stop the role-play", tid, a) is None                           # leaving goes back to the normal routes
    plain = _thread(a, "How do I handle price objections?")
    assert RP.fast("What would she need to see?", plain, a) is None                 # an ordinary chat is never hijacked


class _Turn:
    def __init__(self, tid, text): self.tid, self.user_text, self.said, self.steps = tid, text, [], []
    def step(self, *a, **k): self.steps.append(k)
    def say(self, t, **k): self.said.append(t)
    def stream(self, system, user, fallback, max_tokens=500, post=None):
        self.prompt = (system, user)
        usage.record_llm({"total_tokens": 900})                                    # the real metering every model call goes through
        out = post("Look, guaranteed I'd make £10,000 a month? My wife will still say no.") if post else ""
        self.said.append(out); return out


def test_roleplay_turn_is_one_charge_in_the_chat_box_and_guarded(ws, monkeypatch):
    from operator_ai import agent_roleplay as RP, llm, member_practice as MP
    a = ws["a"]
    workers.put_profile(a["username"], PROFILE, "test")
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda *a_, **k: (_ for _ in ()).throw(AssertionError("no second model path")))
    tid = _thread(a, MP.roleplay(u=a)["objections"][0]["start"])
    from operator_ai import threads
    threads.add_message(tid, "user", "What would she need to see?"); threads.add_message(tid, "assistant", "")   # a real turn's shape
    n0 = len([r for r in credits.history(500) if float(r["amount"]) < 0])
    turn = _Turn(tid, "What would she need to see?")
    with usage.one_charge("AI chat", cap=usage.chat_cap()) as box:               # agent.run's own box for every chat turn
        out = RP.t_roleplay(turn, "s1", {"tool": "roleplay"}, a)
    rows = [r for r in credits.history(500) if float(r["amount"]) < 0]
    assert out["answered"] and len(rows) - n0 == 1 and box["credits"] > 0
    assert "busy dads" in turn.prompt[1] and "PROSPECT (you): Honestly, my wife will say no." in turn.prompt[1]
    assert "MEMBER (the salesperson): What would she need to see?" not in turn.prompt[1]   # the line being answered isn't repeated as history
    assert "£10,000" not in turn.said[-1]                                          # the output guard ran on the prospect's line


def test_roleplay_with_ai_off_says_so_and_charges_nothing(ws, monkeypatch):
    from operator_ai import agent_roleplay as RP, llm
    monkeypatch.setattr(llm, "available", lambda: False); monkeypatch.setattr(llm, "_proxied", lambda: False)
    turn = _Turn(None, "hello")
    n0 = len([r for r in credits.history(500) if float(r["amount"]) < 0])
    with usage.one_charge("AI chat"):
        out = RP.t_roleplay(turn, "s1", {}, ws["a"])
    assert out["ai"] is False and "switched on" in turn.said[0]
    assert len([r for r in credits.history(500) if float(r["amount"]) < 0]) == n0


# ============================================================================================================ B14
def test_calls_made_count_as_outreach_and_zero_week_is_flagged(ws):
    from operator_ai import app as A
    a = ws["a"]
    workers.put_profile(a["username"], PROFILE, "test")
    r = A.checkin({"outreach": "0", "calls_made": "20", "booked": "2", "shown": "1", "mood": "3"}, u=a)   # owner-role member checks in (P9 #10)
    assert r["ok"] and r["risk"]["risk"] is None and r["status"]["actual"]["outreach"] == 20 and r["status"]["actual"]["calls_made"] == 20
    s = A.acc_summary(a)
    assert s["actual"]["outreach"] == 20 and s["weeks"][0]["actual"]["calls_made"] == 20
    A.checkin({"outreach": "0", "calls_made": "0", "mood": "3"}, u=a)
    g = A.my_checkins(0, u=a)
    st = g["status"]
    assert st["level"] == "behind" and st["label"] != "On target this week"
    assert any("No outreach or calls" in f for f in st["flags"]) and any(f.startswith("Outreach: 0 of your") for f in st["flags"])
    assert g["risk"]["level"] == "none" and g["risk"]["risk"] is None          # never "0/100 On track, nothing flagged"


def test_chat_checkin_numbers_land_in_the_weekly_numbers(ws):
    a = ws["a"]["username"]
    MJ.checkin(a, {"outreach": "5", "conversations": "3", "mood": "4", "blockers": "time"})
    got = MJ.from_chat(a, "made 20 calls, 2 booked, 1 held")
    assert got["saved"] == {"booked": 2, "shown": 1, "calls_made": 20}
    row = MJ.history(a, 1)[0]
    assert (row["calls_made"], row["outreach"], row["conversations"], row["booked"], row["shown"], row["mood"], row["blockers"]) == (20, 5, 3, 2, 1, 4, "time")
    assert MJ.summary(a)["actual"]["outreach"] == 25
    assert MJ.from_chat(a, "had a good week, nothing to report") is None
    assert MJ.parse_report("20 calls booked and 15 DMs") == {"booked": 20, "outreach": 15}


def test_missed_week_reads_no_record(ws):
    a = ws["a"]["username"]
    workers.put_profile(a, PROFILE, "test")
    st = MJ.status(a)
    assert st["level"] == "no_record" and st["actual"] is None and "no record" in st["flags"][0]
    s = MJ.summary(a)
    assert s["actual"] == "no record" and all(w.get("record") == "no record" for w in s["weeks"])
    db.x("INSERT INTO member_checkins(username,week,outreach,calls_made,conversations,booked,shown,closed,mood,ts) VALUES(?,?,?,?,?,?,?,?,?,?)",
         (a, "2020-01-06", 9, 0, 0, 0, 0, 0, 3, 0))
    assert MJ.status(a)["level"] == "no_record" and "6 Jan" in MJ.status(a)["flags"][0]   # an old week never fills this one


def test_targets_come_from_the_members_own_profile(ws, monkeypatch):
    from operator_ai import live_ops
    a = ws["a"]["username"]
    monkeypatch.setattr(live_ops, "targets", lambda *a_, **k: (_ for _ in ()).throw(AssertionError("owner targets read")))
    workers.put_profile(a, PROFILE, "test")
    MJ.checkin(a, {"outreach": "1"})
    t1 = MJ.status(a)["targets"]
    workers.put_profile(a, {**PROFILE, "goal_90d": "30 new clients", "price": "300", "capacity": 40}, "test")
    t2 = MJ.status(a)["targets"]
    assert t1 and t2 and t1 != t2 and t2["outreach"] > t1["outreach"] and t2 == MJ.targets(a)["targets"]
    assert "skool" not in str(MJ.summary(a)).lower()
    workers.put_profile(a, {"goal_90d": "", "price": ""}, "test")
    st = MJ.status(a)
    assert st["level"] == "no_targets" and st["targets"] == {}


def test_ai_reply_goes_through_the_coach_route_and_is_charged_once(ws, monkeypatch):
    from operator_ai import app as A, member_accountability as MA
    from operator_ai.agents import coach
    from fastapi import HTTPException
    a = ws["a"]
    workers.put_profile(a["username"], PROFILE, "test")
    with pytest.raises(HTTPException) as e: MA.checkin_reply(u=a)
    assert e.value.status_code == 400                                              # nothing logged yet: no run, no charge
    MJ.checkin(a["username"], {"outreach": "0", "calls_made": "20", "booked": "2", "shown": "1", "blockers": "evenings are busy"})
    seen = {}
    def fake(q, *rest, **k):
        seen["q"] = q
        usage.record_llm({"total_tokens": 1200})
        return {"answer": "You made 20 calls. Guaranteed you'll hit £10,000 a month next week.", "_run_id": 4242}
    monkeypatch.setattr(coach, "_run_gated", fake)
    res = {}
    def launch(fn, *args, **kw): res["out"] = fn(*args, **kw); return 4242
    monkeypatch.setattr(A, "launch", launch)
    n0 = len([r for r in credits.history(500) if float(r["amount"]) < 0])
    r = MA.checkin_reply(u=a)
    debits = [x for x in credits.history(500) if float(x["amount"]) < 0]
    assert r["run_id"] == 4242 and len(debits) - n0 == 1 and "coach" in debits[0]["detail"].lower()   # fix-all P0-9: the plain "Coach answer"
    assert "20 calls made" in seen["q"] and "evenings are busy" in seen["q"] and "targets" in seen["q"] and "don't invent" in seen["q"]
    assert "£10,000" not in res["out"]["answer"]                                  # the coach's output guard ran on the reply
    assert res["out"].get("cost_credits", 0) >= 1


def test_checkin_roles():
    from operator_ai import auth
    assert "setter" not in auth.ACCESS["checkin"] and "owner" in auth.ACCESS["checkin"]
