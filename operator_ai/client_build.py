"""G27: "Build everything for my client <Name>": real, tracked deliverables for a member's client (was plan-only: agents/fulfilment.py).

One message does all of this, with nothing sent:
  1. the client's workspace entry (client_memory, no web research started here);
  2. a fulfilment board (fulfilment_state) with one task per asset: offer doc, funnel page copy (draft, not published), ad pack, VSL script,
     onboarding plan, first weekly client report (draft);
  3. each asset built with the existing builders (mbang.run_chat, one skill each), scoped to the client by name and saved profile;
  4. each task moves planned -> in_progress -> done ONLY with the saved document recorded as its artifact and read back from the database
     (fulfilment_state's rule); a build that fails or comes back empty is BLOCKED with the reason, never a placeholder;
     an outline written with AI writing off is BLOCKED "outline only" (honest), not done;
  5. the client update email is queued for the member's approval (db.enqueue -> the approval queue). Nothing leaves the app.
board(client, user) is the status board (tasks, state, link to each deliverable). Chat: route(text) -> {"tool": "client_build", "client": name}."""
import re, traceback
from . import db

ASSETS = [   # key, skill, title, brief
    ("offer", "offer", "Offer document", "Write the offer document for my client {name}: offer, unique mechanism, what's included, who it's for."),
    ("funnel", "funnel", "Funnel pages (draft)", "Write the funnel page copy for my client {name} as a draft (not published): landing page and booking/thank-you page."),
    ("ads", "ads", "Ad pack", "Write the ad pack for my client {name}: angles, hooks, ad copy and creative briefs. Practice only, nothing launched."),
    ("vsl", "vsl", "VSL script", "Write the VSL script for my client {name}."),
    ("onboarding", "onboarding", "Onboarding plan", "Write the onboarding plan for my client {name}: first 30 days, kickoff agenda, what we need from them."),
    ("report", "report", "Weekly client report (draft)", "Draft the first weekly client report for my client {name}. Use only figures they gave; say 'no record yet' for anything missing."),
]
ROUTE = re.compile(r"\b(?:build|make|create|do|set\s+up|run)\b[^.?!\n]{0,30}\b(?:everything|all\s+(?:of\s+)?(?:it|the\s+(?:assets|pieces|work))|the\s+(?:whole|full)\s+(?:thing|package|fulfilment|delivery)|full\s+fulfilment|fulfilment)\b[^.?!\n]{0,20}\bfor\s+(?:my\s+|our\s+)?(?:new\s+)?client\s+(?:called\s+|named\s+)?(.{2,80}?)\s*[.?!]*$", re.I)

def route(text):
    m = ROUTE.search((text or "").strip())
    if not m: return None
    name = m.group(1).strip(" \"'“”")
    return {"tool": "client_build", "client": name} if name else None

def _tasks():
    return [{"key": k, "title": t, "milestone": "first build", "requires": ["document"], "resource": "builder", "sop_step": i + 1, "source": "member", "label": "client build"}
            for i, (k, _s, t, _b) in enumerate(ASSETS)]

def _link(did): return f"#/deliverables?id={did}" if did else None

def _board(client, rows):
    from . import fulfilment_state as FS
    tasks = []
    for row in rows:
        docs = row["artifacts"]
        ref = next((a.get("ref") for a in docs if isinstance(a, dict) and a.get("kind") == "document" and a.get("ok")),
                   None) if isinstance(docs, list) else None
        task = {k: row[k] for k in ("id", "key", "title", "state", "blocked_reason")}
        tasks.append({**task, "deliverable": ref, "link": _link(ref)})
    return {"client": client, "tasks": tasks, "summary": FS.summarize_tasks(client, rows)}


def board(client, user):
    from . import fulfilment_state as FS
    return _board(client, FS.tasks_for(client, user))


def boards(clients, user):
    from . import fulfilment_state as FS
    return {name: _board(name, rows) for name, rows in FS.board_rows(clients, user).items()}


