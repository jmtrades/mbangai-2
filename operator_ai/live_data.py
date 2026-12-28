"""'Live (owner)' workspace: the programme's REAL data, read at request time from read-only files on the box. OWNER ONLY.

Sources (all read-only; nothing is copied into the repo, the KB, the pitch, the screenshots or the MCP server):
  lead tracker   /workspace/growthops/data/lead_tracker.csv   real prospects + outreach funnel (Y/N stage columns)
  send log       /workspace/outreach_v4/send_log.csv          real sends (date, handle, route, warning)
  dossiers       /workspace/outreach_v4/dossiers/*.md         public-page research per prospect (fit score only is read)
  Skool log      /workspace/skool_level_log.csv               community metrics (numbers only; the free-text notes are not read)
  DM pause flag  /workspace/DM_PAUSE.flag                     if present, every outreach view says "paused" (its text isn't shown)
  KB manifests   data/kb/*/manifest.jsonl                     real ingested content counts
PRIVACY: these files name real third parties. Access needs role=owner AND a non-demo account (auth.demo=0), so the demo owner used
in the pitch never sees it. Audit lines carry counts only; prospects are addressed by an opaque id (never a handle) in URLs.
Nothing here writes to the approval queue or sends anything: lead-rescue drafts are shown to the owner, not queued."""
import csv, datetime as dt, hashlib, os, re
from pathlib import Path
from . import db

def _p(env, default):
    from . import tenancy
    if tenancy.is_client(): return Path("/nonexistent/owner-only")   # a client tenant never reads the owner's files
    return Path(os.environ.get(env, default))
TRACKER = lambda: _p("OPERATOR_LIVE_TRACKER", "/workspace/growthops/data/lead_tracker.csv")
SEND_LOG = lambda: _p("OPERATOR_LIVE_SEND_LOG", "/workspace/outreach_v4/send_log.csv")
DOSSIERS = lambda: _p("OPERATOR_LIVE_DOSSIERS", "/workspace/outreach_v4/dossiers")
SKOOL = lambda: _p("OPERATOR_LIVE_SKOOL", "/workspace/skool_level_log.csv")
PAUSE = lambda: _p("OPERATOR_LIVE_PAUSE", "/workspace/DM_PAUSE.flag")
LABEL = "Live (owner): real people's data. Owner only; never in the pitch, screenshots, student views or MCP."

def _rows(p):
    try:
        with open(p, newline="", encoding="utf-8", errors="ignore") as f: return list(csv.DictReader(f))
    except OSError: return []

def _yes(v): return str(v or "").strip().upper().startswith("Y")
def _date(v):
    m = re.search(r"(\d{4}-\d{2}-\d{2})(?:[ T](\d{1,2}:\d{2}))?", str(v or ""))
    if not m: return None
    try: return dt.datetime.fromisoformat(m.group(1) + (" " + m.group(2) if m.group(2) else ""))
    except ValueError: return None
def pid(handle): return hashlib.sha1(("live|" + (handle or "").lower().lstrip("@")).encode()).hexdigest()[:10]

def _score(handle):
    p = DOSSIERS() / f"{(handle or '').lstrip('@').lower()}.md"
    try: m = re.search(r"^Score:\s*(\d+)", p.read_text(encoding="utf-8", errors="ignore"), re.M)
    except OSError: return None
    return int(m.group(1)) if m else None

