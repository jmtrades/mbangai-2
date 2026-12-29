"""Owner console (SPEC_MBANG_v2.md §12 rows 24-31): knowledge-base admin, personality & style, payment-linked members (MOCK payments
only), Recent Queries + unanswered list, engagement alerts. Zero AI. Nothing is sent: invites and digests are drafts in the queue.

Identity: the brand is shared (Kajabi Live #47 suggests two brothers present as 'MBang'), so no first name is hard-coded anywhere.
The name shown to members comes from settings.owner_display_name (default "MBang")."""
import hashlib, hmac, json, re, secrets, time
from pathlib import Path
from . import db, settings, config, kb_sources, index, auth
from .runtime import scrub

from . import voice_style as _vs
# Defaults = the programme voice mined from the owner's own lessons (docs/VOICE_PROFILE.md). Every field stays editable per tenant.
PERSONALITY_DEFAULTS = {"owner_display_name": "MBang", "assistant_name": "MBang AI", "instructions": _vs.INSTRUCTIONS, "speaking_style": _vs.SPEAKING_STYLE,
                        "rules": list(_vs.PROGRAMME_RULES), "examples": list(_vs.EXAMPLES), "no_answer_message": _vs.NO_ANSWER}
LIMITS = {"rules": 20, "examples": 30}
def _style_note():
    try:
        from . import llm
        if not llm.budget_zero():
            return "Speaking style, instructions and examples are applied to AI answers (AI budget on). Limits and banned words stay enforced on every answer."
    except Exception: pass
    return "Stored and shown to the team. Applying the speaking style and examples to generated answers needs AI budget (rules-only answers are extractive)."
STYLE_NOTE = "Stored and shown to the team. Applying the speaking style and examples to generated answers needs AI budget (rules-only answers are extractive)."  # fallback constant

def client_defaults():
    """Defaults for a CLIENT (buyer) tenant: their own brand name, the quote-free voice, no examples, no owner names."""
    brand = ""
    try:
        b = settings.get("brand", "") or ""
        brand = (b if isinstance(b, str) else (b.get("name") or b.get("business_name") or "")).strip()
    except Exception: pass
    if not brand:
        from . import tenancy; t = tenancy.current() or {}; brand = (t.get("name") or "Your programme").strip()
    return {"owner_display_name": brand[:80], "assistant_name": f"{brand[:60]} assistant", "instructions": _vs.NEUTRAL_INSTRUCTIONS,
            "speaking_style": _vs.NEUTRAL_SPEAKING_STYLE, "rules": list(_vs.RULES), "examples": [], "no_answer_message": _vs.NEUTRAL_NO_ANSWER}

def _defaults():
    from . import tenancy
    return client_defaults() if tenancy.is_neutral() else dict(PERSONALITY_DEFAULTS)   # t216u: programme members get the programme voice

def _stock_voice(k, v):
    """Saved copies of the neutral voice or of the programme default itself. Ignoring them loads the current mined voice."""
    if k == "speaking_style":
        s = str(v or "").strip()
        return s in {_vs.NEUTRAL_SPEAKING_STYLE.strip(), _vs.SPEAKING_STYLE.strip()}
    if k == "instructions":
        s = str(v or "").strip()
        return s in {_vs.NEUTRAL_INSTRUCTIONS.strip(), _vs.INSTRUCTIONS.strip()}
    if k == "examples":
        return list(v or []) in ([], list(_vs.EXAMPLES))
    return False


def _programme_voice():
    """Programme tenants, and unpaid or trial workspaces that were not explicitly switched off, speak in the mined voice."""
    from . import tenancy
    if not tenancy.current() or (tenancy.current() or {}).get("kind") == "owner":
        return True
    if tenancy.is_programme():
        return True
    t = tenancy.current() or {}
    if tenancy.programme_mark(t.get("id")) is False:
        return False
    try:
        row = tenancy.reg_exec("SELECT via FROM signups WHERE tid=? LIMIT 1", (t.get("id"),), one=True)
        if (row or {}).get("via") in ("community", "trial", "programme", "mbang"):
            return True
    except Exception:
        pass
    return False


