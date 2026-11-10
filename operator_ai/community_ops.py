"""Package 59: community / group support and moderation as a tenant/account/channel-bound CAPABILITY MANIFEST.

What the app can do: draft content (approval queue only, nothing posted), and post to one connected Telegram or Slack group through
areas/community_live.py, one owner approval card per post, once a probe shows the bot may post there. Everything else that touches a real group
(group creation, membership lists, moderation actions, removals, receipts) is a real-account action: it is listed here as UNVERIFIED and has no
path to run. This module itself sends nothing; propose_post and probe hand over to the executor hub.

Teaching (hq1iux85k9:242-289, 354-359): choose the platform from the client's EXISTING community and communication needs; write the
rules; a big broadcast list is run differently from a small interactive group; remove people who break written rules. It is not a
mandate to move everyone to WhatsApp. A signup community code in the app grants no authority over any WhatsApp/Skool group.
"""
import hashlib, json, re, time
from . import db, guardrails
from .runtime import scrub

CAPABILITIES = ("content_draft", "delivery", "group_creation", "announcement_permission", "membership_visibility",
                "moderation_report", "proposed_removal", "confirmed_receipt")
BUILT = {"content_draft": "built: drafts land in the approval queue; nothing is posted from here"}
APPROVAL = ["builder verification of the connector", "owner approval per action"]
DEMO = "[DEMO]"

UNSUPPORTED_PLATFORMS = {"whatsapp_groups": "no adapter: the WhatsApp Cloud API here sends to individual numbers, not groups", "skool": "no adapter: nothing here can post to or read a Skool community",
                         "facebook_groups": "no adapter", "discord": "use the Discord card (area community_discord): posts as the platform bot after approval", "circle": "no adapter", "mighty_networks": "no adapter"}

def _init():
    db.x("CREATE TABLE IF NOT EXISTS community_permissions(tenant TEXT, account TEXT, channel TEXT, actor TEXT, capability TEXT, granted INTEGER, by TEXT, at REAL, "
         "PRIMARY KEY(tenant, account, channel, actor, capability))")
    db.x("CREATE TABLE IF NOT EXISTS community_optouts(tenant TEXT, account TEXT, channel TEXT, member_ref TEXT, at REAL, by TEXT, PRIMARY KEY(tenant, account, channel, member_ref))")
    db.x("CREATE TABLE IF NOT EXISTS community_mod_jobs(id INTEGER PRIMARY KEY, key TEXT UNIQUE, tenant TEXT, account TEXT, channel TEXT, message_ref TEXT, author_ref TEXT, "
         "rule_id TEXT, status TEXT, preview TEXT, created REAL, updated REAL)")

def _bind(tenant, account, channel):
    """Fail closed: every group operation is bound to one tenant, one account and one channel."""
    t, a, c = (str(x or "").strip() for x in (tenant, account, channel))
    if not (t and a and c): raise PermissionError("tenant, account and channel are required")
    return t, a, c

# ---------------------------------------------------------------- manifest
def manifest(tenant, account, channel, verified=None, probe=None):
    """`probe` is a community_live probe result. It counts only for the group it read, and only when it showed the bot may post."""
    t, a, c = _bind(tenant, account, channel); verified = verified or {}
    posting = bool(probe and probe.get("can_post") and str(probe.get("account")) == a and str(probe.get("channel")) == c)
    caps = {}
    for k in CAPABILITIES:
        if k in BUILT: caps[k] = {"status": "built", "detail": BUILT[k], "executes": False, "verified_by": None}
        elif verified.get(k): caps[k] = {"status": "verified_by_builder", "detail": str(verified[k])[:200], "executes": False, "requires": APPROVAL}
        else: caps[k] = {"status": "unverified", "detail": "native connector capability not verified: no action is available from this app", "executes": False, "requires": APPROVAL}
    if posting:
        caps["delivery"] = {"status": "connected", "detail": f"the bot may post in this {probe.get('platform')} group (checked with the platform)", "executes": "owner approval card per post", "requires": ["announcement permission recorded", "owner approval per post"]}
    return {"tenant": t, "account": a, "channel": c, "capabilities": caps, "executes_anything": posting, "unsupported_platforms": dict(UNSUPPORTED_PLATFORMS),
            "note": "Signup community codes grant no group authority. Group creation, invites, posting, removals and settings changes are outgoing real-account actions."}