def build(user, name, builder=None, step=None):
    """Run the whole client build. builder(request, user, skill) -> {"deliverables": [{"id": ...}], "ai": bool}; default mbang.run_chat.
    step(key, label, status, detail) reports progress (chat step cards). Returns {client, board, queued, built, blocked}."""
    from . import client_memory as CM, fulfilment_state as FS, mbang, member_context
    step = step or (lambda *a, **k: None)
    who = {"username": user["username"], "role": user.get("role") or "owner"}
    c, _created = CM.add(user, name, research=False)
    cname = c["name"]
    existing = {t["key"]: t for t in FS.tasks_for(cname, who)}
    if not existing:
        FS.plan_client(cname, who, tasks=_tasks())
        existing = {t["key"]: t for t in FS.tasks_for(cname, who)}
    prof = CM.profile_text(c) if hasattr(CM, "profile_text") else ""
    builder = builder or (lambda req, u, sk: mbang.run_chat(req, u, [sk]))
    built, blocked = [], []
    for key, skill, title, brief in ASSETS:
        t = existing.get(key)
        if not t or t["state"] == "done": continue
        step(key, f"{cname}: {title}", "running", "")
        if t["state"] == "planned": FS.start(t["id"], who)
        req = brief.format(name=cname) + (f"\n\nWhat I know about {cname}: {prof}" if prof else "") + f"\n\nThis is for my client {cname}, not my own business. Nothing is sent or published."
        try:
            token = member_context.FOR_CLIENT.set(c["id"])
            try: out = builder(req, who, skill) or {}
            finally: member_context.FOR_CLIENT.reset(token)
            did = next((d.get("id") for d in out.get("deliverables") or [] if d.get("id")), None)
        except Exception as e:
            traceback.print_exc(); out, did = {}, None
            FS.block(t["id"], f"build did not finish ({type(e).__name__})", who); blocked.append(key); step(key, f"{cname}: {title}", "blocked", "The build didn't finish; ask again to retry this piece."); continue
        if not did:
            FS.block(t["id"], "the builder returned no document", who); blocked.append(key); step(key, f"{cname}: {title}", "blocked", "No document came back"); continue
        FS.record_artifact(t["id"], "document", did, who, ok=True, detail=title)
        try: md = (mbang.deliverable(did) or {}).get("markdown") or ""
        except Exception: md = ""
        FS.record_readback(t["id"], "deliverables table", bool(md.strip()), who, detail=f"{len(md.split())} words read back" if md.strip() else "saved document is empty")
        if not md.strip(): blocked.append(key); step(key, f"{cname}: {title}", "blocked", "Saved document was empty"); continue
        if out.get("ai") is False:
            FS.record_quality(t["id"], "written by AI", False, who, note="outline only: AI writing was off, so this is a template outline")
            blocked.append(key); step(key, f"{cname}: {title}", "blocked", "Outline only: AI writing was off"); continue
        FS.complete(t["id"], who); built.append({"key": key, "title": title, "deliverable": did})
        try: CM.add_history(user, c["id"], "deliverable", f"{title} built", {"deliverable": did})
        except Exception: pass
        step(key, f"{cname}: {title}", "done", "Saved and read back")
    done_titles = [b["title"] for b in built]
    body = (f"Hi {cname},\n\nQuick update: we've drafted " + (", ".join(done_titles) if done_titles else "the plan for your first pieces") +
            ". I'll walk you through them before anything goes live.\n\nThanks")
    qid = None
    try:
        qid = db.enqueue(None, "client_build", "client update", "email", cname, f"Update: {cname}", body, {"client": cname, "client_id": c["id"]}, False)
    except Exception: traceback.print_exc()
    try: db.audit(user["username"], "client_build", f"client:{c['id']}", f"built={len(built)} blocked={len(blocked)} queued={qid}")
    except Exception: pass
    return {"client": cname, "client_id": c["id"], "board": board(cname, who), "built": built, "blocked": blocked, "queued": qid, "sent": 0}

def t_client_build(turn, sid, c, user):
    """Chat tool: one message builds every asset for the named client and shows the board."""
    name = str(c.get("client") or "").strip()
    if not name:
        turn.question("Which client is this for? Give me their business name.", []); return {"tool": "client_build", "needs": "client", "final": True}
    def step(key, label, status, detail):
        turn.step(f"{sid}-{key}", label=label, tool="client_build", status=status, **({"detail": detail} if detail else {}))
    turn.step(sid, label=f"Building everything for {name}", status="running")
    out = build(user, name, step=step)
    turn.emit({"t": "card", "kind": "fulfilment_board", "client": out["client"], "tasks": out["board"]["tasks"], "queued": out["queued"],
               "label": "Drafts for your client. Nothing has been sent or published."})
    turn.step(sid, label=f"{out['client']}: {len(out['built'])} built, {len(out['blocked'])} blocked", status="done")
    lines = [f"Built for {out['client']}: " + (", ".join(b["title"] for b in out["built"]) or "nothing yet") + "."]
    if out["blocked"]:
        lines.append("Blocked: " + "; ".join(f"{t['title']} ({t['blocked_reason']})" for t in out["board"]["tasks"] if t["state"] == "blocked") + ".")
    lines.append("The client update email is in your approval queue. Nothing has been sent." if out["queued"] else "Nothing has been sent.")
    turn.say(" ".join(lines))
    return {"tool": "client_build", "client": out["client"], "built": len(out["built"]), "blocked": out["blocked"], "queued": 1 if out["queued"] else 0, "final": True}
