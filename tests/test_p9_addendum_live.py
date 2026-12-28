"""P9 addendum (live findings, 18 Nov): member L1-L4, L6, L8 and owner O1-O8.
Offline: OPERATOR_DISABLE_LLM=1 (conftest), so every builder path here is the built-in (no AI) one; that is exactly the path members
hit live when the AI allowance is used up."""
import json, re, time, uuid
from pathlib import Path
import pytest
from operator_ai import tenancy, db, workers, fallback, showwork

PW = "correct-horse-battery-1"
ROOT = Path(__file__).resolve().parent.parent
PROF = {"business_name": "Hablamos", "niche": "Spanish for expats", "offer": "1:1 conversational Spanish lessons", "avatar": "professionals moving to Spain",
        "result": "hold a real conversation in 90 days", "pain": "freezing up when someone replies; sounding rude; forgetting words", "price": 300}


def _ws(prefix="ad", name=None):
    with db.use(db.DB): db.init()
    t = f"{prefix}{uuid.uuid4().hex[:8]}"; email = f"{t}@example.invalid"
    tenancy.provision(t, name or f"Addendum Co {t} (TEST DELETE ME)", "client", owner_username=email, owner_password=PW)
    return t, email


@pytest.fixture
def member():
    t, email = _ws()
    with tenancy.use(t):
        db.init(); workers.init()
        yield {"username": email, "role": "owner", "display": "Sam", "tid": t}


# ------------------------------------------------------------------ L1 / L3: no bracketed placeholders for members
def test_fill_placeholders_uses_profile_then_plain_notes():
    t = "For [your client]: [pain 1], [pain 2]. Offer: [your offer]. [your story here: a real moment]. [Book](#/queue) [ ] [x] [S1] [E14] [2] [DEMO]"
    from operator_ai import claim_check as CC
    with CC.mode("build"):   # fix-all P0-2: in a build each gap is one slot on its own line, never inside a sentence
        out = fallback.fill_placeholders(t, PROF)
    assert "professionals moving to Spain" in out and "freezing up when someone replies" in out and "sounding rude" in out
    assert "1:1 conversational Spanish lessons" in out
    assert "nothing is invented" in out                      # story: a plain note, never an invented story
    for keep in ("[Book](#/queue)", "[ ]", "[x]", "[S1]", "[E14]", "[2]", "[DEMO]"): assert keep in out, keep
    assert not fallback.has_placeholder(out), out
    with CC.mode("build"):
        bare = fallback.fill_placeholders("Hi [first name], about [pain 3] and [your client]", {})
    assert "[" not in bare and "Add:" not in bare and "pain 3" in bare and "first name" not in bare
    assert all(l.startswith("_(add ") and l.endswith(")_") for l in bare.splitlines() if "_(add" in l), bare
    assert fallback.fill_placeholders("Hi [first name], about [pain 3] and [your client]", {}) == ""   # chat: the sentence is dropped


def test_showwork_fallback_is_filled_from_the_profile_not_brackets():
    w, ai = showwork.research("ads", "make me ads", "", PROF)
    assert ai is False
    blob = json.dumps(w)
    assert "[your client]" not in blob and "[pain 1]" not in blob and "[market]" not in blob
    assert w["client"].lower() == PROF["avatar"].lower() and w["pains"][0].lower().startswith("freezing up")
    w2, _ = showwork.research("ads", "make me ads", "", {})
    assert not fallback.has_placeholder(json.dumps(w2)) and "Business profile" in w2["client"]


def test_member_ads_builder_offline_has_no_placeholders_and_is_labelled(member):
    from operator_ai import mbang
    workers.put_profile(member["username"], PROF, "test")
    out = mbang.ask("Build me a Meta ad package for my offer", member, skills=["ads"], build_real=False)
    ids = [d["id"] for d in out["deliverables"]]
    assert ids and out["ai"] is False
    for i in ids:
        md = db.q("SELECT markdown FROM deliverables WHERE id=?", (i,), one=True)["markdown"]
        assert "[your client]" not in md and "[pain 1]" not in md and "[your story here" not in md, md[:800]
        assert not fallback.has_placeholder(md), [m.group(0) for m in fallback._PH.finditer(md)][:5]