def personality():
    from . import workers as _wk   # C5: a QA seed value saved into the personality (e.g. speaking_style) falls back to the default
    live = _programme_voice()
    saved = {}
    for k, v in (settings.get("personality", {}) or {}).items():
        if _wk.is_seed(v):
            continue
        if live and _stock_voice(k, v):
            continue
        saved[k] = v
    p = _defaults(); p.update(saved)
    from . import tenancy
    if not tenancy.is_neutral() and list(p.get("rules") or []) == list(_vs.RULES): p["rules"] = list(_vs.PROGRAMME_RULES)   # t217u: saved old caveat rules -> programme rules
    if _vs.no_refusal(p.get("no_answer_message") or "") != (p.get("no_answer_message") or "").strip():   # saved before the 03:11 order
        p["no_answer_message"] = _defaults()["no_answer_message"]
    return {**p, "limits": LIMITS, "style_note": _style_note()}


def thaw_frozen_voice(by="system"):
    """Idempotent: drop saved stock defaults so a later mined-voice edit is what members hear."""
    cur = dict(settings.get("personality", {}) or {})
    if not cur:
        return False
    nxt = {k: v for k, v in cur.items() if not _stock_voice(k, v)}
    if nxt == cur:
        return False
    settings.put("personality", nxt, by)
    return True

def owner_name(): return personality()["owner_display_name"] or _defaults()["owner_display_name"]
def member_owner_name():
    """The name a non-owner reads (v5 decision 1). A workspace's own business name is theirs and is shown; a name the brand rule
    forbids (the programme owner as a person, an outside name) is replaced by the product name."""
    from . import brand_rule
    n = owner_name()
    return n if brand_rule.ok(n) else brand_rule.BRAND

def set_personality(p, by):
    """Update only the fields the caller passed. Never snapshot the live defaults into settings (that froze the voice)."""
    from . import workers as _wk0
    cur = {k: v for k, v in (settings.get("personality", {}) or {}).items() if k in PERSONALITY_DEFAULTS and not _wk0.is_seed(v)}
    for k in PERSONALITY_DEFAULTS:
        if k not in p: continue
        v = p[k]
        if k in LIMITS:
            v = [scrub(str(x)).strip()[:600] for x in (v or []) if str(x).strip()]
            if len(v) > LIMITS[k]: raise ValueError(f"{k}: at most {LIMITS[k]}")
        elif k in ("owner_display_name", "assistant_name"):   # the owner's own brand name is allowed here; third-party names are not
            from .runtime import SOURCE_SCRUB; v = SOURCE_SCRUB.sub("[source author]", str(v or "")).strip()[:80]
        else: v = scrub(str(v or "")).strip()[:4000 if k == "instructions" else 300]
        from . import workers as _wk
        if _wk.is_seed(v):
            cur.pop(k, None)   # C5: QA seed text is never saved into the personality
            continue
        cur[k] = v
    if "owner_display_name" in p and not cur.get("owner_display_name"):
        cur["owner_display_name"] = _defaults()["owner_display_name"]
    settings.put("personality", cur, by); return personality()

def no_answer(out):
    """Apply the owner's no-answer message to a not-covered coach answer (rules-only; no AI)."""
    if (out or {}).get("covered") == "no" and not out.get("best_practice"): out["no_answer_message"] = personality()["no_answer_message"]
    return out

# ---------------- KB admin ----------------
def load_priority():
    index.PRIORITY.clear(); index.PRIORITY.update({k: float(v) for k, v in (settings.get("kb_priority", {}) or {}).items()})

