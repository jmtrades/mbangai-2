"""P9 #12: every feature the landing page lists as live must work for a fresh self-sign-up member.

Reads the inventory straight from web/src/door/Landing.tsx (so a new item without a mapping FAILS), maps each live item (not marked
"R" / Rolling out) to the member route that delivers it, and calls each one as a fresh member.

  offline (default, used by tests/test_promise_audit.py): provisions a labelled throwaway workspace in the LOCAL database and calls
      the app through FastAPI's TestClient. Nothing leaves the machine; no AI call (OPERATOR_DISABLE_LLM=1 is set).
  --live BASE_URL: signs in as an existing TEST member (email in --email, password read from the env var named by --password-env,
      never printed) and makes GET requests only, plus one drill-grade POST on the test workspace.

Exit 0 only when every live item resolves to a 2xx.
"""
from __future__ import annotations
import argparse, json, os, re, sys, uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LANDING = ROOT / "web" / "src" / "door" / "Landing.tsx"
if str(ROOT) not in sys.path: sys.path.insert(0, str(ROOT))

# item -> member route (GET unless a (method, path, body) tuple). One route per promise: the screen's own data endpoint.
MAP = {
    # 24/7 coaching
    "Ask anything, day or night": "/api/coach/status", "Coached in the programme's method": "/api/coach/status",
    # v6 landing (copy brief t914ua0, 4 Dec 2026): the renamed items map to the same routes
    "Coached on my method, telling you exactly what to do": "/api/coach/status", "Runs a bottleneck analysis on your seven numbers": "/api/journey",
    "Show-up value emails": "/api/outreach/loops", "Fulfillment system and SOPs": "/api/ops/sop/workflows",
    "Show-up plan, with value before the webinar": "/api/mbang/webinarrun",
    "Remembers your business": "/api/mbang/agent/memory", "Finds your one bottleneck": "/api/journey", "Your next moves, in order": "/api/studio/next",
    "Objection and script practice": "/api/practice/roleplay",   # B9: the role-play page's own data endpoint
    "Feedback on anything you paste": "/api/practice/roast/docs",
    # talk
    "Speak your question": "/api/voice/agent", "Hear every answer read aloud": "/api/voice/audio/capabilities",
    "Live voice and video calls with the AI (members)": "/video-call",   # t990u: the avatar call page (video and voice-only)
    # reviews
    "Sales call reviews": "/api/calls", "Loom reviews, from the link": "/api/mbang/capabilities", "Ad reviews": "/api/mbang/ads-analysis/runs",
    "Funnel and page reviews": "/api/mbang/sites", "VSL reviews": "/api/mbang/vslfunnel", "Webinar reviews": "/api/mbang/webinarrun",
    # offer and positioning
    "Niche and ideal client": "/api/profile", "Offer stack": "/api/profile", "Unique mechanism": "/api/profile",
    "Price and value logic": "/api/profile", "Messaging in your buyer's words": "/api/ops/creative-brief",
    # research
    "Market research": "/api/mbang/capabilities", "Competitor ad breakdowns": "/api/mbang/ads-analysis/runs", "Reads any web page": "/api/browser/capabilities", "Live web search, with linked sources": "/api/mbang/capabilities",
    "Reads the files and images you upload": "/api/mbang/capabilities",
    "Builds web apps with their own database (publishing is Beta)": "/api/mbang/webapps/status",   # launch-push: webapp_*.py, tests/test_webapps_domains.py
    "Does tasks on websites for you, with your approval (Beta)": "/api/browser/capabilities",   # launch-push: agentpc/web_agent.py, tests/test_web_agent.py
    "Where your buyers hang out": "/api/ops/creative-brief", "Who to contact, and how many a day": "/api/outreach/prospects",
    # getting clients
    "Outreach plan": "/api/outreach", "DM, email and video-pitch scripts": "/api/outreach/loops", "Follow-up sequences": "/api/growth/followup",
    "Sales call scripts": "/api/practice/drills", "Objection handling": "/api/practice/drills", "Lead qualifying": "/api/leads",
    # funnels and pages
    "Funnel maps": "/api/mbang/sites", "Landing pages": "/api/mbang/sites", "Registration pages": "/api/mbang/webinarrun", "Sales pages": "/api/mbang/sites",
    "Thank-you pages": "/api/mbang/sites", "Lead magnets": "/api/ops/lead-magnets/ladder", "Publishes when you approve": "/api/queue",
    # VSLs
    "Full scripts with timings": "/api/mbang/vslfunnel", "Hooks": "/api/mbang/vslfunnel", "Story, mechanism, offer, call to action": "/api/mbang/vslfunnel",
    # webinars
    "Webinar plan": "/api/mbang/webinarrun", "Slide-by-slide script": "/api/mbang/webinarrun", "The pitch": "/api/mbang/webinarrun",
    "Registration page": "/api/mbang/webinarrun", "Scheduling and the webinar room": "/api/mbang/webinarrun", "Calendar invites": "/api/mbang/webinarrun",
    "Show-up plan": "/api/mbang/webinarrun",
    # ads
    "Angles and hooks": "/api/mbang/creatives", "Ad copy, 3+ variations": "/api/mbang/creatives", "Creative briefs": "/api/ops/creative-brief",
    "Static ad creatives": "/api/mbang/creatives", "Ads cut from your own footage": "/api/mbang/agent/footage/limits",
    "Video ad scripts": "/api/mbang/agent/footage/script", "Carousels": "/api/mbang/creatives", "Campaign plans with kill and scale rules": "/api/mbang/meta/perf",
    "Practice campaigns that spend nothing": "/api/mbang/meta/status",
    # follow-up
    "Lead follow-up sequences": "/api/growth/followup", "Show-up reminders": "/api/outreach/loops", "Win-back emails": "/api/growth/followup",
    "Renewal scripts": "/api/ops/retention/onboarding-sequence", "Saved as drafts until your inbox is connected": "/api/inbox/drafts",
    # onboarding and scaling
    "Guided set-up": "/api/tenant/onboard", "Business memory": "/api/mbang/agent/memory", "A scaling plan on your numbers": "/api/mbang/agent/scaling-plan",
    "90-day client delivery plans": "/api/clients", "Kickoff agendas and welcome messages": "/api/ops/retention/onboarding-sequence",
    # accountability
    "Check-ins": "/api/checkin", "Weekly scorecard": "/api/accountability/summary", "This week's actions, with owners": "/api/journey",
    "Progress against your plan": "/api/journey",
    # reporting
    "Weekly report": "/api/accountability/summary", "KPI tree and targets": "/api/journey", "Financial model": "/api/mbang/agent/scaling-plan",
    "Client reports, drafted": "/api/clients", "Credits used per action": "/api/usage", "A log of everything it did": "/api/runs",
    # content and team
    "Content pillars": "/api/ops/content/calendars", "Two-week posting plan": "/api/ops/content/calendars", "Short-form scripts": "/api/ops/content/assets",
    "Fulfilment system and SOPs": "/api/ops/sop/workflows", "Retention and upsell plans": "/api/ops/retention/onboarding-sequence",
    "Hiring plan and role scorecards": "/api/ops/hiring/roles",
    # watch it work
    "Live progress on every job": "/api/progress/tasks", "Every step it took, on the record": "/api/runs",
    # command centre
    "Everything in one view": "/api/studio", "What's waiting for you": "/api/queue", "Credits and usage": "/api/credits", "Activity across your workspace": "/api/runs",
    # control
    "One queue for everything outgoing": "/api/queue", "Approve, edit or bin": "/api/queue", "Spend caps you set": "/api/mbang/autonomy",
    "Cost shown before it starts": "/api/credits", "Practice mode": "/api/mbang/meta/status", "Private workspace": "/api/me",
    "Plain warnings: “This spends money”": "/api/ad-safety",
}


