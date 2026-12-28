"""Email sending + sequences. Providers: SendGrid (v3 mail/send), Gmail / Google Workspace (gmail.users.messages.send with an OAuth
refresh token) or plain SMTP (STARTTLS 587 / SSL 465). Every send is one-tap approved (or covered by the owner's standing permission);
a sequence is approved once for all its steps and recipients, then the scheduler sends each step when it is due.
Every email carries the AI disclosure, the sender's postal address and an unsubscribe line (+ List-Unsubscribe header).
Replies of 'unsubscribe' / anyone on the suppression list are skipped forever. Max 50 recipients per action, each sent individually."""
from .. import plurals as _pl
from .. import swallowed as _sw   # audit 596beae5 item 31: swallowed exceptions on outbound paths are logged
import base64, imaplib, json, re, smtplib, time, uuid
from email.message import EmailMessage
from email.utils import formataddr
from .. import connections, db, exec_hub as hub, settings

F = connections.F
SG = "https://api.sendgrid.com/v3/mail/send"
GM = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SMTP, SMTP_SSL = smtplib.SMTP, smtplib.SMTP_SSL          # patched in tests
IMAP = imaplib.IMAP4_SSL
UNSUB = re.compile(r"^\s*(?:unsubscribe|stop|remove me|take me off|opt[- ]?out|no more emails)\b", re.I | re.M)
BOUNCE_FROM = re.compile(r"mailer-daemon|postmaster", re.I)
CHECK_EVERY = 3600
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", re.I)
SPAMMY = re.compile(r"\b(?:guarantee\w*|get rich|risk[- ]free|only \d+ (?:spots|places) left|act now|100% free)\b", re.I)
MAX_TO = 50

def _prov(c): return (c.get("provider") or "sendgrid").strip().lower()

def _t_email(c):
    p = _prov(c); h = hub.Http("email_send", "live")
    if p == "sendgrid":
        if not c.get("sendgrid_api_key"): return False, "add the SendGrid API key"
        j = h.req("GET", "https://api.sendgrid.com/v3/scopes", headers={"Authorization": f"Bearer {c['sendgrid_api_key']}"})
        scopes = j.get("scopes") if isinstance(j, dict) else None
        if not isinstance(scopes, list) or "mail.send" not in scopes:
            return False, "SendGrid did not confirm mail.send permission."
        return True, "SendGrid confirmed mail.send permission."
    if p == "gmail":
        # t943u: gmail.send can't call users.getProfile (that needs a read scope). Check the token with the OpenID userinfo the connect
        # flow already asks for (openid email); a hand-made gmail.send-only token just proves it refreshes.
        hd = _gmail_headers(h, c)
        try: who = (h.req("GET", "https://openidconnect.googleapis.com/v1/userinfo", headers=hd) or {}).get("email", "")
        except hub.ExError: who = ""
        if not who: return True, "Gmail sending token works"
        return (who.lower() == (c.get("from_email") or "").lower(), f"signed in as {who}")
    if p == "smtp":
        s = _smtp(c); s.quit(); return True, "SMTP login works"
    return False, "provider must be sendgrid, gmail or smtp"

connections.CONN.setdefault("email_send", dict(
    label="Email sending (one-offs + sequences)", rows=[], login="Your email provider admin (SendGrid, Google Workspace or your SMTP host)",
    how="Pick a provider. SendGrid: an API key with Mail Send. Gmail/Workspace: Google Cloud OAuth client with the gmail.send scope and a refresh "
        "token for the sending mailbox. SMTP: host, port, username and app password. The from address must be verified with the provider "
        "(SPF/DKIM set up). A postal address is required in every marketing email. Every send still waits for your tap.",
    fields=[F("provider", "Provider: sendgrid, gmail or smtp", False), F("from_email", "From address", False), F("from_name", "From name", False),
            F("postal_address", "Postal address for the footer", False),
            F("sendgrid_api_key", "SendGrid API key", True, False), F("client_id", "Google OAuth client id", False, False),
            F("client_secret", "Google OAuth client secret", True, False), F("refresh_token", "Gmail refresh token (gmail.send)", True, False),
            F("smtp_host", "SMTP host", False, False), F("smtp_port", "SMTP port (587 or 465)", False, False), F("smtp_user", "SMTP username", False, False),
            F("smtp_password", "SMTP password / app password", True, False),
            F("imap_host", "IMAP host (SMTP only: to catch unsubscribes and bounces)", False, False)],
    test=_t_email))

def _gmail_headers(h, c):
    t = h.req("POST", TOKEN_URL, data={"grant_type": "refresh_token", "client_id": c.get("client_id"), "client_secret": c.get("client_secret"), "refresh_token": c.get("refresh_token")})
    if h.mode == "live" and (not isinstance(t, dict) or not str(t.get("access_token") or "").strip()):
        raise hub.ExError("Google did not confirm Gmail access.", "Reconnect Gmail.", "auth")
    return {"Authorization": f"Bearer {t.get('access_token')}", "Content-Type": "application/json"}

def _smtp(c):
    port = int(c.get("smtp_port") or 587)
    try:
        from .. import connections as _conn
        host = _conn.guard_host(c.get("smtp_host"), port, _conn.SMTP_PORTS)
    except ValueError as e: raise hub.ExError(str(e), "Check the SMTP host and port on the Email card (587 STARTTLS or 465 SSL).", "validation")
    try:
        s = SMTP_SSL(host, port, timeout=30) if port == 465 else SMTP(host, port, timeout=30)
        if port != 465: s.starttls()
        s.login(c.get("smtp_user") or c.get("from_email"), c.get("smtp_password") or "")
        return s
    except smtplib.SMTPAuthenticationError: raise hub.ExError("The SMTP server rejected the username/password.", "Use an app password and paste it on the Email card.", "auth")
    except (OSError, smtplib.SMTPException) as e: raise hub.ExError(f"Couldn't reach the SMTP server ({type(e).__name__}).", "Check host and port (587 STARTTLS or 465 SSL).", "network", retry=True)