def prospects(now=None):
    """One row per tracked prospect. 'unclear' marks rows whose stage cells hold free text (column shift in the sheet)."""
    now = now or dt.datetime.now()
    sends = {}
    for r in _rows(SEND_LOG()):
        h = (r.get("handle") or "").lower().lstrip("@")
        if h and _is_sent(r): sends.setdefault(h, []).append(r)
    out = []
    for r in _rows(TRACKER()):
        h = (r.get("IG handle") or "").strip(); hl = h.lower().lstrip("@")
        raw_sent = (r.get("DM sent (Y/N)") or "").strip()
        unclear = bool(raw_sent) and raw_sent.upper() not in ("Y", "N") and not raw_sent.upper().startswith(("Y ", "N "))
        logged = sends.get(hl, [])
        acct = next((_acct(x) for x in logged), None) or _assigned().get(hl)
        st = {"sent": _yes(raw_sent) or bool(logged), "opened": _yes(r.get("Accepted/Seen (Y/N)")), "replied": _yes(r.get("Reply (Y/N)")),
              "quality_conversation": _yes(r.get("Quality conversation (Y/N)")), "link_sent": _yes(r.get("Booking link sent (Y/N)")),
              "booked": _yes(r.get("Call booked (Y/N)")), "showed": _yes(r.get("Showed (Y/N)")), "closed": bool((r.get("Closed at") or "").strip())}
        if st["replied"]: st["opened"] = True
        touches_at = [d for d in (_date(r.get("DM sent at")), _date(r.get("Follow-up 1 at")), _date(r.get("Follow-up 2 at"))) if d]
        touches_at += [d for d in (_date(f"{x.get('date')} {x.get('time_uk')}") for x in logged) if d]
        last = max(touches_at + [d for d in (_date(r.get("Reply at")),) if d], default=None)
        stage = next((k for k in ("closed", "showed", "booked", "link_sent", "quality_conversation", "replied", "opened", "sent") if st[k]), "researched")
        out.append({"id": pid(h), "name": (r.get("Business name") or "").strip(), "handle": h, "stage": stage, "stages": st, "unclear": unclear,
                    "touches": len(set(t.date() for t in touches_at)) if touches_at else (1 if st["sent"] else 0),
                    "last_touch": last.isoformat(timespec="minutes") if last else None, "days_quiet": (now - last).days if last else None,
                    "found": (r.get("Date found") or "").strip()[:10], "source": (r.get("Source") or "").strip()[:80],
                    "sender": (r.get("Sender") or "").strip()[:40], "next_step": (r.get("Next step") or "").strip()[:160],
                    "outcome": (r.get("Outcome (positive/neutral/negative/none)") or "").split(":")[0].strip(), "score": _score(h),
                    "account": acct})
    seen = {p["handle"].lower().lstrip("@") for p in out}
    for hl, logged in sends.items():   # sends logged for prospects not (yet) in the tracker sheet
        if hl in seen: continue
        touches_at = [d for d in (_date(f"{x.get('date')} {x.get('time_uk')}") for x in logged) if d]
        last = max(touches_at, default=None)
        st = {k: False for k in FUNNEL}; st["sent"] = True
        out.append({"id": pid(hl), "name": "", "handle": "@" + hl, "stage": "sent", "stages": st, "unclear": False,
                    "touches": len(set(t.date() for t in touches_at)) or 1, "last_touch": last.isoformat(timespec="minutes") if last else None,
                    "days_quiet": (now - last).days if last else None, "found": "", "source": "send_log", "sender": "", "next_step": "",
                    "outcome": "", "score": _score(hl), "account": _acct(logged[0])})
    return out

MAIN_ACCOUNT = "juniormartin.ai"
ACCOUNTS = lambda: _p("OPERATOR_LIVE_ACCOUNTS", "/workspace/outreach_v4/accounts.json")
ASSIGN = lambda: _p("OPERATOR_LIVE_ASSIGN", "/workspace/outreach_v4/prospect_assignment.csv")
def _acct(r): return (r.get("account") or "").strip().lstrip("@").lower() or MAIN_ACCOUNT
def _is_sent(r):
    """A send_log row counts as sent unless it is a plan row (route starts 'planned') or was skipped."""
    route = (r.get("route") or "").strip().lower(); w = (r.get("warning") or "").strip().lower()
    return not route.startswith("planned") and w not in ("skipped", "not sent")
def _is_warning(r): return (r.get("warning") or "").strip().lower() not in ("", "none", "pending", "skipped", "not sent", "clean")
def _assigned():
    try: return {(r.get("handle") or "").lower().lstrip("@"): (r.get("account") or "").strip().lower() for r in _rows(ASSIGN())}
    except Exception: return {}
def accounts():
    try:
        import json as _j; return [a["handle"] for a in _j.loads(ACCOUNTS().read_text())["accounts"]]
    except Exception: return [MAIN_ACCOUNT]
def funnel_by_account(ps=None):
    """Funnel per Instagram account plus combined. Prospects with no account recorded count as the main account."""
    ps = prospects() if ps is None else ps
    names = list(dict.fromkeys(accounts() + [p.get("account") or MAIN_ACCOUNT for p in ps]))
    out = {a: funnel([p for p in ps if (p.get("account") or MAIN_ACCOUNT) == a]) for a in names}
    out["combined"] = funnel(ps); return out
def sends_by_account():
    """Daily sent / planned / warnings per account and combined, from send_log.csv."""
    out = {}
    for r in _rows(SEND_LOG()):
        d = r.get("date")
        if not d: continue
        for a in (_acct(r), "combined"):
            x = out.setdefault(a, {}).setdefault(d, {"sent": 0, "planned": 0, "warnings": 0})
            if _is_sent(r): x["sent"] += 1
            elif (r.get("route") or "").strip().lower().startswith("planned"): x["planned"] += 1
            x["warnings"] += _is_warning(r)
    return out

FUNNEL = ("sent", "opened", "replied", "quality_conversation", "link_sent", "booked", "showed", "closed")
def funnel(ps=None):
    ps = prospects() if ps is None else ps
    f = {k: sum(1 for p in ps if p["stages"][k]) for k in FUNNEL}
    f["quality_conversation"] = max(f["quality_conversation"], f["link_sent"]); f["channel"] = "cold"
    return f

