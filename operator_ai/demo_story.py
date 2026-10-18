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
        mr = apply_money_rule()
        # Keep one genuinely held item for the walkthrough: the latest stored AI-written draft that the copy rules held for a
        # non-money reason (e.g. the word 'proven'). It is real agent output on fictional DEMO data, not a staged example.
        for it in db.q("SELECT id, meta FROM queue WHERE demo=1 AND agent='sales' AND kind='reply' AND status='archived_demo' ORDER BY id DESC"):
            g = json.loads(it["meta"] or "{}").get("guardrail") or {}
            if g.get("blocked") and all(f.get("group") != "money" for f in g.get("flags", [])):
                db.x("UPDATE queue SET status='blocked_guardrail' WHERE id=?", (it["id"],)); break
        out = {"leads_removed": n_old, "leads_now": db.q("SELECT COUNT(*) n FROM leads WHERE demo=1", one=True)["n"], "queue_archived": arch,
               "waiting_now": db.q("SELECT COUNT(*) n FROM queue WHERE status IN ('pending','blocked_guardrail')", one=True)["n"], "money_rule": mr}
        db.audit(by, "demo_reset_clean_story", "demo", json.dumps(out))
        return out


# ---- One-off/idempotent: bring stored DEMO sales drafts in line with the 18 Oct money rule ----
# Old drafts carried a per-lead '~$NNk a month' line 1 (or a '[TARGET: no figure ...]' placeholder). Saved runs are replayed on
# screen, so they are rewritten to what the agent produces today: qualified (hot/warm) -> the fixed range line, cold -> the no-$ line.
# The audit log is history and is left untouched.
import re as _re
_OLD_FIG = _re.compile(r"~\s?\$\d[\d,.]*\s?[kK]\s+a\s+month")

def _line1(inp, tier):
    a = (inp or {}).get("answers") or {}
    return sales.target_line(sales.target(a, tier or "hot"))

def _fix_msg(s, l1):
    if not isinstance(s, str): return s
    lines = s.split("\n")
    if lines and (lines[0].startswith(("Let me make", "Let me help", "[TARGET:")) or "$" in lines[0]): lines[0] = l1   # old line 1 forms, incl. '~$55k a month is sitting in ...'
    return _OLD_FIG.sub("$50k-$100k a month", "\n".join(lines))

def _walk(o, fn):
    if isinstance(o, dict): return {k: _walk(v, fn) for k, v in o.items()}
    if isinstance(o, list): return [_walk(v, fn) for v in o]
    return fn(o)

def apply_money_rule():
    from .guardrails import check_item, RANGE_TEXT
    runs = {r["id"]: r for r in db.q("SELECT id, input, output FROM runs WHERE agent='sales'")}
    n_runs = n_q = 0
    for rid, r in runs.items():
        try: inp, out = json.loads(r["input"] or "{}"), json.loads(r["output"] or "null")
        except Exception: continue
        if not isinstance(out, dict) or not (inp or {}).get("demo"): continue
        tier = (out.get("score") or {}).get("tier"); l1 = _line1(inp, tier)
        new = dict(out)
        d = dict(new.get("drafts") or {})
        if d:
            d["reply"] = _fix_msg(d.get("reply"), l1)
            d["followups"] = [_fix_msg(f, l1) for f in d.get("followups") or []]
            new["drafts"] = d
        if isinstance(new.get("target_internal"), dict) and "qualified" not in new["target_internal"]:   # pre-18-Oct runs only
            q = tier in ("hot", "warm")
            new["target_internal"] = {**new["target_internal"], "figure": RANGE_TEXT if q else None, "qualified": q,
                                      "internal_math": "Fixed house range (18 Oct rule; stored draft updated)." if q else "Not qualified (cold): no-figure line 1."}
        new = _walk(new, lambda s: _OLD_FIG.sub("$50k-$100k a month", s) if isinstance(s, str) else s)
        if new != out:
            db.x("UPDATE runs SET output=? WHERE id=?", (json.dumps(new), rid)); n_runs += 1
        runs[rid] = {"l1": l1}
    for it in db.q("SELECT id, run_id, kind, subject, body, meta, status FROM queue WHERE demo=1 AND agent='sales' AND (kind='reply' OR kind LIKE 'follow-up%')"):
        l1 = (runs.get(it["run_id"]) or {}).get("l1")
        if not l1: continue
        body = _fix_msg(it["body"], l1)
        if body == it["body"]: continue
        meta = json.loads(it["meta"] or "{}"); g = check_item(meta, it["subject"] or "", body); meta["guardrail"] = g
        st = it["status"]
        if st in ("pending", "blocked_guardrail"): st = "blocked_guardrail" if g["blocked"] else "pending"
        db.x("UPDATE queue SET body=?, meta=?, status=? WHERE id=?", (body, json.dumps(meta), st, it["id"])); n_q += 1
    return {"runs_updated": n_runs, "queue_updated": n_q}