def suppressed():
    return set(settings.get("ex_email_suppress") or [])

def _https_unsub(c, to):
    """t943u: Gmail sends carry the https one-click unsubscribe link (the same /api/public/unsubscribe page platform mail uses): MBang AI asks
    Gmail only for gmail.send, so it can't read 'unsubscribe' replies. The link records the opt-out in this workspace's do-not-email list."""
    if not to or c.get("provider") != "gmail": return ""
    try:
        from .. import member_sender as MS
        u = MS.unsub_url(to)
        return u if u.startswith("https://") else ""
    except Exception as e:
        _sw.note("email_send.unsub_url", e); return ""

def footer(c, p, to=None):
    name = c.get("from_name") or p.get("from_name") or "the sender"
    addr = c.get("postal_address") or p.get("postal_address") or "[postal address: add it on the Email card]"
    u = _https_unsub(c, to)
    return (f"\n\n--\nWritten with an AI assistant and sent on behalf of {name}.\n{addr}\n" +
            (f"Don't want these emails? Unsubscribe: {u}" if u else "Don't want these emails? Reply 'unsubscribe' and you won't hear from us again."))

def validate(p, steps=None):
    errs = []; to = p.get("to") or []
    if not to: errs.append("Add at least one recipient.")
    bad = [x for x in to if not EMAIL.match(x)]
    if bad: errs.append(f"Not valid email addresses: {', '.join(bad[:3])}.")
    if len(to) > MAX_TO: errs.append(f"At most {MAX_TO} recipients per send.")
    for s in steps or [p]:
        if not str(s.get("subject", "")).strip(): errs.append("Every email needs a subject."); break
        if not str(s.get("body", "")).strip(): errs.append("Every email needs a body."); break
        if SPAMMY.search(s.get("subject", "") + " " + s.get("body", "")): errs.append("Remove guarantees, 'risk-free', scarcity or 'act now' wording."); break
    return errs

def send_one(h, c, mode, to, subject, body):
    """One recipient, one message. Returns the PROVIDER's own message id when it gave one (SendGrid: X-Message-Id header; Gmail: the
    message resource id), None when it didn't (SMTP's 250 OK carries no id we can read; a SendGrid 202 without the header). Never an
    invented id. In practice mode the simulator's id keeps the practice_ prefix so it can't be mistaken for a receipt."""
    frm = c.get("from_email") or "you@practice.example"; name = c.get("from_name") or ""
    unsub = f"<mailto:{frm}?subject=unsubscribe>"
    prov = _prov(c) if mode == "live" else "sendgrid"
    if prov == "sendgrid":
        hd = {"Authorization": f"Bearer {c.get('sendgrid_api_key')}", "Content-Type": "application/json"} if mode == "live" else {}
        h.req("POST", SG, headers=hd, json_body={"personalizations": [{"to": [{"email": to}]}], "from": {"email": frm, **({"name": name} if name else {})},
              "reply_to": {"email": frm}, "subject": subject, "content": [{"type": "text/plain", "value": body}], "headers": {"List-Unsubscribe": unsub}})
        if mode != "live": return hub.fake_id("sg")
        mid = h.header("X-Message-Id")
        return str(mid).strip() or None if mid else None
    m = EmailMessage(); m["From"] = formataddr((name, frm)) if name else frm; m["To"] = to; m["Subject"] = subject
    hu = _https_unsub(c, to) if prov == "gmail" else ""
    if hu: m["List-Unsubscribe"] = f"<{hu}>, {unsub}"; m["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    else: m["List-Unsubscribe"] = unsub
    m.set_content(body)
    if prov == "gmail":
        j = h.req("POST", GM, headers=_gmail_headers(h, c), json_body={"raw": base64.urlsafe_b64encode(m.as_bytes()).decode()})
        return (j or {}).get("id") or None
    h.calls.append({"method": "SMTP", "url": f"smtp://{c.get('smtp_host')}:{c.get('smtp_port') or 587}"})
    s = _smtp(c)
    try: s.send_message(m)
    except smtplib.SMTPRecipientsRefused: raise hub.ExError(f"The SMTP server refused {to}.", "Check the address.", "provider")
    finally:
        try: s.quit()
        except Exception: _sw.note("areas.email_send.send_one")
    return None   # SMTP accepted it (250) but hands back no message id: receipt "none", not a made-up one

def _receipt(mid):
    if not mid: return "none"
    return "practice" if str(mid).startswith("practice_") else "provider"

def _send_batch(h, p, ctx, subject, body):
    c = ctx["conn"]; sup = suppressed(); sent, skipped = [], []
    for to in p["to"]:
        if to.lower() in sup: skipped.append(to); continue
        mid = send_one(h, c, ctx["mode"], to, subject, body + footer(c, p, to))
        sent.append({"to": to, "id": mid, "receipt": _receipt(mid)})
    return sent, skipped

def _receipts(sent):
    """'provider' when every send came back with the provider's own id, 'practice' on the simulator, else 'none' (accepted, no id to show)."""
    kinds = {s["receipt"] for s in sent}
    if not kinds: return "none"
    if kinds == {"provider"}: return "provider"
    if kinds == {"practice"}: return "practice"
    return "none"

def run_send(h, p, ctx):
    errs = validate(p)
    if errs: raise hub.ExError(" ".join(errs), "Fix it and ask again.", "invalid")
    sent, skipped = _send_batch(h, p, ctx, p["subject"], p["body"])
    return {"sent": len(sent), "skipped_unsubscribed": len(skipped), "ids": [s["id"] for s in sent], "receipt": _receipts(sent), "receipts": sent}

def _seq_init():
    db.x("""CREATE TABLE IF NOT EXISTS ex_email_seq(id INTEGER PRIMARY KEY AUTOINCREMENT, xid TEXT, mode TEXT, recipient TEXT, step INTEGER, due REAL,
            subject TEXT, body TEXT, status TEXT, payload TEXT, sent_at REAL, error TEXT)""")
    hub.add_columns("ex_email_seq", ("claimed_by TEXT", "claimed_at REAL", "cancelled INTEGER DEFAULT 0", "message_id TEXT", "receipt TEXT",
                                     "conn_gen INTEGER", "conn_account TEXT"))   # Package 41x46: the connection generation + account hash the sequence was approved on

def run_sequence(h, p, ctx):
    steps = p.get("steps") or []; errs = validate(p, steps) or ([] if steps else ["A sequence needs at least one email."])
    if errs: raise hub.ExError(" ".join(errs), "Fix it and ask again.", "invalid")
    first = steps[0]; sent, skipped = _send_batch(h, p, ctx, first["subject"], first["body"])
    _seq_init(); now = time.time(); queued = 0
    keep = {k: p.get(k) for k in ("from_name", "postal_address")}
    stamp = ctx.get("conn_stamp") or (hub.conn_stamp(hub.AREAS["email_send"]["conn"]) if ctx.get("mode") == "live" else {})
    for s in sent:
        for i, st in enumerate(steps[1:], 1):
            db.x("INSERT INTO ex_email_seq(xid, mode, recipient, step, due, subject, body, status, payload, conn_gen, conn_account) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                 (ctx["action"], ctx["mode"], s["to"], i, _due_for(s["to"], now + float(st.get("day", i * 2)) * 86400, st), st["subject"], st["body"], "queued", json.dumps(keep),
                  stamp.get("gen"), stamp.get("account"))); queued += 1
    return {"sent_now": len(sent), "skipped_unsubscribed": len(skipped), "queued_later": queued, "steps": len(steps)}