def diagnostic(ps=None):
    from . import diagnostic as dg
    f = funnel(ps)
    a = dg.analyse({"outbound": {k: f[k] for k in ("sent", "opened", "quality_conversation", "link_sent", "booked", "showed", "closed")} | {"channel": "cold"}})
    a["funnel"] = f; a["source"] = "lead tracker + send log (real); benchmarks and citations from the programme's own material"
    return a

def lead_rescue(ps=None, profile=None, queue_dms=False, by="owner"):
    """Quiet real prospects ranked, with value-only drafts SHOWN to the owner.
    queue_dms=True: queue Instagram DM drafts only via outreach_loop (approval-gated, never email, never auto-send)."""
    from . import workers
    ps = prospects() if ps is None else ps
    leads = []
    for p in ps:
        s = p["stages"]
        if p.get("opted_out") or p.get("do_not_contact") or not s["sent"] or s["closed"] or p["outcome"] == "negative": continue
        if s["booked"] and not s["showed"]: status = "no-show"
        elif s["replied"] and not s["link_sent"]: status = "thinking"
        elif not s["replied"] and p["touches"] < 3 and (p["days_quiet"] or 0) >= 3: status = "went quiet"
        else: continue
        leads.append({"name": p["name"] or p["handle"], "brand": p["name"] or p["handle"], "status": status, "notes": p["next_step"],
                      "days_quiet": p["days_quiet"] or 0, "_id": p["id"], "id": p["id"], "_touches": p["touches"]})
    if not leads: return {"headline": "No quiet real leads to rescue right now.", "leads": [], "paused": paused(), "queued": []}
    out = workers.sk_lead_rescue({"leads": leads}, profile or {}, run=None)
    byname = {l["name"]: l for l in leads}
    for o in out["leads"]:
        l = byname.get(o["lead"], {}); o["id"] = l.get("_id"); o["touches"] = l.get("_touches")
    queued = []
    if queue_dms and not paused():
        from . import outreach_loop as _ol
        queued = _ol.queue_rescue_dms(leads, by=by).get("queued") or []
        out["note"] = f"{len(queued)} DM drafts queued for approval (Instagram MOCK; email never used). Nothing sent." + (" DM pause is ON." if paused() else "")
    else:
        out["note"] = ("Drafts shown here only. Pass queue_dms to put DM drafts in the approval queue (never email)."
                       + (" DM pause is ON — queue skipped." if paused() else ""))
    out["paused"] = paused(); out["queued"] = queued; out["sent"] = 0
    return out

def setter_audit(ps=None):
    from . import workers
    ps = prospects() if ps is None else ps
    by = {}
    for p in ps:
        if not p["stages"]["sent"]: continue
        name = re.sub(r"\s*\(.*", "", p["sender"]) or "unrecorded"
        s = by.setdefault(name, {"name": name, "sent": 0, "replies": 0, "quality_conversations": 0, "links_sent": 0, "booked": 0, "showed": 0})
        st = p["stages"]; s["sent"] += 1; s["replies"] += st["replied"]; s["quality_conversations"] += st["quality_conversation"]
        s["links_sent"] += st["link_sent"]; s["booked"] += st["booked"]; s["showed"] += st["showed"]
    setters = list(by.values())
    out = workers.sk_setter_audit({"setters": setters}, {}) if setters else {"headline": "No sends recorded.", "setters": []}
    out["counts"] = setters
    daily = {}
    for r in _rows(SEND_LOG()):
        if _is_sent(r) and _acct(r) == MAIN_ACCOUNT: daily[r.get("date")] = daily.get(r.get("date"), 0) + 1
    out["sends_per_day"] = [{"date": k, "sends": v, "cap": 5, "over_cap": v > 5} for k, v in sorted(daily.items()) if k]
    out["sends_by_account"] = sends_by_account()
    out["warnings_logged"] = sum(1 for r in _rows(SEND_LOG()) if _is_warning(r))
    out["cap_note"] = "5 sends a day is the operator's own account-safety cap (outreach playbook), not a programme benchmark."
    return out

SKOOL_NUM = ("members", "visitors_30d", "signups_30d", "conversion_pct", "engagement_pct", "src_direct", "src_skool", "src_facebook", "src_instagram")
def skool():
    rows = []
    for r in _rows(SKOOL()):
        row = {"at": (r.get("timestamp") or "")[:16]}
        for k in SKOOL_NUM:
            try: row[k] = float(r.get(k)) if r.get(k) not in (None, "", "—") else None
            except ValueError: row[k] = None
        row["mrr"] = (r.get("mrr") or "").strip() if re.fullmatch(r"\$?[\d,.]+", (r.get("mrr") or "").strip()) else None
        row["level2"] = (r.get("level2_status") or "").split(";")[0][:90]
        rows.append(row)
    return {"latest": rows[-1] if rows else None, "series": rows, "note": "Numbers only; the log's free-text notes are not read."}