def code_grants_group_authority(code=None):
    return {"granted": False, "reason": "an app signup community code is an app access code; it is not membership or admin authority on WhatsApp, Skool or any group"}

# ---------------------------------------------------------------- platform choice (contextual, not a migration mandate)
def choose_platform(ctx):
    ctx = ctx or {}; ex = ctx.get("existing_community") or {}
    volume = int(ctx.get("expected_members") or 0); interactive = ctx.get("needs_interactive")
    reasons = []; out = {}
    if ex.get("platform") and int(ex.get("members") or 0) > 0:
        out["platform"] = str(ex["platform"]); out["mode"] = "existing community"
        reasons.append(f"the client already has {ex.get('members')} people in their {ex['platform']} community" + (" (paid)" if ex.get("paid") else "") + ": meet them there instead of moving them")
    elif volume >= 5000 or interactive is False:
        out["platform"] = ctx.get("broadcast_platform") or "broadcast list"; out["mode"] = "broadcast"
        reasons.append("thousands of members, or no need for back-and-forth: a one-way broadcast beats an open chat (the teaching separates 200-person groups from 5k-10k)")
    elif volume and volume <= 300:
        out["platform"] = ctx.get("chat_platform") or "small chat group"; out["mode"] = "interactive"
        reasons.append("a few hundred people can keep messages on; the owner can read and reply")
    else:
        out["platform"] = None; out["mode"] = "unknown"
        reasons.append("expected size and interaction need are not recorded: decide after you know them")
    out["reasons"] = reasons
    out["before_launch"] = ["write the group rules and post them first", "decide who moderates and how fast", "respect existing phone/privacy controls and separate channel consent"]
    out["not"] = ["a mandate to migrate everyone to WhatsApp", "importing members by phone number without permission", "assuming every member wants the upsell"]
    return out

# ---------------------------------------------------------------- content promises (reply-to-everyone, live events, new lessons)
PROMISES = [("reply_everyone", re.compile(r"\b(?:reply|respond|answer)\w*\s+(?:to\s+)?(?:every(?:one|body)?|each|all)\b", re.I), "owner_replies"),
            ("live_event", re.compile(r"\blive\b[^.!?\n]{0,40}\b(?:teardown|call|event|session|q&a|workshop|training)s?\b|\b(?:teardown|call|event|session|workshop|training)s?\b[^.!?\n]{0,20}\blive\b", re.I), "live_event"),
            ("new_lesson", re.compile(r"\bnew\s+(?:lesson|module|training|video)\b|\bnew in the classroom\b|\bjust\s+(?:dropped|uploaded|posted|added)\b", re.I), "new_lesson")]
def promise_check(text, confirmed=None):
    """Which promises the text makes and whether the owner confirmed the fact behind each (availability / artifact)."""
    confirmed = confirmed or {}; found = []
    for kind, rx, need in PROMISES:
        m = rx.search(text or "")
        if m: found.append({"kind": kind, "match": m.group(0), "confirmed": bool(confirmed.get(need)), "needs": need})
    return {"promises": found, "unconfirmed": [p["kind"] for p in found if not p["confirmed"]]}

# ---------------------------------------------------------------- permissions, opt-outs, authority
def set_permission(tenant, account, channel, actor, capability, granted, by="owner"):
    _init(); t, a, c = _bind(tenant, account, channel)
    if capability not in CAPABILITIES: raise ValueError("unknown capability")
    db.x("INSERT OR REPLACE INTO community_permissions(tenant,account,channel,actor,capability,granted,by,at) VALUES(?,?,?,?,?,?,?,?)",
         (t, a, c, str(actor), capability, int(bool(granted)), by, time.time()))
    db.audit(by, "community_permission_" + ("granted" if granted else "withdrawn"), f"{t}/{a}/{c}", f"{actor}:{capability}")
    return permission(t, a, c, actor, capability)
