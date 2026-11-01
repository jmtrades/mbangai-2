"""Owner morning brief (22 Oct, beyond parity): the few things to do today, in order, from data the app already has.
Rules only, no AI. Read-only: it changes nothing and sends nothing. The plain-text version is for the owner to copy if they want it."""
import time
from . import db

def _queue():
    qs = {r["status"]: r["n"] for r in db.q("SELECT status, COUNT(*) n FROM queue GROUP BY status")}
    return qs.get("pending", 0), qs.get("blocked_guardrail", 0)

def build(now=None):
    from .agents import accountability
    from . import studio, readiness
    now = now or time.time()
    items = []
    pend, held = _queue()
    if pend or held:
        items.append({"key": "queue", "screen": "queue", "weight": 90 + min(held, 5),
                      "title": f"{pend} draft{'s' if pend != 1 else ''} waiting for a decision" + (f", {held} held by the copy rules" if held else ""),
                      "why": "Nothing goes out until you approve it. Held drafts need their wording fixed first."})
    sc = sorted(accountability.score_all(), key=lambda x: -x["risk"])
    high = [x for x in sc if x["level"] == "high"]
    if high:
        names = ", ".join(f"{x['name']} ({x['flags'][0]})" if x.get("flags") else x["name"] for x in high[:3])
        items.append({"key": "students", "screen": "accountability", "weight": 80 + min(len(high), 9),
                      "title": f"{len(high)} student{'s' if len(high) != 1 else ''} at high risk this week",
                      "why": f"Start with {names}. The accountability screen drafts the nudge; you approve it."})
    na = studio.next_action()
    if na.get("domain"):
        items.append({"key": "funnel", "screen": "studio", "weight": 70,
                      "title": f"Fix {na['stage']} first ({na.get('rate_pct') or 0:g}%)",
                      "why": f"{na['why']} Run {na['domain_label']} in the Studio. Source: {na['source']}."})
    from . import tenancy
    s = readiness.scorecard() if not tenancy.is_client() else {"logins": []}   # fix3 #2: the platform's own logins; a member's "scorecard" link landed on Get started
    waiting = [k for k in s["logins"] if k["state"] == "waiting for the key"]
    if waiting:
        items.append({"key": "logins", "screen": "scorecard", "weight": 40,
                      "title": f"{len(waiting)} connection{'s' if len(waiting) != 1 else ''} waiting for a login",
                      "why": f"Each is built and tested on a practice adapter; only the key is missing ({', '.join(k['label'] for k in waiting[:4])}{', ...' if len(waiting) > 4 else ''})."})
    items.sort(key=lambda x: -x["weight"])
    for i, x in enumerate(items, 1): x["rank"] = i
    day = time.strftime("%a %d %b", time.localtime(now))
    text = f"Morning brief, {day}\n" + "\n".join(f"{x['rank']}. {x['title']}. {x['why']}" for x in items) if items else f"Morning brief, {day}\nNothing needs you today."
    return {"day": day, "items": items, "text": text, "sends": False}