def kb_counts():
    from . import kb_sources
    act = kb_sources.active_ids(); out = []
    for cid, meta in kb_sources.CORPORA.items():
        m = kb_sources.read_manifest(cid)
        out.append({"corpus": cid, "licence": meta["licence_status"], "ok": sum(1 for r in m if r.get("status") == "ok"), "live": len(act.get(cid, {})),
                    "words": sum(r.get("words", 0) for r in m if r.get("status") == "ok")})
    return out

def paused(): return PAUSE().exists()

def sources():
    out = []
    for key, p in (("lead_tracker", TRACKER()), ("send_log", SEND_LOG()), ("dossiers", DOSSIERS()), ("skool_log", SKOOL())):
        ex = p.exists(); n = (len(list(p.glob("*.md"))) if p.is_dir() else len(_rows(p))) if ex else 0
        out.append({"key": key, "path": str(p), "exists": ex, "rows": n,
                    "updated": dt.datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="minutes") if ex else None})
    return out

def summary():
    ps = prospects(); f = funnel(ps); sk = skool()["latest"]; src = sources()
    # D5: say plainly when none of the owner's data files is on this server, instead of "missing" rows and a 0 that looks like a fact
    n_ok = sum(1 for s in src if s["exists"])
    return {"label": LABEL, "paused": paused(), "sources": src, "funnel": f,
            "connected": n_ok > 0, "connected_sources": n_ok,
            "status": "connected" if n_ok == len(src) else "partly connected" if n_ok else "not connected",
            "status_note": None if n_ok else ("Not connected: the lead tracker, send log, dossiers and Skool log are not on this server, "
                                              "so there is nothing to show yet. Nothing is broken and nothing is sent from here."), "funnel_by_account": funnel_by_account(ps), "prospects": len(ps),
            "unclear_rows": sum(1 for p in ps if p["unclear"]), "skool": sk, "kb": kb_counts(), "logins": LOGINS}

def audit(by, what, n): db.audit(by, "live_read", what, f"{n} rows (counts only)")

# Exactly what each live connection needs. The owner supplies these in their own account; nothing is connected from the box.
LOGINS = [
 {"feature": "Meta Ads (read-only insights; ad creative diagnosis)", "needs": "A Meta Business system-user access token with ads_read on the ad account, plus the ad account id (act_...). Created in Business Settings > System users by an admin of the business.", "login": "Meta Business Manager admin login"},
 {"feature": "CRM (pipeline, contacts, calendar; lead rescue, setter audit)", "needs": "A CRM Private Integration token for the sub-account with contacts.readonly, opportunities.readonly, calendars.readonly, plus the location id.", "login": "CRM agency or sub-account admin login"},
 {"feature": "Telegram bot", "needs": "A bot token from @BotFather (/newbot), and a public HTTPS URL for the webhook (see hosting).", "login": "Any Telegram account (phone number) to talk to BotFather"},
 {"feature": "Slack bot", "needs": "A Slack app installed to the workspace: bot token (xoxb-...) and signing secret; scopes app_mentions:read, chat:write, im:history; Events URL (needs hosting).", "login": "Slack workspace admin login (api.slack.com/apps)"},
 {"feature": "Payments and member webhooks", "needs": "A Stripe restricted key (read: customers, subscriptions, charges) and a webhook signing secret for checkout.session.completed / customer.subscription.deleted / charge.refunded.", "login": "Stripe account owner/admin login"},
 {"feature": "SMS and phone voice", "needs": "A Twilio (or similar) account SID + auth token, one purchased phone number (a paid item: needs the owner's OK), and A2P 10DLC registration for US SMS.", "login": "Twilio console login"},
 {"feature": "Web voice (STT/TTS)", "needs": "A speech provider API key (paid per minute; needs AI/voice budget) and MBang's written consent for any voice likeness.", "login": "Provider console login"},
 {"feature": "Google Drive source sync", "needs": "OAuth client (or a service account shared on the folder) with drive.readonly, plus the folder id.", "login": "Google account that owns the Drive folder"},
 {"feature": "Mailbox (email channel)", "needs": "An inbound route (e.g. a forwarding address or IMAP read) and a sending domain with SPF/DKIM. SENDING IS UNDER A FULL STOP: inbound read only until the owner lifts it.", "login": "Mail provider admin login"},
 {"feature": "Hosting (public minis, embed, webhooks)", "needs": "A host with HTTPS and a domain or subdomain (DNS access), and the owner's approval to publish.", "login": "Hosting account login + DNS (registrar) login"},
]