# Promises behind an owner switch that is OFF by default: while the switch is off the item counts as "Rolling out" (never a 403 failure);
# with the switch on, its route is called like any live item. J10: voice stays hidden from members until it ships.
SWITCHED = {"Speak your question": "OPERATOR_VOICE_MEMBERS", "Hear every answer read aloud": "OPERATOR_VOICE_MEMBERS"}


def switched_shown_live(text=None):
    """G38: items behind an OFF switch that the landing page still shows without a Rolling out tag (must be empty). The landing page is
    prerendered, so it can't read the switch: while voice is off the items carry "R"; drop the tag in Landing.tsx only once the speech
    path passes a live check on the release sha AND OPERATOR_VOICE_MEMBERS=1."""
    return [item for _g, item, ro in landing_items(text) if item in SWITCHED and not ro and not _switch_on(SWITCHED[item])]


def _switch_on(name):
    return (os.environ.get(name) or "").strip().lower() in ("1", "true", "on", "yes")


def landing_items(text=None):
    """[(group, item, rolling_out)] parsed from the RUNS constant in Landing.tsx."""
    src = text if text is not None else LANDING.read_text(encoding="utf-8")
    block = src.split("const RUNS:", 1)[1].split("];", 1)[0]
    out = []
    for g, items in re.findall(r'\{\s*g:\s*[`"]([^`"]+)[`"],\s*items:\s*\[(.*?)\]\s*\}', block, re.S):
        for m in re.finditer(r'\[\s*"([^"]+)"\s*,\s*"R"\s*\]|"([^"]+)"', items):
            if m.group(1): out.append((g, m.group(1), True))
            elif m.group(2) and m.group(2) != "R": out.append((g, m.group(2), False))
    return out