def test_chat_lines_in_member_workspace_lose_brackets(member):
    from operator_ai import agent
    s = agent.safe("Open with [your story here: a real moment], then name [your client].")
    assert "[" not in s and "_(add" not in s and "Add:" not in s   # fix-all P0-2: chat drops the sentence that needed a fill-in


def test_persona_no_longer_asks_for_story_placeholder():
    src = (ROOT / "operator_ai" / "tools.py").read_text(encoding="utf-8")
    assert "a clearly marked [your story here] placeholder" not in src


def test_ui_says_built_in_version_not_template_fallback():
    for f in ("web/src/components/Customise.tsx", "web/src/components/askbar.tsx", "web/src/components/BuildPanel.tsx", "web/src/views/WebinarOps.tsx"):
        s = (ROOT / f).read_text(encoding="utf-8")
        assert "Template fallback" not in s and "Draft · no AI credits used" in s, f


# ------------------------------------------------------------------ L2: Get started > Your business updates the profile
def test_setup_business_save_updates_the_business_profile(member):
    from operator_ai import buyer
    workers.put_profile(member["username"], {"business_name": "Old Name Ltd", "offer": "old offer", "price": 100}, "test")
    st = buyer.setup_post({"step": "business", "data": {"name": "Hablamos", "offer": "1:1 Spanish lessons", "icp": "expats in Madrid",
                                                         "audience": "Instagram", "price": "£1,500 programme", "goal": "10 clients", "stage": "first"}}, u=member)
    d = workers.get_profile(member["username"])["data"]
    assert d["business_name"] == "Hablamos" and d["offer"] == "1:1 Spanish lessons" and d["avatar"] == "expats in Madrid"
    assert d["price"] == 1500 and d["currency"] == "GBP" and d["stage"] == "first" and d["goal_90d"] == "10 clients" and d["channels"] == "Instagram"
    assert st["business"]["name"] == "Hablamos" and st["business"]["price"] == "£1,500 programme" and st["business"]["stage"] == "first"
    # an edit on the Business profile screen shows up on Get started too (one source of truth)
    workers.put_profile(member["username"], {"business_name": "Hablamos Madrid"}, "test")
    assert buyer.setup_get(u=member)["business"]["name"] == "Hablamos Madrid"


def test_price_parts_never_guesses_currency():
    from operator_ai.buyer import _price_parts
    assert _price_parts("£1,500 programme") == (1500, "GBP") and _price_parts("1500") == (1500, None)
    assert _price_parts("2k USD") == (2000, "USD") and _price_parts("on application") == (None, None)


# ------------------------------------------------------------------ L4: draft outreach to one lead -> one draft in the queue
def test_outreach_target_parsing(member):
    from operator_ai import agent_lead as AL
    t = AL.outreach_target("Draft outreach to Priya Shah at priya@lead.invalid about her studio")
    assert t["name"] == "Priya Shah" and t["email"] == "priya@lead.invalid"
    assert AL.outreach_target("write a cold email for Northside Studio")["name"] == "Northside Studio"
    assert AL.outreach_target("draft outreach to my whole list") is None


class _Turn:
    def __init__(self, text): self.user_text = text; self.said = []; self.cards = []; self.steps = []
    def step(self, sid, **kw): self.steps.append(kw)
    def emit(self, ev): self.cards.append(ev)
    def say(self, text, **kw): self.said.append(text)