SKIP_HOOKS = []   # other modules may append fn(recipient_email) -> reason|None (e.g. "purchased", "booked"): checked before EVERY step
STEP_CHECKS = []  # Package 15 (lifecycle): fn(step_row) -> reason|None, re-checked at claim time for cancelled / purchased / opted-out / revoked state
DUE_HOOKS = []    # Package 15 (lifecycle): fn(recipient, due, step) -> due; moves a queued step into the recipient's own send window (quiet hours)

def _due_for(recipient, due, step=None):
    for fn in DUE_HOOKS:
        try: due = float(fn(recipient, due, step))
        except Exception: _sw.note("areas.email_send._due_for"); continue
    return due
STUCK_AFTER = 15 * 60

def _skip_reason(recipient):
    """Why a queued step must not go to this person right now: unsubscribed / bounced (suppression list), never-contact, or a hook's reason."""
    rl = recipient.lower()
    if rl in suppressed(): return "unsubscribed"
    try:
        from .. import action_safety as _AS
        if _AS.never_contact(recipient): return "never_contact"
    except Exception: _sw.note("areas.email_send._skip_reason")
    for fn in SKIP_HOOKS:
        try:
            why = fn(rl)
            if why: return str(why)[:40]
        except Exception: _sw.note("areas.email_send._skip_reason"); continue
    return None

def _step_check(row):
    """Package 15: lifecycle state re-checked for THIS step row at claim time (purchased / cancelled / revoked / preference)."""
    for fn in STEP_CHECKS:
        try:
            why = fn(row)
            if why: return str(why)[:40]
        except Exception: _sw.note("areas.email_send._step_check"); continue
    return None

def cancel_sequence(xid, by="owner", why="cancelled"):
    """Stop every not-yet-sent step of one approved sequence (owner cancelled it / the action was revoked). Returns how many stopped."""
    _seq_init()
    n = db.xn("UPDATE ex_email_seq SET cancelled=1, status=? WHERE xid=? AND status='queued'", (why, xid))
    db.audit(by, "email_seq_cancelled", xid, f"{n} queued steps"); return n

def stuck(now=None):
    """Steps claimed as 'sending' whose worker never finished (crash mid-send). Reported, never resent automatically: whether the
    provider got the first attempt is unknown, and a blind resend could email the person twice."""
    _seq_init(); now = now or time.time()
    return db.q("SELECT id, xid, recipient, step, claimed_by, claimed_at FROM ex_email_seq WHERE status='sending' AND claimed_at<? ORDER BY claimed_at", (now - STUCK_AFTER,))

def seq_stamp(r):
    """The {gen, account} a queued step was approved on ({} for rows queued before stamps existed: revocation/expiry still apply)."""
    if r.get("conn_gen") is None and not r.get("conn_account"): return {}
    return {"gen": int(r["conn_gen"]) if r.get("conn_gen") is not None else None, "account": r.get("conn_account")}