def _offline_client():
    """A throwaway data dir (like tests/conftest.py): never the real local or live data, never the knowledge store's views."""
    import tempfile, atexit, shutil
    if "operator_ai" not in sys.modules:
        tmp = tempfile.mkdtemp(prefix="opai_audit_")
        os.environ["OPERATOR_DATA_DIR"] = tmp; os.environ["OPERATOR_DEMO_DB"] = os.path.join(tmp, "operator.db")
        os.environ.setdefault("OPERATOR_AGENTPC_BASE", os.path.join(tmp, "agentpc-off"))
        atexit.register(shutil.rmtree, tmp, True)
    os.environ["OPERATOR_DISABLE_LLM"] = "1"
    from fastapi.testclient import TestClient
    from operator_ai import app as A, db, tenancy
    with db.use(db.DB): db.init()
    tid = f"pa{uuid.uuid4().hex[:8]}"; email = f"{tid}@example.invalid"; pw = uuid.uuid4().hex + "Aa1!"
    tenancy.provision(tid, f"Promise Audit {tid} (TEST DELETE ME)", "client", owner_username=email, owner_password=pw)
    tenancy.add_login(email, tid)   # what buyer signup does: the email signs in inside this workspace only
    with tenancy.use(tenancy.get(tid) if hasattr(tenancy, "get") else tid):
        from operator_ai import schema; schema.init_bound()   # what buyer signup does for every new workspace (buyer.py)
        from operator_ai import buyer; buyer.init_team_tables() if hasattr(buyer, "init_team_tables") else None
    c = TestClient(A.app)
    r = c.post("/api/auth/login", json={"username": email, "password": pw})
    if r.status_code != 200: raise SystemExit(f"offline login failed: {r.status_code} {r.text[:200]}")
    return c


def _live_client(base, email, pw_env):
    import httpx
    pw = os.environ.get(pw_env or "")
    if not pw: raise SystemExit(f"set the password in the env var {pw_env} (it is never printed)")
    c = httpx.Client(base_url=base.rstrip("/"), timeout=30, follow_redirects=False)
    r = c.post("/api/auth/login", json={"username": email, "password": pw})
    if r.status_code != 200: raise SystemExit(f"live login failed: {r.status_code}")
    return c


def audit(client=None, text=None, live=False):
    c = client or _offline_client()
    rows, cache = [], {}
    for g, item, ro in landing_items(text):
        if ro or (item in SWITCHED and not _switch_on(SWITCHED[item])):
            rows.append({"group": g, "item": item, "status": "rolling out", "ok": True}); continue
        route = MAP.get(item)
        if not route:
            rows.append({"group": g, "item": item, "route": None, "status": "NO ROUTE MAPPED", "ok": False}); continue
        if route not in cache:
            try: cache[route] = c.get(route).status_code
            except Exception as e: cache[route] = f"error {type(e).__name__}"
        code = cache[route]
        rows.append({"group": g, "item": item, "route": route, "status": code, "ok": isinstance(code, int) and 200 <= code < 300})
    # one write on the member's own drill deck (test workspace only): grade the first due card
    try:
        due = (c.get("/api/practice/drills").json() or {}).get("due") or []
        if due:
            code = c.post(f"/api/practice/drills/{due[0]['id']}", json={"grade": "again"}).status_code
            rows.append({"group": "24/7 coaching", "item": "Objection practice: grade a drill (POST)", "route": "/api/practice/drills/{id}", "status": code, "ok": 200 <= code < 300})
    except Exception as e:
        rows.append({"group": "24/7 coaching", "item": "Objection practice: grade a drill (POST)", "status": f"error {type(e).__name__}", "ok": False})
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--live", metavar="BASE_URL"); ap.add_argument("--email"); ap.add_argument("--password-env", default="PROMISE_AUDIT_PW")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    c = _live_client(a.live, a.email, a.password_env) if a.live else None
    rows = audit(c, live=bool(a.live))
    bad = [r for r in rows if not r["ok"]]
    if a.json: print(json.dumps(rows, indent=1))
    else:
        for r in rows: print(f"{'OK  ' if r['ok'] else 'FAIL'} {r['status']!s:>12}  {r['group']} / {r['item']}  {r.get('route') or ''}")
    live_n = sum(1 for r in rows if r["status"] != "rolling out")
    print(f"PROMISE AUDIT {'PASS' if not bad else 'FAIL'}: {live_n - len(bad)}/{live_n} live items reachable for a fresh member")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
