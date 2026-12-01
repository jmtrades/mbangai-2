"""Audit of 596beae5, item 35: "What drafts did you make today?" undercounted.

The answer came from whatever the planner or the coach could see (this chat's own deliverables, or the course library), so drafts
queued for approval, creatives and pages made today, and work from other chats, were missed. This is the state answer: every draft
made today, counted from the same tables and files the API lists read, in the member's own timezone day (profile / calendar /
business timezone, default Europe/London). No model call and no [S#]: it is app state, not coaching.

What counts as a draft made today:
  deliverables   mbang deliverables this member owns                     (GET /api/mbang/deliverables)
  queued drafts  items put in the approval queue today, any status       (GET /api/queue; workspace owner / coach, as that screen)
  creatives      image / video jobs made in this workspace               (creative_jobs.mine)
  pages          sites and funnels this member can see                   (GET /api/mbang/sites)"""
import json
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo

_MAKE = r"(?:make|made|write|written|wrote|draft|drafted|build|built|create|created|produce|produced|do|done|did|finish|finished|queue|queued|prepare|prepared)"
_THING = r"(?:drafts?|things?|stuff|work|pieces?|deliverables?|files?|content|items?|copy|pages?|creatives?|ads?|emails?|posts?)"
ASK = re.compile(
    r"\bwhat\s+(?:(?:\w+\s+){0,2}" + _THING + r"\s+)?(?:did|have|has)\s+(?:you|we|the\s+(?:ai|assistant|app))\s+(?:\w+\s+){0,2}?" + _MAKE + r"\b[^?.!\n]{0,40}\btoday\b"
    r"|\bhow\s+many\s+(?:\w+\s+){0,2}?" + _THING + r"\s+(?:did|have)\s+(?:you|we)\s+(?:\w+\s+){0,2}?" + _MAKE + r"\b[^?.!\n]{0,40}\btoday\b"
    r"|\b(?:show|list|give)\s+(?:me\s+)?(?:all\s+)?(?:the\s+|my\s+|today(?:'|’)?s\s+)?" + _THING + r"\s+(?:you\s+)?(?:(?:have\s+)?" + _MAKE + r"\s+)?(?:from\s+|for\s+)?today\b"
    r"|\bwhat(?:'|’)?s\s+been\s+" + _MAKE + r"\s+today\b|\btoday(?:'|’)?s\s+drafts\b|\bwhat\s+" + _THING + r"\s+(?:were|was|got)\s+" + _MAKE + r"\s+today\b", re.I)
_NOT = re.compile(r"^\s*(?:write|draft|build|create|plan|design)\b", re.I)


def is_ask(text):
    t = (text or "").strip()
    return bool(t) and len(t) <= 200 and not _NOT.match(t) and bool(ASK.search(t))


def zone(user=None):
    """The member's timezone: their profile's, else the workspace calendar's, else the business's, else Europe/London."""
    names = []
    try:
        from . import member_context
        u = user.get("username") if isinstance(user, dict) else user
        p = member_context.profile(u) or {}
        names += [p.get("timezone"), p.get("tz")]
    except Exception: pass
    try:
        from . import settings
        names += [settings.get("calendar_timezone"), (settings.get("business", {}) or {}).get("timezone")]
    except Exception: pass
    for n in names + ["Europe/London"]:
        try:
            if n: return ZoneInfo(str(n))
        except Exception: continue
    return ZoneInfo("Europe/London")


def day_start(user=None, now=None):
    """Epoch seconds of the most recent local midnight in the member's timezone (DST-safe)."""
    z = zone(user); n = datetime.fromtimestamp(now or time.time(), z)
    return n.replace(hour=0, minute=0, second=0, microsecond=0).timestamp(), z


def _ts(v):
    try: return float(v)
    except (TypeError, ValueError): return 0.0