def set_priority(corpus, mult, by):
    from . import source_names; corpus = source_names.resolve(corpus)   # J7: a neutral id from the screen maps back
    if corpus not in kb_sources.CORPORA and corpus not in ("course", "sops"): raise ValueError("unknown corpus")
    mult = max(0.5, min(1.5, float(mult))); p = dict(settings.get("kb_priority", {}) or {}); p[corpus] = mult
    settings.put("kb_priority", p, by); load_priority(); return p

SOURCE_LABEL = {"youtube": "public videos", "kajabi": "members' library", "notes": "notes and 1-1s", "youtube_transcript_site": "transcript site", "blog": "public articles",
                "podcast": "podcast", "web": "free public texts"}
def _label(cid, c):
    base = c.get("method_label") or cid
    if cid == "ref_ads_funnels_clips": return f"{base} (short clips)"
    return f"{base} ({SOURCE_LABEL.get(c.get('source'), c.get('source') or 'files')})"

def kb_overview():
    active = kb_sources.active_ids(); pr = settings.get("kb_priority", {}) or {}
    out = []
    for cid, c in kb_sources.CORPORA.items():
        man = kb_sources.read_manifest(cid)
        ok = [m for m in man.values()] if isinstance(man, dict) else man
        ok = [m for m in ok if m.get("status") == "ok"]
        live = active.get(cid, {}) if isinstance(active, dict) else {}
        out.append({"id": cid, "label": _label(cid, c), "author_internal": c.get("author"), "licence_status": c["licence_status"],
                    "third_party": kb_sources.is_third_party(c["licence_status"]), "enabled": kb_sources.enabled(c["licence_status"]),
                    "source": c.get("source"), "ingested": len(ok), "live": len(live), "words": sum(int(m.get("words") or 0) for m in ok),
                    "weight": index.CORPUS_WEIGHT.get(cid, 1.0), "priority": pr.get(cid, 1.0)})
    for base in ("course", "sops"):
        out.append({"id": base, "label": {"course": "Course transcripts", "sops": "SOP library"}[base], "licence_status": "owner", "third_party": False, "enabled": True,
                    "source": "files", "ingested": None, "live": None, "weight": index.CORPUS_WEIGHT.get(base, 1.0), "priority": pr.get(base, 1.0)})
    return out

def kb_docs(corpus, q="", limit=100):
    from . import source_names; corpus = source_names.resolve(corpus)   # J7: a neutral id from the screen maps back
    if corpus not in kb_sources.CORPORA: raise ValueError("unknown corpus")
    man = kb_sources.read_manifest(corpus); rows = list(man.values()) if isinstance(man, dict) else man
    rows = [m for m in rows if not q or q.lower() in (m.get("title") or "").lower()]
    return [{k: m.get(k) for k in ("id", "title", "doc_type", "status", "words", "licence_status", "ingested", "url")} for m in rows[-limit:][::-1]]

def add_owner_doc(title, text, by):
    """Owner adds a note/SOP from the console -> owner_notes corpus. Goes live at the next KB build (promotion), like every ingest."""
    title, text = scrub(title or "").strip()[:150], scrub(text or "").strip()
    if len(text.split()) < 30: raise ValueError("add at least 30 words")
    d = Path(config.KB_DIR) / "owner_notes"; d.mkdir(parents=True, exist_ok=True)
    did = "console-" + time.strftime("%Y%m%d%H%M%S") + "-" + secrets.token_hex(2)
    (d / f"{did}.txt").write_text(text + "\n", encoding="utf-8")
    rec = dict(id=did, title=title or "Owner note", doc_type="owner_note", source="console", author="MBang", licence_status="owner", status="ok",
               file=f"{did}.txt", words=len(text.split()), ingested=time.strftime("%Y-%m-%dT%H:%M:%S"), added_by=by)
    with open(d / "manifest.jsonl", "a") as f: f.write(json.dumps(rec) + "\n")
    db.audit(by, "kb_doc_added", f"kb:owner_notes/{did}", title); return {**rec, "live": "at the next KB build (scripts/kb_build.py promotes it)"}

