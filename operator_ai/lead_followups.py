"""'Follow up with my leads who haven't replied in N days' as a real scheduled job (agentic-v1, 1 Nov).
A daily schedule (kind 'lead_followups', stored with the member's other schedules) runs sweep(): every open lead in this workspace whose
last contact is N+ days old and that has no follow-up already waiting gets the next follow-up DRAFTED into the approval queue.
Nothing is sent: queue items are 'pending' until the owner approves them (db.enqueue runs the guardrail too)."""
import json, re, time
from . import db

LEADFU = re.compile(r"\bfollow[- ]?ups?\s+(?:up\s+)?(?:with\s+|on\s+)?(?:my\s+|the\s+|all\s+|any\s+)?(?:\w+\s+)?leads?\b[^.?!\n]{0,40}?\b(?:who|that|which)?\s*(?:haven'?t|have not|hasn'?t|didn'?t|did not|don'?t|aren'?t)\s+(?:replied|responded|answered|got back|come back)"
                    r"(?:[^.?!\n]{0,20}?\b(?:in|for|after|within)\s+(?P<n>\d{1,2}|one|two|three|four|five|seven|a)\s+(?P<u>days?|weeks?))?", re.I)
WORDS = {"one": 1, "a": 1, "two": 2, "three": 3, "four": 4, "five": 5, "seven": 7}
CLOSED = ("replied", "booked", "won", "lost", "closed", "unsubscribed", "do_not_contact", "member")

def days(text):
    m = LEADFU.search(text or "")
    if not m: return None
    if not m.group("n"): return 3
    n = int(m.group("n")) if m.group("n").isdigit() else WORDS[m.group("n").lower()]
    return max(1, min(60, n * (7 if m.group("u").lower().startswith("week") else 1)))

def parsed(text, base=None):
    n = days(text)
    if n is None: return None
    p = {"freq": "daily", "dow": 0, "dom": 1, "hour": 9, "minute": 0, **({k: base[k] for k in ("hour", "minute") if base and k in base} if base and base.get("freq") == "daily" else {}),
         "kind": "lead_followups", "days": n, "title": f"Lead follow-ups: no reply in {n} day{'s' if n != 1 else ''}",
         "prompt": f"Draft follow-ups for leads who haven't replied in {n} days (into the approval queue; nothing is sent)", "outside_asked": False}
    return p

def _meta_lead(m):
    try: return int(json.loads(m or "{}").get("lead_id") or 0)
    except Exception: return 0

def sweep(n_days=3, now=None):
    """Draft one follow-up per stale open lead. Returns {'checked', 'drafted', 'queue_ids', 'skipped'}."""
    from .agents import sales
    now = now or time.time(); cut = now - n_days * 86400
    if not db.q("SELECT name FROM sqlite_master WHERE name='leads'"): return {"checked": 0, "drafted": 0, "queue_ids": [], "skipped": {}}
    leads = db.q("SELECT * FROM leads WHERE COALESCE(status,'') NOT IN (%s)" % ",".join("?" * len(CLOSED)), CLOSED)
    qs = db.q("SELECT id, kind, status, created, meta FROM queue WHERE meta LIKE '%lead_id%'")
    by = {}
    for r in qs: by.setdefault(_meta_lead(r["meta"]), []).append(r)
    out, skipped = [], {"recent_contact": 0, "followup_waiting": 0, "no_contact_detail": 0}
    for l in leads:
        mine = by.get(l["id"], [])
        last = max([l["created"] or 0] + [r["created"] or 0 for r in mine if r["status"] in ("approved", "sent", "done")])
        if any(r["status"] in ("pending", "blocked_guardrail") and "follow" in (r["kind"] or "") and (r["created"] or 0) > cut for r in mine):
            skipped["followup_waiting"] += 1; continue
        if last > cut: skipped["recent_contact"] += 1; continue
        if not (l["email"] or l["name"]): skipped["no_contact_detail"] += 1; continue
        from .action_safety import never_contact as _nc
        if _nc(l["email"]): skipped["never_contact"] = skipped.get("never_contact", 0) + 1; continue   # agentichard H7
        a = json.loads(l["answers"] or "{}")
        k = sum(1 for r in mine if "follow" in (r["kind"] or "") and r["status"] in ("approved", "sent", "done"))
        try: fus = sales.followups(a, sales.target_line(sales.target(a, l["tier"] or "warm")))
        except Exception: fus = []
        body = (fus[k % len(fus)] if fus else f"Hi {(l['name'] or '').split(' ')[0] or 'there'}, just checking this landed. Worth a quick chat this week?")
        from .action_safety import once as _once   # agentichard: two overlapping sweeps (restart, 2 workers) draft one follow-up, not two
        if not _once(f"followup:{l['id']}:{n_days}:{int(now // 86400)}", "lead_followups"):
            skipped["followup_waiting"] += 1; continue
        qid = db.enqueue(None, "sales", f"follow-up (no reply {n_days}d)", "email", l["email"] or l["name"], "Following up", body,
                         {"lead_id": l["id"], "day": n_days, "scheduled": True, "prior_contact": "lead application"}, bool(l["demo"]))
        out.append(qid)
    db.audit("lead_followups", "sweep", f"days:{n_days}", f"checked={len(leads)} drafted={len(out)}")
    return {"checked": len(leads), "drafted": len(out), "queue_ids": out, "skipped": skipped}