def withdraw_permission(tenant, account, channel, actor, capability, by="owner"): return set_permission(tenant, account, channel, actor, capability, False, by)
def permission(tenant, account, channel, actor, capability):
    """True / False / None (never recorded). A signup code is never a record here."""
    _init(); t, a, c = _bind(tenant, account, channel)
    r = db.q("SELECT granted FROM community_permissions WHERE tenant=? AND account=? AND channel=? AND actor=? AND capability=?", (t, a, c, str(actor), capability), one=True)
    return None if not r else bool(r["granted"])
def can(tenant, account, channel, actor, capability):
    return permission(tenant, account, channel, actor, capability) is True

def opt_out(tenant, account, channel, member_ref, by="owner"):
    _init(); t, a, c = _bind(tenant, account, channel)
    db.x("INSERT OR REPLACE INTO community_optouts(tenant,account,channel,member_ref,at,by) VALUES(?,?,?,?,?,?)", (t, a, c, str(member_ref), time.time(), by))
    db.audit(by, "community_opt_out", f"{t}/{a}/{c}", "1 member (ref not logged)")
    return {"opted_out": True, "honoured": "excluded from every proposed list; never a removal for punishment"}
def opted_out(tenant, account, channel, member_ref):
    _init(); t, a, c = _bind(tenant, account, channel)
    return bool(db.q("SELECT 1 FROM community_optouts WHERE tenant=? AND account=? AND channel=? AND member_ref=?", (t, a, c, str(member_ref)), one=True))
def recipients_filter(tenant, account, channel, refs):
    kept = [r for r in (refs or []) if not opted_out(tenant, account, channel, r)]
    return {"kept": kept, "suppressed": len(refs or []) - len(kept)}

# ---------------------------------------------------------------- drafts (queue only)
def draft_post(tenant, account, channel, text, kind="community post", by="owner", actor=None, confirmed=None, demo=False, queue=True):
    _init(); t, a, c = _bind(tenant, account, channel); actor = actor or by
    text = scrub((text or "").strip())
    if len(text) < 10: raise ValueError("Write the post (10+ characters)")
    if permission(t, a, c, actor, "announcement_permission") is False:
        return {"status": "blocked: announcement permission withdrawn", "queue_id": None, "execution": None}
    pr = promise_check(text, confirmed); g = guardrails.check(text)
    out = {"promise": pr, "guard": {"blocked": g["blocked"], "flags": [f["rule"] for f in g["flags"]]}, "execution": None, "demo": bool(demo)}
    if pr["unconfirmed"]:
        return {**out, "status": "needs_confirmation: " + ", ".join(pr["unconfirmed"]) + " (confirm the owner's availability or the artifact first)", "queue_id": None}
    if g["blocked"]: return {**out, "status": "blocked_guardrail", "queue_id": None}
    if demo: text = f"{DEMO} {text}"
    qid = None
    if queue:
        qid = db.enqueue(None, "community_ops", f"{kind} (you post it)", "draft (not posted)", f"{c} @ {a}", f"{DEMO + ' ' if demo else ''}[DRAFT] {kind} for {c}", text,
                         {"prospect_facing": False, "post_yourself": True, "community": True, "tenant": t, "account": a, "channel": c, "demo": bool(demo)}, bool(demo))
        db.audit(by, "community_post_drafted", f"queue:{qid}", f"{t}/{a}/{c}")
    return {**out, "status": "queued (not posted)" if queue else "draft", "queue_id": qid, "text": text}