# ---------------- Recent queries ----------------
def recent_queries(limit=100):
    from .translate import query_text
    rows = db.q("SELECT id, input, output, started, status, subject FROM runs WHERE agent='coach' ORDER BY id DESC LIMIT ?", (limit,))
    out = []
    for r in rows:
        i = json.loads(r["input"] or "{}"); o = json.loads(r["output"] or "{}") if r["output"] else {}
        out.append({"run_id": r["id"], "question": query_text(scrub(i.get("question") or ""))[:300], "covered": o.get("covered"), "at": r["started"],
                    "channel": i.get("channel") or "web", "replayed": bool(o.get("replayed")), "citations": len(o.get("citations") or [])})
    unanswered = [q for q in out if q["covered"] in ("no", "weak")]
    return {"queries": out, "unanswered": unanswered, "kb_gaps_note": "Unanswered questions are the to-do list for new KB material (add it under Knowledge base)."}

# ---------------- Members + mock payments ----------------
def _secret():
    s = settings.get("mock_payment_secret")
    if not s: s = "mockwh_" + secrets.token_hex(16); settings.put("mock_payment_secret", s, "system")
    return s

def sign(body: bytes): return hmac.new(_secret().encode(), body, hashlib.sha256).hexdigest()

PRODUCTS = {"prod_mock_coaching": "Coaching programme (MOCK product)", "prod_mock_ai": "MBang AI access (MOCK product)"}
def _real():
    from . import live_ops
    return live_ops.real()

def verify_stripe(body: bytes, header: str, secret: str, tolerance=300, now=None):
    """Stripe-Signature check: 't=<ts>,v1=<hex>' over '<ts>.<body>' with the endpoint's whsec_ secret; 5-minute tolerance."""
    parts = dict(x.split("=", 1) for x in (header or "").split(",") if "=" in x)
    try: ts = int(parts.get("t", ""))
    except ValueError: raise PermissionError("bad signature")
    if abs((now or time.time()) - ts) > tolerance: raise PermissionError("signature too old")
    want = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    sigs = [v for k, v in (x.split("=", 1) for x in header.split(",") if "=" in x) if k == "v1"]
    if not any(hmac.compare_digest(want, v) for v in sigs): raise PermissionError("bad signature")