def tick(now):
    """Send due sequence steps (already approved). Each step is CLAIMED atomically (queued -> sending, one worker wins) before anything
    is sent, then re-checked: unsubscribed / never-contact / hook reasons / cancelled sequence / parent action closed / live switched off.
    A step that stays 'sending' (crash) is reported by stuck(), never resent on a timer."""
    _seq_init(); n = 0; me = f"{__import__('os').getpid()}:{__import__('threading').get_ident()}"
    for r in db.q("SELECT * FROM ex_email_seq WHERE status='queued' AND due<=? AND COALESCE(cancelled,0)=0 ORDER BY due LIMIT 200", (now,)):
        if db.xn("UPDATE ex_email_seq SET status='sending', claimed_by=?, claimed_at=? WHERE id=? AND status='queued'", (me, now, r["id"])) != 1:
            continue   # another tick/worker claimed it first
        why = _skip_reason(r["recipient"]) or _step_check(r)
        if why: db.x("UPDATE ex_email_seq SET status='skipped', error=? WHERE id=?", (why, r["id"])); continue
        if r.get("cancelled") or db.q("SELECT 1 FROM ex_email_seq WHERE id=? AND COALESCE(cancelled,0)=1", (r["id"],), one=True):
            db.x("UPDATE ex_email_seq SET status='cancelled' WHERE id=?", (r["id"],)); continue
        parent = db.q("SELECT status FROM ex_actions WHERE id=?", (r["xid"],), one=True) if r.get("xid") else None
        if parent and parent["status"] not in ("done",):   # the approved action was failed/expired/cancelled since: its later steps die with it
            db.x("UPDATE ex_email_seq SET status='stopped', error=? WHERE id=?", (f"action {parent['status']}", r["id"])); continue
        if r["mode"] == "live" and hub.mode("email_send") != "live": db.x("UPDATE ex_email_seq SET status='stopped' WHERE id=?", (r["id"],)); continue
        stamp = seq_stamp(r)
        block = hub.conn_block(hub.AREAS["email_send"]["conn"], stamp or None, r["mode"])   # revoked / expired / reconnected / other account since approval
        if block:   # held with the reason; never sent and never re-bound to the new grant (a restarted worker lands here too)
            db.x("UPDATE ex_email_seq SET status='blocked', error=? WHERE id=? AND status='sending'", (block[:200], r["id"]))
            db.audit("exec_hub", "email_seq_blocked", "email_send", f"step {r['id']}: {block[:120]}"); continue
        try:
            h = hub.Http("email_send", r["mode"], bound=stamp); ctx = hub.ctx_for("email_send", r["mode"], stamp)
            mid = send_one(h, ctx["conn"], r["mode"], r["recipient"], r["subject"], r["body"] + footer(ctx["conn"], json.loads(r["payload"] or "{}"), r["recipient"]))
            db.x("UPDATE ex_email_seq SET status='sent', sent_at=?, message_id=?, receipt=? WHERE id=? AND status='sending'", (now, mid, _receipt(mid), r["id"])); n += 1
        except hub.ExError as e:
            if e.kind == "unknown": st = "unknown"           # the send may have gone out: held, never resent automatically
            elif e.retry: st = "queued"                     # provably never reached the provider (connect failure): the next tick may try again
            else: st = "failed"
            db.x("UPDATE ex_email_seq SET status=?, error=? WHERE id=? AND status='sending'", (st, e.kind, r["id"]))
    if n: db.audit("exec_hub", "email_seq_sent", "email_send", f"{n} step emails")
    st = stuck(now)
    if st: db.audit("exec_hub", "email_seq_stuck", "email_send", f"{_pl.n(len(st), 'step')} claimed but never finished; not resent: ids {[s['id'] for s in st][:20]}")
    return n