# ---------------------------------------------------------------- live posting (through the executor hub; one card per post)
def probe(tenant, account, channel, user):
    """What the bot may do in this group, read from the platform. It runs straight away because it only reads."""
    from . import exec_hub as hub
    t, a, c = _bind(tenant, account, channel); hub.load_areas()
    return hub.propose("community_live", "probe", {"tenant": t, "account": a, "channel": c}, user)

def propose_post(tenant, account, channel, text, user, actor=None, confirmed=None, platform=None):
    """Puts one post on the owner's approval card. Nothing is sent here. Unlike a draft, a live post needs the permission positively on record."""
    from . import exec_hub as hub
    _init(); t, a, c = _bind(tenant, account, channel); actor = actor or (user or {}).get("username") or "owner"
    text = scrub((text or "").strip())
    if len(text) < 10: raise ValueError("Write the post (10+ characters)")
    pr = promise_check(text, confirmed); g = guardrails.check(text)
    out = {"promise": pr, "guard": {"blocked": g["blocked"], "flags": [f["rule"] for f in g["flags"]]}, "action": None}
    if not can(t, a, c, actor, "announcement_permission"): return {**out, "status": "blocked: no announcement permission on record for this group"}
    if pr["unconfirmed"]: return {**out, "status": "needs_confirmation: " + ", ".join(pr["unconfirmed"]) + " (confirm the owner's availability or the artifact first)"}
    if g["blocked"]: return {**out, "status": "blocked_guardrail"}
    hub.load_areas()
    payload = {"tenant": t, "account": a, "channel": c, "text": text, "actor": actor, "confirmed": confirmed or {}, **({"platform": platform} if platform else {})}
    act = hub.propose("community_live", "post", payload, user)
    return {**out, "action": act, "status": act["status"]}

# ---------------------------------------------------------------- moderation (preview only; deduped; reversible first)
NOT_VIOLATIONS = ("complaint", "opt_out", "opted out", "left", "asked to leave", "disagreement", "criticism")
REMEDIES = [("warn", True), ("delete_message", True), ("mute_temporary", True), ("remove", False)]
def _key(*parts): return hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:24]

def moderation_preview(tenant, account, channel, report, rules, by="owner"):
    """report: {message_ref, author_ref, text, reason, rule_id?}; rules: the group's WRITTEN rules [{id, text}].
    A violation needs a written rule AND quoted evidence. Complaints and opt-outs are never violations. Nothing executes."""
    _init(); t, a, c = _bind(tenant, account, channel); report = report or {}; rules = {str(r["id"]): str(r.get("text") or "") for r in (rules or []) if r.get("id")}
    msg, author = str(report.get("message_ref") or ""), str(report.get("author_ref") or "")
    if not msg: raise ValueError("message_ref is required")
    reason = str(report.get("reason") or "").strip().lower(); text = scrub(str(report.get("text") or ""))
    rule_id = str(report.get("rule_id") or "") or None
    key = _key(t, a, c, msg, rule_id or reason)
    prev = db.q("SELECT * FROM community_mod_jobs WHERE key=?", (key,), one=True)
    if prev: return {**json.loads(prev["preview"]), "job_id": prev["id"], "status": prev["status"], "duplicate": True}
    if any(k in reason for k in NOT_VIOLATIONS):
        kind = "opt_out" if ("opt" in reason or "left" in reason or "leave" in reason) else "complaint"
        preview = {"violation": None, "evidence": {"quote": text[:200], "message_ref": msg}, "reason": reason,
                   "remediation": ({"action": "honour_opt_out", "reversible": True, "detail": "take them off the list because they asked; not a removal for punishment"} if kind == "opt_out"
                                   else {"action": "respond_and_log", "reversible": True, "detail": "a complaint is feedback, not a violation; no removal"}),
                   "proposed_removal": False, "executes": False, "requires": APPROVAL}
    elif not rule_id or rule_id not in rules:
        preview = {"violation": None, "evidence": {"quote": text[:200], "message_ref": msg}, "reason": reason or "(none given)",
                   "remediation": None, "proposed_removal": False, "executes": False, "requires": APPROVAL,
                   "note": "no written rule matched: a keyword or a report alone is not a policy; add the rule to the group's written rules first"}
    elif not text.strip():
        preview = {"violation": None, "evidence": None, "reason": reason, "remediation": None, "proposed_removal": False, "executes": False, "requires": APPROVAL,
                   "note": "no evidence quoted: the moderator needs the exact message before any action"}
    else:
        prior = db.q("SELECT COUNT(*) n FROM community_mod_jobs WHERE tenant=? AND account=? AND channel=? AND author_ref=? AND status IN ('proposed','confirmed') AND rule_id IS NOT NULL",
                     (t, a, c, author), one=True)["n"] if author else 0
        remedies = [{"action": k, "reversible": rev} for k, rev in REMEDIES if rev or prior >= 2]
        preview = {"violation": {"rule_id": rule_id, "rule": rules[rule_id], "reason": reason or "reported against this rule"},
                   "evidence": {"quote": text[:200], "message_ref": msg, "author_ref": author or None, "prior_violations": prior},
                   "reason": reason, "remediation": remedies[0], "options": remedies, "proposed_removal": prior >= 2,
                   "executes": False, "requires": APPROVAL,
                   "note": "reversible remediation first; removal is proposed only after repeated written-rule violations and still needs Builder + owner approval"}
    jid = db.x("INSERT INTO community_mod_jobs(key,tenant,account,channel,message_ref,author_ref,rule_id,status,preview,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
               (key, t, a, c, msg, author or None, rule_id if preview.get("violation") else None, "proposed", json.dumps(preview), time.time(), time.time()))
    db.audit(by, "moderation_previewed", f"job:{jid}", f"{t}/{a}/{c}")
    return {**preview, "job_id": jid, "status": "proposed", "duplicate": False}