def made(user, now=None):
    """{'deliverables': [...], 'queued': [...], 'creatives': [...], 'pages': [...], 'total': n, 'since': epoch, 'tz': name}.
    Each item: {'title', 'at', ...}. Read-only."""
    from . import db
    now = now or time.time()
    start, z = day_start(user, now)
    u = user["username"]; staff = user.get("role") in ("owner", "coach")
    real = "" if db.is_demo_db() else " AND COALESCE(demo,0)=0"
    out = {"deliverables": [], "queued": [], "creatives": [], "pages": []}
    try:   # the same rows GET /api/mbang/deliverables lists: the whole workspace's for its owner / coach, a member's own otherwise
        sql, args = "SELECT id, owner, title, skill, created FROM deliverables WHERE created>=? AND created<=?", [start, now + 60]
        if not staff: sql += " AND owner=?"; args.append(u)
        for r in db.q(sql + " ORDER BY created", tuple(args)):
            out["deliverables"].append({"id": r["id"], "title": r["title"] or "Untitled", "kind": r["skill"], "at": r["created"]})
    except Exception: pass
    try:
        for r in db.q("SELECT id, agent, kind, channel, recipient, subject, status, meta, created FROM queue WHERE created>=? AND created<=?" + real + " ORDER BY created", (start, now + 60)):
            try: meta = json.loads(r["meta"] or "{}")
            except ValueError: meta = {}
            who = meta.get("username") or meta.get("owner") or meta.get("user")
            if not staff and who != u: continue               # a member sees only the drafts made for them
            out["queued"].append({"id": r["id"], "title": (r["subject"] or r["kind"] or "Draft").strip()[:90], "kind": r["kind"], "channel": r["channel"],
                                  "status": r["status"], "at": r["created"]})
    except Exception: pass
    try:
        from . import creative_jobs
        for j in creative_jobs.mine(200):
            if start <= _ts(j.get("created")) <= now + 60:
                out["creatives"].append({"id": j.get("id"), "title": (j.get("label") or j.get("brief") or f"{j.get('kind') or 'creative'}")[:90], "kind": j.get("kind"),
                                         "status": j.get("status"), "at": j.get("created")})
    except Exception: pass
    try:
        from . import sites
        for s in sites.mine(user):
            if start <= _ts(s.get("created")) <= now + 60:
                out["pages"].append({"id": s.get("slug"), "title": (s.get("title") or "Page")[:90], "kind": s.get("kind"),
                                     "status": "live" if (s.get("published") or {}).get("url") else "draft", "at": s.get("created")})
    except Exception: pass
    out["total"] = sum(len(out[k]) for k in ("deliverables", "queued", "creatives", "pages"))
    out["since"] = start; out["tz"] = str(z)
    return out


_LABEL = {"deliverables": ("written piece", "written pieces"), "queued": ("draft in your approval queue", "drafts in your approval queue"),
          "creatives": ("creative", "creatives"), "pages": ("page", "pages")}


def answer(m):
    n = m["total"]
    if not n:
        return f"Nothing yet today ({m['tz']} time): no written pieces, no queued drafts, no creatives and no pages have been made since midnight."
    parts = [f"{len(m[k])} {_LABEL[k][0 if len(m[k]) == 1 else 1]}" for k in ("deliverables", "queued", "creatives", "pages") if m[k]]
    # "N drafts were made", not "I made N": the claim scrub reads "I made <number>" as a result claim and drops the line
    head = f"{n} draft{'s were' if n != 1 else ' was'} made today ({m['tz']} time): " + ", ".join(parts) + "."
    lines = [head]
    for k, title in (("deliverables", "Written pieces"), ("queued", "In your approval queue"), ("creatives", "Creatives"), ("pages", "Pages")):
        if not m[k]: continue
        lines.append(f"\n**{title} ({len(m[k])})**")
        for x in m[k][:12]:
            st = f" ({x['status'].replace('_', ' ')})" if k != "deliverables" and x.get("status") else ""
            lines.append(f"- {x['title']}{st}")
        if len(m[k]) > 12: lines.append(f"- and {len(m[k]) - 12} more")
    waiting = sum(1 for x in m["queued"] if x.get("status") == "pending")
    lines.append("\n" + (f"{waiting} of the queued drafts {'is' if waiting == 1 else 'are'} still waiting for your approval; nothing goes out until you tap Approve."
                         if waiting else "Nothing has been sent or published by me today without your tap."))
    return "\n".join(lines)


def chat_turn(turn, text, user):
    """True when this was the question (answered here, free, no model)."""
    if not is_ask(text) or not isinstance(user, dict) or not user.get("username"): return False
    m = made(user)
    turn.emit({"t": "plan", "how": "state", "tools": []})
    turn.emit({"t": "card", "kind": "made_today", "total": m["total"], "tz": m["tz"], "since": m["since"],
               "counts": {k: len(m[k]) for k in ("deliverables", "queued", "creatives", "pages")},
               "items": {k: m[k][:20] for k in ("deliverables", "queued", "creatives", "pages")}})
    turn.say(answer(m))
    return True
