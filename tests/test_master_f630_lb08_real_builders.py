"""CLAUDE_MASTER_COMPLETE_f630ce8f LB-08 (N12) / AUTOPILOT_TRAINING AP-01 + AP-06: a brain `draft` decision builds the REAL artefact with the
domain's own builder (no AI), starting from the best memory item, and queues exactly one approval card whose text matches what approving
does (NEW-02). Ads -> the ad-pack builder (deliverable kind "ad_pack", skill "ads"). The other domains are xfail(strict) until their
builders are wired, so the gap stays visible."""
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


@pytest.mark.xfail(strict=True, reason="LB-08: show-up reminders, openers, posts, titles and page versions still save the generic brief, not the real builder's artefact")
def test_every_other_domain_draft_uses_its_real_builder(ws):
    j = {"member": ws, "domain": "funnel", "id": 990801}
    did, _q = B._make_draft(j, "page:Page two", {"kind": "page"}, "I'm drafting a new page version (judgement).")
    assert mbang.deliverable(did)["skill"] != "operator_draft"
