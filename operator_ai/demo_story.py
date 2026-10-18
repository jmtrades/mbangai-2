"""Owner-only 'Reset demo to clean story': puts the fictional DEMO workspace back to a believable cohort for a walkthrough.
Zero AI: runs inside llm.offline(), so drafts come from the rules/templates path. Non-destructive where it matters: old DEMO queue items
are archived (not deleted) and the audit log keeps the history. Only rows marked demo=1 are touched; students and check-ins are kept."""
import json, random, time
from . import db, llm, seed, pipeline
from .agents import sales

SOURCES = ["Website form", "Webinar", "IG DM", "YouTube", "Website form", "Webinar", "Referral"]
STORY_LEADS = 34   # plus the 3 hand-written seed leads: a believable month of inbound for one programme

def clean_story(by="owner"):
    with llm.offline():
        n_old = db.q("SELECT COUNT(*) n FROM leads WHERE demo=1", one=True)["n"]
        arch = db.q("SELECT COUNT(*) n FROM queue WHERE demo=1 AND status IN ('pending','blocked_guardrail')", one=True)["n"]
        db.x("UPDATE queue SET status='archived_demo' WHERE demo=1 AND status IN ('pending','blocked_guardrail')")
        db.x("UPDATE queue SET status='archived_demo' WHERE kind='ads-change' AND status IN ('pending','blocked_guardrail')")
        # keep a handful of the most recent non-sales drafts so each agent has something waiting (a believable inbox, not zero, not hundreds)
        for agent, kind, n in (("onboarding", "welcome", 1), ("accountability", "check-in nudge", 2), ("webinar_ops", "show up sequence", 1), ("fulfilment", "client report", 1)):
            db.x("UPDATE queue SET status='pending' WHERE id IN (SELECT id FROM queue WHERE demo=1 AND agent=? AND kind=? AND status='archived_demo' ORDER BY id DESC LIMIT ?)", (agent, kind, n))
        db.x("DELETE FROM leads WHERE demo=1")
        for name, email, src, msg, a in seed.LEADS:
            db.x("INSERT INTO leads(name,email,source,message,answers,status,created,demo) VALUES(?,?,?,?,?,'new',?,1)", (name, email, src, msg, json.dumps(a), time.time()))
        ids = pipeline.make_leads(STORY_LEADS, "story", seed=21)
        rnd = random.Random(21); now = time.time()
        users = {role: [u["username"] for u in db.q("SELECT username FROM users WHERE role=? ORDER BY id", (role,))] for role in ("closer", "setter")}
        for i, lid in enumerate(ids):
            L = db.q("SELECT * FROM leads WHERE id=?", (lid,), one=True); a = json.loads(L["answers"])
            created = now - rnd.uniform(0.2, 26) * 86400
            db.x("UPDATE leads SET source=?, message=?, email=?, created=? WHERE id=?",
                 (SOURCES[i % len(SOURCES)], "Applied via the form (DEMO)", f"lead{lid}.demo@example.invalid", created, lid))
            if i < 4: continue   # a few just arrived and are still unscored
            sc = sales.score_lead(a)
            role = "closer" if sc["tier"] == "hot" else "setter" if sc["tier"] == "warm" else None
            owner = (users.get(role) or [f"{role}-pool"])[lid % max(1, len(users.get(role) or [1]))] if role else "nurture-list"
            db.x("UPDATE leads SET score=?, tier=?, status=? WHERE id=?", (sc["score"], sc["tier"], f"routed:{owner}", lid))
        # A handful of fresh drafts waiting for approval, from the rules/templates path (no AI): one hot, one warm, one with no usable figure
        # (held by the copy rules because line 1 needs the owner).
        picks = []
        for tier in ("hot", "warm"):
            r = db.q("SELECT * FROM leads WHERE demo=1 AND tier=? ORDER BY score DESC LIMIT 1", (tier,), one=True)
            if r: picks.append(r)
        small = db.q("SELECT * FROM leads WHERE demo=1 AND email LIKE 'riley%' LIMIT 1", one=True)
        if small: picks.append(small)
        for L in picks:
            lead = {**L, "answers": json.loads(L["answers"])}
            sales.run(lead, burst={"use_ai": False})
        db.x("UPDATE leads SET created=? WHERE email LIKE 'riley%' OR email LIKE 'jordan%' OR email LIKE 'sam%'", (now - 3600,))
        from .adapters import ads as ads_mod
        a = ads_mod.get_adapter()
        if a.name == "mock":
            a.reset_practice()
            db.x("UPDATE actions SET status='superseded' WHERE system='ads' AND adapter='mock' AND status IN ('awaiting_approval','approved')")
            db.audit(by, "ads_practice_reset", a.account_id, "practice account restored (part of demo reset)")
        out = {"leads_removed": n_old, "leads_now": db.q("SELECT COUNT(*) n FROM leads WHERE demo=1", one=True)["n"], "queue_archived": arch,
               "waiting_now": db.q("SELECT COUNT(*) n FROM queue WHERE status IN ('pending','blocked_guardrail')", one=True)["n"]}
        db.audit(by, "demo_reset_clean_story", "demo", json.dumps(out))
        return out