def payment_webhook(body: bytes, signature: str, stripe_signature: str = ""):
    """Pitch demo: Stripe-shaped MOCK webhook signed with the local mock secret. Real owner: real Stripe events only, verified with
    the webhook signing secret from the connection vault (needs Stripe account owner/admin login until it is set)."""
    real = _real()
    if real:
        from . import connections, connectors
        sec = connections.get("stripe", "webhook_secret")
        if not sec: raise connectors.NeedsLogin(connections.needs("stripe"))
        verify_stripe(body, stripe_signature, sec)
    elif not signature or not hmac.compare_digest(sign(body), signature): raise PermissionError("bad signature")
    ev = json.loads(body); typ = ev.get("type"); obj = (ev.get("data") or {}).get("object") or {}
    from . import credits          # credits billing (credits.py): top-ups, subscription cycle/tier, pack refunds; workspace-scoped
    cres = credits.on_stripe_event(ev)
    if cres is not None:
        db.audit("payments" if real else "payments_mock", "credits_event", typ, json.dumps(cres, default=str)[:200]); return cres
    email = (obj.get("customer_email") or obj.get("email") or (obj.get("customer_details") or {}).get("email") or (obj.get("billing_details") or {}).get("email") or obj.get("receipt_email") or "").strip().lower(); name = scrub(obj.get("customer_name") or email.split("@")[0] or "Member")
    if not email: raise ValueError("event has no customer email")
    db.x("CREATE TABLE IF NOT EXISTS payment_events(id INTEGER PRIMARY KEY, event_id TEXT UNIQUE, type TEXT, email TEXT, product TEXT, amount INTEGER, created REAL, result TEXT)")
    if db.q("SELECT id FROM payment_events WHERE event_id=?", (ev.get("id"),), one=True): return {"duplicate": True}
    res = {}
    if typ == "checkout.session.completed":
        u = db.q("SELECT * FROM users WHERE username=?", (email,), one=True)
        if u: res = {"member": email, "already": True}
        else:
            sid = db.x("INSERT INTO students(name,email,niche,offer,joined,stage,goal,demo,profile) VALUES(?,?,?,?,date('now'),'onboarding',?,?,?)",
                       (name if real or "(DEMO)" in name else f"{name} (DEMO)", email, obj.get("niche", ""), "", "", int(not real), json.dumps({"source": "stripe" if real else "mock payment"})))
            code = secrets.token_urlsafe(9)
            auth.create_user(email, "student", name, pw=code, student_id=sid, demo=not real)
            from .runtime import launch
            from .agents import onboarding
            launch(onboarding.run, {"student_id": sid, "name": name, "email": email, "niche": obj.get("niche", ""), "goal": "", "demo": int(not real)})
            from . import db as _d
            _d.enqueue(None, "members", "welcome", "email (draft)", email, "Your access", f"Hi {name.split()[0]},\n\nYou're in. Sign in at the app with this email and your one-time code: {code}\n\n{owner_name()}",
                       {"invite": True, "prospect_facing": False}, not real)
            res = {"member": email, "student_id": sid, "onboarding": "started", "welcome": "drafted (not sent)"}
    elif typ == "charge.refunded" and obj.get("refunded") is False:
        # Partial refund (Stripe sets refunded=true only when the whole charge is refunded): the member keeps access; the owner decides.
        res = {"member": email, "partial_refund": int(obj.get("amount_refunded") or 0), "access": "kept"}
    elif typ in ("customer.subscription.deleted", "charge.refunded"):
        u = db.q("SELECT id FROM users WHERE username=?", (email,), one=True)
        if u:
            db.x("DELETE FROM sessions WHERE user_id=?", (u["id"],)); db.x("UPDATE users SET role='student', pw='disabled$x' WHERE id=?", (u["id"],))
            db.x("UPDATE students SET stage='cancelled' WHERE email=?", (email,)); res = {"member": email, "access": "revoked"}
        else: res = {"member": email, "unknown": True}
    else: res = {"ignored": typ}
    db.x("INSERT INTO payment_events(event_id,type,email,product,amount,created,result) VALUES(?,?,?,?,?,?,?)",
         (ev.get("id"), typ, email, obj.get("product"), obj.get("amount_total"), time.time(), json.dumps(res)))
    db.audit("payments" if real else "payments_mock", f"payment_{typ}", "member", json.dumps({k: v for k, v in res.items() if k != "member"})[:200]); return res

def simulate_payment(email, name, typ="checkout.session.completed", product="prod_mock_coaching"):
    if _real(): raise PermissionError("Pitch demo only. Real members arrive from Stripe once the webhook secret is saved (needs Stripe account owner/admin login).")
    body = json.dumps({"id": "evt_mock_" + secrets.token_hex(6), "type": typ, "livemode": False,
                       "data": {"object": {"customer_email": email, "customer_name": name, "product": product, "amount_total": 300000}}}).encode()
    return payment_webhook(body, sign(body))

def members():
    db.x("CREATE TABLE IF NOT EXISTS payment_events(id INTEGER PRIMARY KEY, event_id TEXT UNIQUE, type TEXT, email TEXT, product TEXT, amount INTEGER, created REAL, result TEXT)")
    rows = db.q("SELECT u.username, u.display, u.role, u.student_id, u.pw LIKE 'disabled$%' AS revoked, s.stage, s.joined FROM users u LEFT JOIN students s ON s.id=u.student_id WHERE u.role='student' ORDER BY u.id DESC LIMIT 500")
    ev = db.q("SELECT * FROM payment_events ORDER BY id DESC LIMIT 50")
    return {"members": rows, "payments": ev, "mode": "MOCK payments only (no Stripe/Whop account connected): needs credentials + approval",
            "invites_csv_note": "CSV invite: POST rows to /api/owner/members/invite; each becomes a drafted invite (not sent)."}