def test_outreach_to_lead_queues_one_member_draft(member):
    from operator_ai import agent_lead as AL
    workers.put_profile(member["username"], PROF, "test")
    before = db.q("SELECT COUNT(*) n FROM queue", one=True)["n"]
    tr = _Turn("Draft outreach to Priya Shah priya@lead.invalid")
    AL.t_outreach_to(tr, "s1", {}, member)
    rows = db.q("SELECT * FROM queue ORDER BY id DESC LIMIT 1")
    assert db.q("SELECT COUNT(*) n FROM queue", one=True)["n"] == before + 1
    r = rows[0]
    assert r["recipient"] == "priya@lead.invalid" and r["status"] in ("pending", "blocked_guardrail") and r["kind"] == "opener"
    assert "professionals moving to spain" in r["body"].lower() and "$" not in r["body"] and "[" not in r["body"]
    assert "Nothing is sent until you approve" in tr.said[-1]


def test_outreach_to_lead_without_offer_asks_instead_of_queueing(member):
    from operator_ai import agent_lead as AL
    before = db.q("SELECT COUNT(*) n FROM queue", one=True)["n"]
    tr = _Turn("Draft outreach to Priya Shah")
    AL.t_outreach_to(tr, "s1", {}, member)
    assert db.q("SELECT COUNT(*) n FROM queue", one=True)["n"] == before
    assert "?" in tr.said[-1]


# ------------------------------------------------------------------ L6: own call review is scored by rules, not labelled DEMO
def test_own_call_review_scored_without_ai_and_not_demo(member):
    from operator_ai import call_review as CR
    cid = CR.record_consent("Discovery call, Lee", [{"name": "Sam", "role": "rep", "consented": True, "method": "verbal_on_recording", "at": "2026-11-18T10:00"},
                                                     {"name": "Lee", "role": "prospect", "consented": True, "method": "verbal_on_recording", "at": "2026-11-18T10:00"}], member["username"], "")
    tr = "\n".join(["Rep: Thanks for jumping on. What made you book the call today?", "Prospect: I keep freezing up when people reply in Spanish.",
                    "Rep: How long has that been going on, and what have you tried?", "Prospect: About a year. Apps, mostly. They didn't stick.",
                    "Rep: What would change if you could hold a real conversation by spring?", "Prospect: I'd actually enjoy living here.",
                    "Rep: Here's how the lessons work: two 1:1 calls a week and a phrase bank built from your week.", "Prospect: What does it cost?",
                    "Rep: 300 a month. Does that fit what you had in mind?", "Prospect: I need to think about it."] * 3)
    r = CR.review(cid, "Sam", member["username"], transcript=tr, demo=False)
    assert r["demo"] is False and isinstance(r["overall"], (int, float)) and r["stages"]
    assert r["ai_slot"]["status"] == "inactive" and "needs AI budget" not in r["ai_slot"]["reason"] and "scored" in r["ai_slot"]["reason"]


# ------------------------------------------------------------------ L8: provider name
def test_kie_is_a_banned_member_name():
    from operator_ai.agents import coach
    assert coach._NO_NAMES.search("Images by kie.ai") and coach._NO_NAMES.search("via Kie")
    for f in ("web/src/views/Help.tsx", "web/src/lib/docs.ts", "web/src/lib/howto.ts"):
        assert not re.search(r"\bkie\b", (ROOT / f).read_text(encoding="utf-8"), re.I), f


# ------------------------------------------------------------------ O1 / O5: test workspaces never pollute the owner's numbers
def test_is_test_rules_and_owner_mark():
    t, _ = _ws(prefix="qa-")
    r, _ = _ws(prefix="rl", name="Addendum Real Co")
    assert tenancy.is_test(tenancy.get(t)) and not tenancy.is_test(tenancy.get(r))
    tenancy.set_test(r, True, by="test"); assert tenancy.is_test(tenancy.get(r))
    tenancy.set_test(t, False, by="test"); assert not tenancy.is_test(tenancy.get(t))
    tenancy.set_test(t, None, by="test"); assert tenancy.is_test(tenancy.get(t))
    assert not tenancy.is_test({"id": "qa-owner", "kind": "owner"})