def _addrs(text): return {a.lower() for a in re.findall(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+", text or "")}

def _sent_to():
    _seq_init(); rows = db.q("SELECT DISTINCT lower(recipient) r FROM ex_email_seq")
    out = {r["r"] for r in rows}
    for a in db.q("SELECT payload FROM ex_actions WHERE area='email_send' AND op IN ('send','sequence') AND status='done'"):
        out |= {x.lower() for x in (json.loads(a["payload"] or "{}").get("to") or [])}
    return out

def _classify(frm, subject, body, known):
    """-> (email, why) or None. Unsubscribe replies from people we emailed; bounces name a recipient we emailed."""
    f = (_addrs(frm) or {""}).pop()
    if BOUNCE_FROM.search(frm or ""):
        hit = sorted(_addrs(body + " " + subject) & known)
        return (hit[0], "bounced") if hit else None
    if UNSUB.search(body or "") or UNSUB.search(subject or "") or re.search(r"\bunsubscribe\b", subject or "", re.I): return (f, "asked to unsubscribe") if f else None
    return None

def _gmail_can_read():
    """t941u: False when the Gmail grant came from our Connect button (gmail.send only since t941u) and has no read scope."""
    try:
        ident = connections.identity("email_send") or {}
        if not ident: return True   # a pasted refresh token (key form) carries whatever scopes the member consented to: try, as before
        got = " ".join(ident.get("scopes_granted") or ident.get("scopes_requested") or [])
        return any(x in got for x in ("gmail.metadata", "gmail.readonly", "gmail.modify"))
    except Exception: _sw.note("email_send.gmail_scope_check"); return False

def run_replies(h, p, ctx):
    c = ctx["conn"]; known = _sent_to(); found = []; skipped = ""
    prov = _prov(c) if ctx["mode"] == "live" else "sendgrid"
    if prov == "sendgrid":
        hd = {"Authorization": f"Bearer {c.get('sendgrid_api_key')}"} if ctx["mode"] == "live" else {}
        since = int(time.time() - 8 * 86400)
        for kind, why in (("bounces", "bounced"), ("unsubscribes", "unsubscribed"), ("spam_reports", "marked it as spam"), ("blocks", "blocked")):
            for r in h.req("GET", f"https://api.sendgrid.com/v3/suppression/{kind}", headers=hd, params={"start_time": since}) or []:
                if isinstance(r, dict) and r.get("email"): found.append((r["email"].lower(), why))
    elif prov == "gmail" and not _gmail_can_read():
        skipped = "Gmail: reply and unsubscribe scanning is off (MBang AI asks Gmail only for permission to send). Unsubscribe links in every email still work."
    elif prov == "gmail":
        hd = _gmail_headers(h, c)
        lst = h.req("GET", "https://gmail.googleapis.com/gmail/v1/users/me/messages", headers=hd,
                    params={"q": "newer_than:8d (unsubscribe OR stop OR \"remove me\" OR from:mailer-daemon OR from:postmaster)", "maxResults": 100})
        for m in (lst or {}).get("messages", []):
            j = h.req("GET", f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{m['id']}", headers=hd, params={"format": "metadata", "metadataHeaders": ["From", "Subject"]})
            hs = {x["name"].lower(): x["value"] for x in (j.get("payload") or {}).get("headers", [])}
            r = _classify(hs.get("from", ""), hs.get("subject", ""), j.get("snippet", ""), known)
            if r: found.append(r)
    elif prov == "smtp" and c.get("imap_host"):
        h.calls.append({"method": "IMAP", "url": f"imaps://{c['imap_host']}:993"})
        try:
            im = IMAP(c["imap_host"], 993); im.login(c.get("smtp_user") or c.get("from_email"), c.get("smtp_password") or ""); im.select("INBOX", readonly=True)
            _, ids = im.search(None, "SINCE", time.strftime("%d-%b-%Y", time.gmtime(time.time() - 8 * 86400)))
            import email as _em
            for i in (ids[0].split() if ids and ids[0] else [])[-300:]:
                _, d = im.fetch(i, "(BODY.PEEK[])"); msg = _em.message_from_bytes(d[0][1])
                part = msg.get_body(("plain",)) if hasattr(msg, "get_body") else None
                body = (part.get_content() if part else msg.get_payload(decode=True) or b"")
                body = body.decode(errors="ignore") if isinstance(body, bytes) else str(body)
                r = _classify(msg.get("From", ""), msg.get("Subject", ""), body[:4000], known)
                if r: found.append(r)
            im.logout()
        except imaplib.IMAP4.error: raise hub.ExError("The IMAP server rejected the login.", "IMAP uses the same username/app password as SMTP; check them.", "auth")
        except OSError as e: raise hub.ExError(f"Couldn't reach the IMAP server ({type(e).__name__}).", "Check the IMAP host (port 993).", "network", retry=True)
    sup = suppressed(); new = {}
    for e, why in found:
        if e and e not in sup and e not in new: new[e] = why
    if new: run_suppress(h, {"emails": list(new)}, ctx)
    settings.put("ex_email_last_check", time.time(), "exec_hub")
    return {"added": [{"email": e, "why": w} for e, w in new.items()], "checked": prov, **({"note": skipped} if skipped else {})}

def replies_tick(now):
    if hub.mode("email_send") != "live" or now - float(settings.get("ex_email_last_check") or 0) < CHECK_EVERY: return 0
    a = hub.propose("email_send", "replies", {}, {"role": "owner", "username": "scheduler"})
    return len((a.get("result") or {}).get("added") or [])

def run_suppress(h, p, ctx):
    cur = suppressed() | {x.strip().lower() for x in p.get("emails", []) if EMAIL.match(x.strip())}
    settings.put("ex_email_suppress", sorted(cur), "exec_hub"); _seq_init()
    for x in p.get("emails", []): db.x("UPDATE ex_email_seq SET status='skipped' WHERE status='queued' AND lower(recipient)=?", (x.strip().lower(),))
    return {"suppressed": len(cur)}

def practice(method, url, body):
    if url == TOKEN_URL: return {"access_token": "practice"}
    if "/suppression/" in url: return [{"email": "demo-unsub@example.com", "created": int(time.time())}] if url.endswith("unsubscribes") else []
    if url == GM: return {"id": f"gm-{uuid.uuid4().hex[:10]}", "labelIds": ["SENT"]}
    return {}

hub.area("email_send", "Email", "email_send", {
    "send": {"gate": "send", "run": run_send, "no_verify": "Email has no read-back: the mail service accepts each message and gives nothing that can be looked up afterwards. Bounces and replies are picked up later.", "describe": lambda p: f"Send '{p.get('subject')}' to {_pl.n(len(p.get('to', [])), 'recipient')}, one by one",
             "card_note": lambda p: "Under the body each email also carries the AI disclosure, your postal address and the unsubscribe line."},   # S2: the card says what is added
    "sequence": {"gate": "send", "run": run_sequence, "no_verify": "Email has no read-back: the mail service accepts each message and gives nothing that can be looked up afterwards. Bounces and replies are picked up later.", 
                 "describe": lambda p: f"Start a {len(p.get('steps', []))}-email sequence for {_pl.n(len(p.get('to', [])), 'recipient')} (first now, the rest over {max([float(s.get('day', 0)) for s in p.get('steps', [])] or [0]):g} days)"},
    "replies": {"gate": None, "run": run_replies, "describe": lambda p: "Check for unsubscribe replies and bounces; add them to the do-not-email list"},
    "suppress": {"gate": None, "run": run_suppress, "describe": lambda p: f"Never email {', '.join(p.get('emails', [])[:3])} again"},
}, practice, live_note="SendGrid, Gmail and SMTP have no send sandbox: practice mode sends nothing. Test live with your own address first.", test=_t_email)
for _f in (tick, replies_tick):
    if _f not in hub.TICKS: hub.TICKS.append(_f)

# ------------------------------------------------------------------ d1 / GA-01: transport "platform" (member_sender.py decides when)
# Mail on the member's behalf through the platform's own mail account: From "<Member> via MBang AI" <OPERATOR_PLATFORM_SENDER>, Reply-To
# the member's verified address (or From their own verified domain). OFF unless member_sender.platform_on() (box-only master switch +
# owner console switch + the server key). The hidden exec_hub area "platform_send" keeps every send behind the owner's tap.
PLATFORM_TRANSPORT = None   # tests: fn(msg dict) -> message id. Never a real network send in tests.

def platform_footer(env, transactional=False):
    """AI disclosure, the member's postal address and the unsubscribe link, on every platform mail (account mail: disclosure only)."""
    from .. import member_sender as MS
    if transactional or not env:
        return f"\n\n--\nSent by {MS.BRAND}, an AI assistant platform. This is an account email about your own workspace, not marketing."
    return (f"\n\n--\nWritten with an AI assistant and sent on behalf of {env['name']} by {MS.BRAND}.\n{env['postal']}\n"
            f"Don't want these emails? Unsubscribe: {env['unsub']}")

def platform_deliver(h, to, subject, text, env):
    """One message through the platform transport. Returns the provider's own message id or None (never an invented one)."""
    import os
    from .. import member_sender as MS
    hdrs = {} if env.get("transactional") else {"List-Unsubscribe": f"<{env['unsub']}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}
    msg = {"to": to, "from": {"email": env["from_email"], "name": env["from_name"]}, "reply_to": env.get("reply_to"), "subject": subject,
           "text": text, "headers": hdrs, "route": env.get("route") or "platform"}
    if PLATFORM_TRANSPORT is not None:
        h.calls.append({"method": "POST", "url": "platform-transport"})
        mid = PLATFORM_TRANSPORT(msg)
        return str(mid) if mid else None
    if h.mode != "live": raise hub.ExError("Platform sending has no practice mode, so nothing was sent.", "Switch it on to send for real.", "gate")
    key = (os.environ.get(MS.KEY_ENV) or "").strip()
    if not key: raise hub.ExError(MS.NOT_SET_UP_MSG, "It's being set up; nothing was sent.", "setup")
    body = {"personalizations": [{"to": [{"email": to}]}], "from": msg["from"], "subject": subject, "content": [{"type": "text/plain", "value": text}],
            "tracking_settings": {"click_tracking": {"enable": False, "enable_text": False}, "open_tracking": {"enable": False}}}
    if hdrs: body["headers"] = hdrs
    if env.get("reply_to"): body["reply_to"] = {"email": env["reply_to"]}
    h.req("POST", SG, headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"}, json_body=body)
    mid = h.header("X-Message-Id")
    return (str(mid).strip() or None) if mid else None

def _sentence(t): t = str(t or "").strip(); return (t[:1].upper() + t[1:]).rstrip(".") + "."

def run_platform_send(h, p, ctx):
    """The approved platform send. Every guard is checked again here, at the moment it would go out."""
    from .. import member_sender as MS
    to = str((p.get("to") or [""])[0]).strip().lower()
    errs = validate({"to": [to], "subject": p.get("subject"), "body": p.get("body")})
    if errs: raise hub.ExError(" ".join(errs), "Fix it and ask again.", "invalid")
    c = MS.choose()
    if c["route"] == "inbox":
        raise hub.ExError("Your own email is connected now, so this wasn't sent from MBang AI.", "Approve it again to send it from your own email.", "gate")
    if c["route"] not in ("domain", "platform"): raise hub.ExError(_sentence(c["message"]), "Nothing was sent.", "gate")
    if MS.suppressed(to): return {"sent": 0, "skipped_unsubscribed": 1, "ids": [], "receipt": "none", "receipts": [], "route": c["route"]}
    if p.get("marketing") and not MS.has_consent_record(to):
        raise hub.ExError(f"There's no recorded consent from {to} to get marketing email, so nothing was sent.", "Record their opt-in first.", "consent")
    cb = MS.cap_block(to)
    if cb: raise hub.ExError(_sentence(cb), "Nothing was sent.", "cap", 429)
    env = {**MS.envelope(c["route"]), "unsub": MS.unsub_url(to)}
    mid = platform_deliver(h, to, str(p["subject"]), str(p["body"]) + platform_footer(env), env)
    MS.log_send(to, c["route"], mid, ctx.get("action"))
    return {"sent": 1, "skipped_unsubscribed": 0, "ids": [mid], "receipt": _receipt(mid), "receipts": [{"to": to, "id": mid, "receipt": _receipt(mid)}],
            "route": c["route"]}

def _platform_mode():
    from .. import member_sender as MS
    return MS.area_mode()

hub.area("platform_send", "Email sent for you", "email_send", {
    "send": {"gate": "send", "run": run_platform_send, "no_verify": "Email has no read-back: the mail service accepts each message and gives nothing that can be looked up afterwards. Bounces and replies are picked up later.", "describe": lambda p: f"Send '{p.get('subject')}' to {', '.join((p.get('to') or [])[:1])} on your behalf"},
}, lambda method, url, body: {}, live_note="Sent from the platform on your behalf; replies go to your verified address. Every send waits for your tap.",
    mode_fn=_platform_mode, hidden=True)

# ------------------------------------------------------------------ chat
def _email_memory_lines(facts):
    """Use the offer facts resolved for this request, never the raw memory log."""
    return {field: facts[key] for field, key in (
        ("audience", "niche"), ("price", "price"), ("promise", "promise")
    ) if facts.get(key)}


def chat(X):
    R_SEND = re.compile(r"\b(?:send|email)\b[^.?!\n]{0,60}\b[^@\s]+@[^@\s]+\.[a-z]{2,}", re.I)
    R_SEQ = re.compile(r"\b(?:start|send|run|launch|set up)\b[^.?!\n]{0,30}\b(?:email )?(?:sequence|follow[- ]?up emails|drip)\b", re.I)
    R_SEQW = re.compile(r"\b(?:write|draft|create|make|build|give me)\b[^.?!\n]{0,40}\b(?:e-?mail|nurture|follow[- ]?up|welcome)\s+(?:e-?mail\s+)?(?:sequence|series|drip)\b"
                        r"|\b[2-7][- ](?:part\s+|step\s+)?e-?mails?\s+(?:nurture\s+|follow[- ]?up\s+|welcome\s+)?(?:sequence|series)\b", re.I)
    R_UNSUB = re.compile(r"\b(?:unsubscribe|stop emailing|don'?t email|never email)\b[^.?!\n]{0,40}@", re.I)

    def _draft(user, text, n=1):
        from ..intent_gate import draft_only_request
        text = draft_only_request(text or "")
        direct = re.search(r"@\S+\s+(?:and\s+)?(ask (?:if|whether)|saying|that|say|to say)\s+(.+)", text or "", re.I | re.S)
        if direct and n == 1:
            body = direct[2].strip()
            if direct[1].lower().startswith("ask"):
                body = "Could you confirm whether " + body.rstrip("?.") + "?"
            return [{"subject": direct[2].splitlines()[0][:100], "body": body, "day": 0}]
        if n == 1 and re.fullmatch(r"(?i)\s*(?:please )?(?:send (?:an? )?)?e-?mail (?:to )?\S+@\S+\s*", text):
            return []
        p = X._profile(user); biz = (p.get("business_name") or "")[:60]; offer = (p.get("offer") or "")[:160]; extra = {}
        try:   # t214: the profile row is often empty for a new member; use what they told us (Get started answers, memory, tenant name)
            from ..roles import core as _c; f = _c.facts(user["username"], text)
            biz = biz or (f.get("business") or "")[:60]; offer = offer or ("" if f["offer"] == "your programme" else f["offer"][:160])
            extra = _email_memory_lines(f)
        except Exception: _sw.note("areas.email_send._draft")
        if not biz:
            try: from .. import tenancy as _tn; biz = str((_tn.current() or {}).get("name") or "")[:60]
            except Exception: _sw.note("areas.email_send._draft")
        biz = biz or "our team"; offer = offer or p.get("niche") or "what we do"
        brief = re.search(r"\bfor (?:a |an )?([£$€][\d,.]+[^\n!?]{0,80}?) for (?:fictional )?(?:client )?([\w &'-]+)", text, re.I)
        if n > 1 and brief:
            offer, biz = brief[1].strip(), brief[2].strip()
            extra = {}
        topic = re.sub(r"https?://\S+|\S+@\S+", "", text or "").strip()
        out = None
        try:
            from .. import llm
            if llm.available():
                raw = llm.chat(f"Write {n} short plain-text emails as JSON {{emails:[{{subject, body, day}}]}} (day = days after the first, first is 0). "
                               "Honest, specific, no income or results claims, no guarantees, no urgency or scarcity, no fake familiarity. Never invent previous contact, calls, meetings or dates. Keep the timeline consistent with each day offset. Never use programme. Sign off with the business name. "
                               "Follow the requested topic exactly, retaining names, dates and times. In these drafts, never mention other industries, other types of "
                               "customer, the sender's other work or past clients in an email, and never say the sender 'also' sells or works with anyone else.",
                               json.dumps({"business": biz, "offer": offer, "request": topic, **{k: v for k, v in extra.items() if v}}, default=str), json_mode=True, max_tokens=1200)
                raw = raw[0] if isinstance(raw, tuple) else raw
                out = (json.loads(raw) if isinstance(raw, str) else raw).get("emails")
        except Exception: out = None
        good = [e for e in (out or []) if isinstance(e, dict) and isinstance(e.get("subject"), str)
                and isinstance(e.get("body"), str) and e["subject"].strip() and e["body"].strip()
                and not SPAMMY.search(e["subject"] + e["body"])
                and not _invented_contact(e["subject"] + " " + e["body"], topic)]
        if len(good) >= n: return good[:n]
        if n > 1 and re.search(r"\b(?:no[- ]?shows?|missed (?:call|meeting|appointment))\b", topic, re.I):
            return [{"subject": sub, "body": f"Hi,\n\n{msg}\n\nThanks,\n{biz}", "day": day}
                    for day, sub, msg in (
                        (0, "Another time?", "Sorry we missed each other. Would you like to reschedule?"),
                        (3, "Finding a time", "Would a different day or time suit you better?"),
                        (7, "Should we leave it here?", "If you'd still like to meet, reply with a convenient time."))][:n]
        if n == 1:
            about = re.search(r"\b(?:about|regarding)\s+(.+)", topic, re.I)
            if not about: return []
            offer = about[1]
        base = [{"subject": f"About {offer}", "body": f"Hi,\n\nI'm getting in touch about {offer}. If it's useful, reply and I'll send the details.\n\nThanks,\n{biz}", "day": 0},
                {"subject": "Following up", "body": f"Hi,\n\nJust following up on my last note about {offer}. Happy to answer any questions.\n\nThanks,\n{biz}", "day": 3},
                {"subject": "Last note from me", "body": f"Hi,\n\nI won't keep emailing. If {offer} is ever useful, just reply.\n\nThanks,\n{biz}", "day": 7}]
        return base[:n]

    def _recipients(text):
        # Addresses inside the message belong to its content, never its envelope.
        head = re.split(r"\s+(?:saying|that|say|to say|and ask|asking|with (?:the )?message|about|regarding)\s+",
                        text or "", maxsplit=1, flags=re.I)[0]
        return _to(head)

    def _to(text): return list(dict.fromkeys(re.findall(r"[^@\s,;<>()]+@[^@\s,;<>()]+\.[a-z]{2,}", text or "", re.I)))
    def _asked(turn): return getattr(turn, "raw_text", None) or turn.user_text   # recipients come from what the person typed, never from an attached file's text

    def t_send(turn, sid, c, user):
        if not X._owner_or_coach(turn, sid, user, "Sending email"): return {"tool": "email_send", "final": True}
        drafts = _draft(user, _asked(turn))
        if not drafts:
            turn.step(sid, label="Email needs a message", status="done")
            turn.say("What should the email say? Nothing has been queued.")
            return {"tool": "email_send", "status": "ask", "final": True}
        e = drafts[0]; p = {"to": _recipients(_asked(turn)), "subject": e["subject"], "body": e["body"]}
        errs = validate(p)
        if errs: turn.step(sid, label="Email needs a fix first", status="blocked", detail=errs[0]); turn.say(" ".join(errs)); return {"tool": "email_send", "final": True}
        a = X.propose_and_report(turn, sid, user, "email_send", "send", p, "Email", lambda a: f"Sent under your standing permission: {a['summary']['text']}. {X.mode_line('email_send')}")
        return {"tool": "email_send", "status": a["status"], "final": True}

    def t_seq(turn, sid, c, user):
        if not X._owner_or_coach(turn, sid, user, "Starting an email sequence"): return {"tool": "email_sequence", "final": True}
        if not _recipients(_asked(turn)):   # "write me a 3-email sequence" with nobody named: write it as a piece they can review and customise; nothing is sent
            # t214: this used to call the page builder and produced two landing-page funnels. Write the actual emails as one saved draft.
            from ..roles import core as _core
            turn.step(sid, label="No recipients named, so writing the sequence as a draft", status="running", detail="Nothing is sent. Name addresses later to queue it for approval.")
            n = int(m.group(1)) if (m := re.search(r"\b([2-7])[- ](?:part\s+|step\s+)?e-?mails?\b", turn.user_text or "", re.I)) else 3
            steps = _draft(user, turn.user_text, n)
            md = f"# {n}-email sequence (draft)\n\n" + "\n\n".join(f"## Email {i + 1} (day {float(e.get('day', 0) or 0):g})\n**Subject:** {e['subject']}\n\n{e['body']}" for i, e in enumerate(steps))
            from .. import emailfmt as _efq; md = _efq.fix_subject_lines(md)   # t980u: the subject is always its own line
            from .. import member_face
            md = member_face.scrub(md)
            did = _core.save(user, "email_sequence", f"{n}-email sequence (draft)", turn.user_text, md)
            _core.emit_deliverable(turn, did, user)
            turn.step(sid, label=f"{n}-email sequence drafted and saved", status="done", detail="Nothing sent")
            turn.say(f"Here's your {n}-email sequence, saved as a draft. Nothing has been sent or queued yet.\n\n" + _core.inline(_core.scrub(md), did, f"{n}-email sequence")
                     + "\n\nTo queue it, tell me who it goes to, e.g. 'start this sequence for sam@example.com, jo@example.com'. Starting it waits for your one tap in the approval queue, "
                     "then email 1 goes now and the rest follow on their days. Anyone who replies 'unsubscribe' is taken off automatically. Want any email changed first? Just say which and how.")
            return {"tool": "email_sequence", "ids": [did], "final": True}
        steps = _draft(user, turn.user_text, 3); p = {"to": _recipients(_asked(turn)), "steps": steps}
        errs = validate(p, steps)
        if errs:
            turn.step(sid, label="Sequence needs a fix first", status="blocked", detail=errs[0])
            turn.say(" ".join(errs) + " Say who it's for, e.g. 'start a follow-up sequence to sam@example.com'."); return {"tool": "email_sequence", "final": True}
        a = X.propose_and_report(turn, sid, user, "email_send", "sequence", p, "Email sequence", lambda a: f"Started under your standing permission: {a['summary']['text']}. {X.mode_line('email_send')}")
        return {"tool": "email_sequence", "status": a["status"], "final": True}

    def t_unsub(turn, sid, c, user):
        a = hub.propose("email_send", "suppress", {"emails": _to(_asked(turn))}, user, turn.tid)
        turn.step(sid, label="Added to the do-not-email list", status="done"); X.action_card(turn, a, user)
        turn.say(f"Done: {', '.join(_to(_asked(turn)))} won't get any more emails, including queued sequence steps."); return {"tool": "email_unsubscribe", "final": True}

    def fast(t, tid, user):
        go = lambda tool: ({"action": "tools", "say": "", "calls": [{"tool": tool}]}, "fast")
        if R_UNSUB.search(t): return go("email_unsubscribe")
        if R_SEQ.search(t) and _to(t): return go("email_sequence")
        from .. import job_noun as _jn   # live 300: "an email sequence and a dm script" is two pieces, not this one job
        if R_SEQW.search(t) and not _jn.multi_piece(t) and not re.search(r"^\s*(?:how|what|why|should|is|are|do|does)\b", t, re.I): return go("email_sequence")
        if R_SEND.search(t) and not re.search(r"\b(?:draft|write me|outreach queue)\b", t, re.I): return go("email_send")
    X.add_area_chat({"email_send": t_send, "email_sequence": t_seq, "email_unsubscribe": t_unsub}, "Email", fast,
                    "- email_send: write and send an email to named addresses (one-tap approval). email_sequence: a 3-email follow-up sequence to named addresses (one approval). email_unsubscribe: never email these addresses again. args: none")


def _invented_contact(copy, topic):
    prior = re.compile(r"\b(?:(?:our|after|following|since|on) (?:last |recent |discovery |sales )*(?:call|meeting|chat|conversation)|we (?:spoke|met|talked)|yesterday|last (?:week|month|monday|friday))\b", re.I)
    return any(m[0].casefold() not in topic.casefold() for m in prior.finditer(copy))