def cancel_job(job_id, tenant, by="owner"):
    _init(); r = db.q("SELECT * FROM community_mod_jobs WHERE id=?", (int(job_id),), one=True)
    if not r or r["tenant"] != str(tenant): raise PermissionError("no such job")
    if r["status"] in ("cancelled", "confirmed"): return {"job_id": r["id"], "status": r["status"], "changed": False}
    db.x("UPDATE community_mod_jobs SET status='cancelled', updated=? WHERE id=?", (time.time(), r["id"]))
    db.audit(by, "moderation_cancelled", f"job:{r['id']}"); return {"job_id": r["id"], "status": "cancelled", "changed": True}

def record_receipt(job_id, tenant, receipt, verified=False, by="owner"):
    """A 'confirmed receipt' is a native connector's read-back of an action the Builder verified and the owner approved. Never inferred."""
    if not verified: raise PermissionError("receipt refused: the native connector capability is not verified by the Builder")
    _init(); r = db.q("SELECT * FROM community_mod_jobs WHERE id=?", (int(job_id),), one=True)
    if not r or r["tenant"] != str(tenant): raise PermissionError("no such job")
    if r["status"] == "cancelled": raise ValueError("job was cancelled")
    p = json.loads(r["preview"]); p["receipt"] = str(receipt)[:300]
    db.x("UPDATE community_mod_jobs SET status='confirmed', preview=?, updated=? WHERE id=?", (json.dumps(p), time.time(), r["id"]))
    return {"job_id": r["id"], "status": "confirmed"}

def membership_view(tenant, account, channel, requester_tenant, requester_role, verified_snapshot=None):
    t, a, c = _bind(tenant, account, channel)
    if str(requester_tenant) != t: raise PermissionError("cross-tenant membership query refused")
    if requester_role not in ("owner", "moderator"): raise PermissionError("membership is visible to the owner or a moderator only")
    if verified_snapshot is None:
        return {"members": None, "count": None, "status": "unverified", "note": "no native membership read-back: nothing is inferred or invented"}
    return {"members": None, "count": int(verified_snapshot.get("count") or 0), "status": "verified_by_builder", "note": "counts only; member identities stay in the native platform"}