def test_command_tiles_exclude_test_workspaces_and_own_queue_matches_queue_screen():
    from operator_ai import owner_command as OC
    t, _ = _ws(prefix="qa-")
    with tenancy.use(t):
        db.init()
        for i in range(3): db.enqueue(None, "outreach", "opener", "dm", f"p{i}@x.invalid", "s", "A plain draft.", demo=False)
    r, _ = _ws(prefix="rl", name="Addendum Real Co")
    with tenancy.use(r):
        db.init(); db.enqueue(None, "outreach", "opener", "dm", "real@x.invalid", "s", "A plain draft.", demo=False)
    s = OC.summarise(tenancy.get(t)); sr = OC.summarise(tenancy.get(r))
    assert s["test"] is True and s["approvals"]["queue_pending"] >= 3 and sr["test"] is False
    with OC._L: OC._CACHE.clear(); OC._CACHE[t] = s; OC._CACHE[r] = sr
    out = OC._build(time.time(), 0)
    assert out["approvals"]["queue_pending"] == 1 and out["totals"]["test_members"] == 1 and out["totals"]["real_members"] == 1
    with db.use(db.DB):
        db.init(); db.enqueue(None, "outreach", "opener", "dm", "own@x.invalid", "s", "Owner draft.", demo=False)
        oq = OC.own_queue()
        from operator_ai import app as A
        listed = [r for r in A.queue(status="pending", limit=300, offset=0, u={"role": "owner", "username": "o"})]
    assert oq["pending"] == len(listed) and oq["href"] == "#/queue"
    with OC._L: OC._CACHE.clear()


def test_support_skips_test_workspaces():
    from operator_ai import support
    t, _ = _ws(prefix="qa-")
    with tenancy.use(t):
        db.init(); db.audit("x", "guardrail_blocked", "queue:1", "flag")
    out = support.build(use_memo=False)
    assert not any(str(x.get("key", "")).startswith(t + ":") for x in out["items"])
    assert out["test_workspaces_excluded"] >= 1


# ------------------------------------------------------------------ O2: accountability "none" + evals sets in the image
def test_accountability_none_level_is_rendered():
    s = (ROOT / "web/src/components/liveops.tsx").read_text(encoding="utf-8")
    assert '"none"' in s and "LV[d.level] ?? LV.none" in s


def test_evals_sets_ship_in_the_image_and_missing_set_is_empty(monkeypatch, tmp_path):
    df = (ROOT / "deploy/Dockerfile").read_text(encoding="utf-8")
    assert "COPY tests/gold_questions.json tests/not_covered_questions.json tests/audit_tasks.json tests/" in df
    assert "tests" not in (ROOT / "deploy/Dockerfile.dockerignore").read_text(encoding="utf-8").split()
    from operator_ai import evaluation
    monkeypatch.setattr(evaluation, "T", tmp_path)
    assert evaluation.load_gold() == [] and evaluation.load_nc() == [] and evaluation.load_audits() == []


# ------------------------------------------------------------------ O3: backup, restore drill, store verify without a mirror
def test_upkeep_backup_drill_verify_schedule(monkeypatch, tmp_path):
    from operator_ai import upkeep, config
    monkeypatch.setattr(config, "BACKUP_DIR", tmp_path / "bk", raising=False)
    monkeypatch.setattr(config, "KNOWLEDGE_STORE", tmp_path / "no_ks", raising=False)   # B17: no store here, so no weekly store drill (tests/test_master_final_platform_b3.py covers it)
    calls = []
    def fake_run(args, timeout, env=None):
        calls.append(args[0] if args[0] != "-c" else "verify")
        if args[0] == "scripts/state_backup.py":
            (tmp_path / "bk").mkdir(exist_ok=True); p = tmp_path / "bk" / f"data_{len(calls)}.tgz"; p.write_bytes(b"x"); return True, str(p)
        if args[0] == "scripts/restore_drill.py": assert "--no-boot" in args; return True, "restore drill PASSED"
        return True, "ok"
    monkeypatch.setattr(upkeep, "_run", fake_run)
    st = upkeep._state_file()
    if st.exists(): st.unlink()
    r1 = upkeep.tick(); assert set(r1) == {"backup", "ks_verify"} and all(v["ok"] for v in r1.values())
    r2 = upkeep.tick(); assert set(r2) == {"drill"}          # archive now exists: the drill runs once, then weekly
    assert upkeep.tick() == {}
    for i in range(10): (tmp_path / "bk" / f"data_old{i}.tgz").write_bytes(b"x"); time.sleep(0.01)
    upkeep.prune(keep=7); assert len(upkeep.archives()) == 7