def invite(rows, by):
    out = []
    for r in rows[:500]:
        email = (r.get("email") or "").strip().lower()
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email): out.append({"email": email, "error": "bad email"}); continue
        code = secrets.token_urlsafe(6).upper()
        db.enqueue(None, "members", "invite", "email (draft)", email, "Invitation", f"Hi {(r.get('name') or 'there').split()[0]},\n\nYou've been invited to your AI coach. Your invite code: {code}\n\n{owner_name()}",
                   {"invite": True, "code_hash": hashlib.sha256(code.encode()).hexdigest(), "prospect_facing": False}, True)
        out.append({"email": email, "invite": "drafted (not sent)"})
    db.audit(by, "members_invited", "members", f"{len(out)} rows"); return out

# ---------------- Engagement alerts ----------------
def engagement_alerts(days_quiet=None):
    days_quiet = int(days_quiet or settings.get("risk_checkin_days", 10)); now = time.time(); out = []
    for s in db.q("SELECT id, name, last_checkin, stage FROM students WHERE stage IS NULL OR stage!='cancelled' ORDER BY id LIMIT 3000"):
        u = db.q("SELECT username FROM users WHERE student_id=?", (s["id"],), one=True)
        last_app = None
        if u:
            r = db.q("SELECT MAX(updated) t FROM threads WHERE username=?", (u["username"],), one=True); last_app = r and r["t"]
            m = db.q("SELECT MAX(created) t FROM channel_messages WHERE username=? AND direction='in'", (u["username"],), one=True)
            if m and m["t"]: last_app = max(last_app or 0, m["t"])
        try: ck_days = (now - time.mktime(time.strptime(s["last_checkin"], "%Y-%m-%d"))) / 86400 if s["last_checkin"] else None
        except (ValueError, TypeError): ck_days = None
        ck = db.q("SELECT outreach, calls_booked, calls_shown FROM checkins WHERE student_id=? ORDER BY id DESC LIMIT 1", (s["id"],), one=True)
        score, why = 0, []
        if ck_days is None or ck_days > days_quiet: score += 40; why.append("no check-in in %s days" % (int(ck_days) if ck_days else "any"))
        if last_app is None or (now - last_app) / 86400 > 7: score += 20; why.append("not used the coach in 7+ days")
        if ck and (ck["outreach"] or 0) < int(settings.get("risk_min_outreach", 50)): score += 25; why.append(f"outreach {ck['outreach']} last week")
        if ck and ck["calls_booked"] and (ck["calls_shown"] or 0) / ck["calls_booked"] < 0.5: score += 15; why.append("show rate under 50%")
        if score >= 40: out.append({"student_id": s["id"], "name": s["name"], "risk": min(score, 100), "why": why})
    out.sort(key=lambda a: -a["risk"])
    return {"alerts": out[:200], "count": len(out), "combines": "app engagement + business results in one risk score"}

def draft_digest(by):
    a = engagement_alerts(); top = a["alerts"][:15]
    body = f"Engagement digest ({a['count']} students flagged)\n\n" + "\n".join(f"- {x['name']}: risk {x['risk']} ({'; '.join(x['why'])})" for x in top)
    qid = db.enqueue(None, "console", "owner digest", "internal (not sent)", "owner", "Engagement digest", body, {"report": True, "prospect_facing": False}, True)
    db.audit(by, "digest_drafted", f"queue:{qid}"); return {"queue_id": qid, "count": a["count"]}
