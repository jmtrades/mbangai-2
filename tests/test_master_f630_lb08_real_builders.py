"""CLAUDE_MASTER_COMPLETE_f630ce8f LB-08 (N12) / AUTOPILOT_TRAINING AP-01 + AP-06: a brain `draft` decision builds the REAL artefact with the
domain's own builder (no AI), starting from the best memory item, and queues exactly one approval card whose text matches what approving
does (NEW-02). Ads -> the ad-pack builder (deliverable kind "ad_pack", skill "ads"). All domains build reviewable drafts without external delivery."""
import json, uuid
import pytest
from operator_ai import tenancy, db, llm, workers, mbang
from operator_ai import operator_brain as B

PW = "correct-horse-battery-1"
PROF = {"business_name": "Dad Fit 12", "offer": "a 12-week strength coaching plan for busy dads", "avatar": "dads over 40 who work full time",
        "result": "get strong in 20 minutes, three times a week", "pain": "no time to train", "price": 450, "currency": "GBP",
        "niche": "fitness coaching", "mechanism": "three 20-minute home sessions a week with two dumbbells",
        "deliverables": "a weekly call, a simple training plan and a food guide"}
DAY = B.DAY
LOSER = {"kind": "sandbox", "currency": "USD", "variants": {
    "b": {"name": "Ad set Bravo", "budget": 60.0, "status": "ACTIVE", "days": [{"spend": 60, "impressions": 3000, "clicks": 30, "results": 0}] * 15}}}


@pytest.fixture
def ws(monkeypatch):
    monkeypatch.setattr(llm, "chat", lambda *a, **k: (_ for _ in ()).throw(llm.LLMError("model off in tests")))
    monkeypatch.setattr(llm, "available", lambda: False)
    with db.use(db.DB): db.init()
    t = f"lb08{uuid.uuid4().hex[:8]}"
    owner = f"owner.{t}@dadfit.invalid"
    tenancy.provision(t, f"LB08 {t} (TEST DELETE ME)", "client", owner_username=owner, owner_password=PW)
    with tenancy.use(t):
        db.init(); workers.init(); B.init()
        workers.put_profile(owner, PROF, "test")
        yield owner


def _draft_decisions(jid): return [d for d in B.decisions(jid) if d["action"] == "draft"]


def test_ads_draft_is_a_real_ad_pack_from_the_best_creative_with_one_card(ws):
    base = 1_800_900_000.0
    B._mem({"member": ws, "domain": "ads"}, "creative", "Ad set Alpha", "won", "cost per result", 20.0)
    mem = B.best_memory(ws, "ads", "creative")
    jid = B.start(ws, "ads", "Calls", goal={"target_cpr": 50}, caps={"daily_budget_cap": 100}, source=LOSER, now=base)
    for d in range(4): B.check(jid, base + d * DAY + 60)
    drafts = _draft_decisions(jid)
    assert drafts, [d["entry"] for d in B.decisions(jid)]
    d = drafts[0]; p = d["params"]
    dl = mbang.deliverable(p["deliverable_id"])
    meta = dl.get("meta") if isinstance(dl.get("meta"), dict) else json.loads(dl.get("meta") or "{}")
    assert dl["skill"] == "ads" and meta.get("kind") == "ad_pack", (dl["skill"], meta)        # the real builder's kind, not operator_draft
    assert p.get("builder") == "ad_pack" and p.get("memory_id") == mem["id"], p               # OB-8 / AP-06: built from the best memory item
    assert "Ad set Alpha" in dl["markdown"], dl["markdown"][:400]
    cards = db.q("SELECT * FROM queue WHERE json_extract(meta,'$.brain.job')=?", (jid,))
    assert len([c for c in cards if c["kind"] == "brain-draft"]) == 1, [dict(c) for c in cards]
    c = [c for c in cards if c["kind"] == "brain-draft"][0]
    assert c["subject"].startswith("Ad pack ready") and B.DRAFT_APPROVE_NOTE in c["body"], dict(c)


@pytest.mark.parametrize("domain,kind,builder,marker", [
    ("funnel", "page", "landing_page", "## Headline to test"),
    ("webinar", "title", "webinar_title", "## Webinar title"),
    ("funnel", "show-up reminders", "booking_reminders", "## 1 hour before"),
    ("outreach", "opener", "outreach_opener", "## Opening message"),
    ("outreach", "messages", "outreach_sequence", "## Day 14"),
    ("organic", "posts", "organic_posts", "## Post 3"),
])
def test_every_other_domain_draft_uses_its_real_builder(ws, domain, kind, builder, marker):
    j = {"member": ws, "domain": domain, "id": 990801}
    key = {"posts": "angle", "messages": "opener"}.get(kind, kind)
    B._mem(j, key, "Kitchen counter", "won", "views", 30)
    params = {"kind": kind}
    did, qid = B._make_draft(j, "page:Page two", params, "I'm drafting a new version.")
    doc = mbang.deliverable(did)
    assert doc["skill"] == params.get("builder") == builder, (doc["skill"], params)
    assert params["memory_id"] == B.best_memory(ws, domain, key)["id"]
    assert "Kitchen counter" in doc["markdown"] and marker in doc["markdown"]
    assert "dads" in doc["markdown"] and B.DRAFT_APPROVE_NOTE in doc["markdown"]
    cards = db.q("SELECT * FROM queue WHERE json_extract(meta,'$.brain.job')=?", (j["id"],))
    assert len(cards) == 1 and cards[0]["id"] == qid
    assert json.loads(cards[0]["meta"])["internal"]


def test_operator_draft_uses_saved_client_and_its_own_winning_version(ws):
    from operator_ai import client_memory as CM, member_context as MC
    client, _ = CM.add(ws, "Quiet Studio", research=False)
    for key, value in (("audience", "book designers"), ("offer", "cover illustration"),
                       ("result", "create a jacket"), ("mechanism", "a pencil study")):
        CM.set_field(ws, client["id"], key, value)
    with MC.for_saved_client(ws, client["id"]):
        job = B.job(B.start(ws, "funnel", "Studio"))
    B._mem({"domain": "funnel", "member": ws}, "page", "Private winner", "won", "opt-ins", 90)
    B._mem(job, "page", "Jacket sketch", "won", "opt-ins", 10)
    did, _ = B._make_draft(job, "page:New cover", {"kind": "page"}, "Draft")
    doc = mbang.deliverable(did)
    assert doc["skill"] == "landing_page"
    assert "book designers" in doc["markdown"] and "Jacket sketch" in doc["markdown"]
    assert "dads" not in doc["markdown"] and "Private winner" not in doc["markdown"]
    assert MC.FOR_CLIENT.get() is None