def test_store_verify_without_mirror_is_a_warning(monkeypatch, tmp_path):
    from operator_ai import knowledge_store as K
    src = (ROOT / "operator_ai/knowledge_store.py").read_text(encoding="utf-8")
    assert "no off-box mirror configured on this host" in src and 'if mirror_expected(): problems.append("no mirror HEAD.json")' in src
    monkeypatch.delenv("OPERATOR_KNOWLEDGE_MIRROR", raising=False)
    # the mirror path is pinned to a missing temp path: whether THIS machine has the dev-box default mirror must not decide the test
    monkeypatch.setattr(K, "MIRROR", tmp_path / "no-mirror-here")
    assert not K.MIRROR.exists() and K.mirror_expected() is False            # as on Render: a warning, not a problem
    (tmp_path / "no-mirror-here").mkdir()
    assert K.mirror_expected() is True                                       # the mirror path exists: a missing HEAD.json is a problem
    monkeypatch.setattr(K, "MIRROR", tmp_path / "still-missing"); monkeypatch.setenv("OPERATOR_KNOWLEDGE_MIRROR", str(tmp_path / "still-missing"))
    assert K.mirror_expected() is True                                       # a configured mirror that is absent is a problem too


def test_restore_drill_has_no_boot_mode():
    s = (ROOT / "scripts/restore_drill.py").read_text(encoding="utf-8")
    assert "--no-boot" in s and '"mode": "full" if boot else "archive"' in s


# ------------------------------------------------------------------ O4: budget says what it means and whose call it is
def test_budget_alert_explains_member_effect(monkeypatch):
    from operator_ai import metrics
    monkeypatch.setattr(metrics, "_budget", lambda: {"health": "ok", "used_usd": 4.15, "cap_usd": 4.65, "thresholds": {"50": True, "80": True, "100": False}})
    out = metrics.system({"queue_depth": 0, "job_workers": 1, "disk_free_mb": 99999, "mem_avail_mb": 99999})
    a = next(x for x in out["alerts"] if x["key"] == "ai_budget")
    assert a["level"] == "red" and "$4.15 of $4.65" in a["text"] and "built-in" in a["text"] and "your decision" in a["text"].lower()
    assert out["tiles"]["ai_budget"]["used_usd"] == 4.15


# ------------------------------------------------------------------ O6: owner knowledge screens unreachable for members
def test_member_cannot_reach_owner_kb_import(member):
    from operator_ai import auth, app as A
    assert "kb_import" in auth.TENANT_HIDE
    assert not any(p.startswith("/api/owner/kb-import") for p in A.CLIENT_ALLOW)


# ------------------------------------------------------------------ O7 / O8: empty state and simulator labels
def test_pipeline_empty_state_and_channels_simulator_label():
    oc = (ROOT / "web/src/views/OwnerCommand.tsx").read_text(encoding="utf-8")
    assert "No leads or members yet. This fills from your Leads and Pipeline screens" in oc
    # addendum c87a9f85 d3: the member page is now the real "Channels" (live replies to the member's own chat); the simulator label went with it
    app = (ROOT / "web/src/App.tsx").read_text(encoding="utf-8")
    assert 'label: "Channels"' in app and 'label: "Channels (simulator)"' not in app
    ow = (ROOT / "web/src/views/OwnerWorkspace.tsx").read_text(encoding="utf-8")
    assert 'action: "Connections", go: () => go("connections")' in ow
