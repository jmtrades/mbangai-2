"""Public legal pages Meta, Google and TikTok app review require, served by the app itself (no login):
  GET  /privacy, /terms, /data-deletion          real pages describing what MBang AI actually does with data
  POST /meta/data-deletion                       Meta "Data Deletion Request Callback" (signed_request, HMAC-SHA256 with the app secret)
  GET  /data-deletion/status?code=...            the status page Meta's callback response points people to
  GET  /api/legal/readiness                      which business details are still missing before review (owner check list)

Business details come from the server environment, never invented:
  OPERATOR_LEGAL_ENTITY (registered company or sole-trader name), OPERATOR_LEGAL_ADDRESS, OPERATOR_SUPPORT_EMAIL,
  OPERATOR_PUBLIC_URL (https origin the pages live on), OPERATOR_LEGAL_COUNTRY (governing law, default England and Wales),
  OPERATOR_LEGAL_COMPANY_NO (optional). Until they're set every page shows a clear DRAFT banner naming what's missing."""
from __future__ import annotations
import base64, hashlib, hmac, html, json, os, secrets, time, urllib.parse
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse
from . import auth, db

router = APIRouter()
UPDATED = "31 October 2026"
FIELDS = [("OPERATOR_LEGAL_ENTITY", "Legal entity (company or sole-trader name)"), ("OPERATOR_LEGAL_ADDRESS", "Registered or trading address"),
          ("OPERATOR_SUPPORT_EMAIL", "Support / privacy email"), ("OPERATOR_PUBLIC_URL", "Public https address of the app")]

def _env(k, d=""):
    from .oauth_connect import env
    try: return (env(k) or d).strip()
    except Exception: return (os.environ.get(k) or d).strip()

def details():
    d = {k: _env(k) for k, _ in FIELDS}
    d["OPERATOR_LEGAL_COUNTRY"] = _env("OPERATOR_LEGAL_COUNTRY", "England and Wales"); d["OPERATOR_LEGAL_COMPANY_NO"] = _env("OPERATOR_LEGAL_COMPANY_NO")
    return d

def readiness():
    d = details(); missing = [label for k, label in FIELDS if not d[k]]
    if d["OPERATOR_PUBLIC_URL"] and not d["OPERATOR_PUBLIC_URL"].startswith("https://"): missing.append("Public address must be https:// (Meta and Google reject http)")
    base = d["OPERATOR_PUBLIC_URL"].rstrip("/") or "<public https address>"
    return {"ready": not missing, "missing": missing, "urls": {"privacy": f"{base}/privacy", "terms": f"{base}/terms", "data_deletion": f"{base}/data-deletion", "support": f"{base}/support",
            "meta_data_deletion_callback": f"{base}/meta/data-deletion"},
            "meta_app_secret_set": bool(_env("OPERATOR_META_APP_SECRET"))}

# ------------------------------------------------------------------ pages
CSS = ("body{font:16px/1.6 system-ui,-apple-system,Segoe UI,sans-serif;max-width:760px;margin:40px auto;padding:0 20px;color:#111}"
       "h1{font-size:28px;margin-bottom:4px}h2{font-size:19px;margin-top:28px}.muted{color:#666;font-size:14px}"
       ".draft{border:2px solid #c60;background:#fff4e5;padding:12px 16px;border-radius:8px;margin:16px 0}"
       "nav a{margin-right:14px}code{background:#f3f3f3;padding:1px 4px;border-radius:4px}")

def _page(title, body):
    d = details(); r = readiness(); e = html.escape
    who = e(d["OPERATOR_LEGAL_ENTITY"] or "the operator of MBang AI")
    banner = "" if r["ready"] else ("<div class='draft' id='draft'><b>Draft, not yet published.</b> These details are still missing: "
                                    + e("; ".join(r["missing"])) + ".</div>")
    doc = (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
           f"<title>{e(title)} · MBang AI</title><style>{CSS}</style></head><body>"
           f"<nav class='muted'><a href='/privacy'>Privacy</a><a href='/terms'>Terms</a><a href='/data-deletion'>Data deletion</a><a href='/support'>Support</a></nav>"
           f"<h1>{e(title)}</h1><p class='muted'>MBang AI, operated by {who}. Last updated {UPDATED}.</p>{banner}{body}</body></html>")
    return HTMLResponse(doc, headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'", "X-Frame-Options": "DENY"})

def _contact():
    d = details(); e = html.escape
    em = d["OPERATOR_SUPPORT_EMAIL"]; addr = d["OPERATOR_LEGAL_ADDRESS"]; no = d["OPERATOR_LEGAL_COMPANY_NO"]
    return ((f"Email <a href='mailto:{e(em)}'>{e(em)}</a>" if em else "Email: <i>not set yet</i>") + (f"; post: {e(addr)}" if addr else "")
            + (f"; company number {e(no)}" if no else "") + ".")

@router.get("/privacy", include_in_schema=False)
def privacy():
    d = details(); e = html.escape
    return _page("Privacy Policy", f"""
<p>MBang AI is a business assistant for coaches and small agencies. This policy explains what data the app handles, why, and your rights. The data controller is {e(d['OPERATOR_LEGAL_ENTITY'] or 'the operator named above')}. Contact: {_contact()}</p>
<h2>What we collect</h2>
<ul><li><b>Account data</b>: your name, login email or username and a salted password hash; session tokens.</li>
<li><b>Workspace content</b>: what you type into the app, files you upload, leads and contacts you add, drafts, approvals and an audit log of actions.</li>
<li><b>Connected accounts</b>: when you connect a service (for example Meta, Google, TikTok, GoHighLevel, Stripe, a mailbox), its access token or key. Tokens are stored encrypted per workspace and are never shown back to you or anyone else.</li>
<li><b>Advertising data you authorise</b>: if you connect Meta, Google Ads or TikTok, the app reads your ad accounts, campaigns, ad sets, ads, Pages and performance insights so it can report results and, only after you approve each change, create, pause or edit ads. Spending money or publishing always waits for your explicit approval unless you turn on a standing permission with a daily cap.</li>
<li><b>Technical data</b>: basic server logs (time, path, status code) for security and reliability.</li></ul>
<h2>What we don't do</h2>
<ul><li>We don't sell personal data or use your connected-account data for advertising.</li>
<li>We don't use data from Meta, Google or TikTok APIs for anything other than the features you use in your own workspace, and we don't transfer it to data brokers.</li>
<li>Google user data is handled in line with the Google API Services User Data Policy, including its Limited Use requirements.</li></ul>
<h2>Who processes data for us</h2>
<p>Only to run the features you use: our hosting provider; xAI (language model that drafts answers); ElevenLabs and Deepgram (voice, only if you use voice); Higgsfield (image and video generation, only when you ask for creatives); and the services you connect yourself, which receive what you ask the app to send them.</p>
<h2>How long we keep it</h2>
<p>Workspace data is kept while your account is active. Disconnecting a service deletes its stored token immediately. When you close your account or ask us to delete your data, we delete it within 30 days, except records we must keep by law (for example invoices).</p>
<h2>Your rights</h2>
<p>Under UK GDPR you can ask to access, correct, export or delete your data, object to processing, or complain to the Information Commissioner's Office (ico.org.uk). See <a href='/data-deletion'>Data deletion</a> for how to delete.</p>
<h2>Security</h2>
<p>Connection secrets are encrypted at rest with a per-workspace key; workspaces are isolated from each other; every outgoing action is logged.</p>
<h2>Changes</h2><p>We'll update the date above and tell active users in the app about material changes.</p>""")

@router.get("/terms", include_in_schema=False)
def terms():
    d = details(); e = html.escape
    return _page("Terms of Service", f"""
<p>These terms are an agreement between you and {e(d['OPERATOR_LEGAL_ENTITY'] or 'the operator named above')} for use of MBang AI. Contact: {_contact()}</p>
<h2>The service</h2><p>MBang AI drafts content, analyses results and, when you connect your own accounts and approve, takes actions in them (for example launching or pausing ads). You stay responsible for your accounts, your ad spend, your content and compliance with each platform's policies.</p>
<h2>Approvals and spend</h2><p>Actions that send messages, publish, or spend money wait for your approval, unless you turn on a standing permission with a cap you set. You can switch any connection off or disconnect it at any time.</p>
<h2>No guarantees of results</h2><p>We don't promise any income, sales, leads or advertising results. AI output can be wrong; check it before you rely on it.</p>
<h2>Acceptable use</h2><p>Don't use the service to send spam, impersonate anyone, mislead people, break the law or breach any connected platform's terms.</p>
<h2>Fees</h2><p>Any paid plan, its price and billing period are shown before you pay. Third-party costs (ad spend, provider usage) are billed by those providers.</p>
<h2>Liability</h2><p>Nothing here limits liability that can't be limited by law. Otherwise our total liability is limited to the fees you paid us in the 12 months before the claim.</p>
<h2>Ending</h2><p>You can stop using the service and delete your data at any time (<a href='/data-deletion'>how</a>). We may suspend accounts that break these terms.</p>
<h2>Law</h2><p>These terms are governed by the laws of {e(d['OPERATOR_LEGAL_COUNTRY'])}.</p>""")

@router.get("/support", include_in_schema=False)
def support():
    return _page("Support", f"""
<p>Questions, problems with the app, a connected account, billing, or your data: {_contact()}</p>
<p>Tell us the login you use and what happened (page, time, and any reference code the app showed). We reply within two working days.</p>
<h2>Quick answers</h2>
<ul><li><b>Disconnect a service</b>: open its card in the app and choose Disconnect; its stored token is deleted straight away.</li>
<li><b>Nothing is sent or spent without you</b>: messages, posts and ad spend wait for your approval in the app.</li>
<li><b>Delete your data</b>: see <a href='/data-deletion'>Data deletion</a>.</li></ul>""")

@router.get("/data-deletion", include_in_schema=False)
def data_deletion_page():
    return _page("Data Deletion", f"""
<p>You can delete the data MBang AI holds about you in any of these ways:</p>
<ol><li><b>Disconnect a service</b>: in the app open the service's card and choose Disconnect. Its stored token is deleted straight away.</li>
<li><b>Remove MBang AI from Facebook</b>: Facebook Settings → Apps and Websites → MBang AI → Remove, and tick the option to delete. Meta tells us automatically; we delete your Meta tokens and the Meta data in your workspace and give you a confirmation code you can check below.</li>
<li><b>Ask us</b>: {_contact()} Tell us the login you use; we'll confirm and delete within 30 days.</li></ol>
<h2>Check a deletion request</h2>
<form method='get' action='/data-deletion/status'><input name='code' placeholder='Confirmation code' required> <button>Check</button></form>""")

# ------------------------------------------------------------------ Meta data-deletion callback
def _b64(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))

def parse_signed_request(sr, secret):
    """Meta's signed_request: '<sig>.<payload>' (base64url), sig = HMAC-SHA256(payload, app secret). Returns the payload or raises ValueError."""
    if not secret: raise ValueError("app secret not configured")
    try:
        sig_b64, payload_b64 = (sr or "").split(".", 1)
        sig = _b64(sig_b64); data = json.loads(_b64(payload_b64))
    except Exception: raise ValueError("malformed signed_request")
    if str(data.get("algorithm", "")).upper() != "HMAC-SHA256": raise ValueError("unexpected algorithm")
    exp = hmac.new(secret.encode(), payload_b64.encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(sig, exp): raise ValueError("bad signature")
    return data

def _init():
    with db.use(db.DB):
        db.x("CREATE TABLE IF NOT EXISTS data_deletion_requests(code TEXT PRIMARY KEY, source TEXT, subject TEXT, status TEXT, detail TEXT, created REAL, done REAL)")

def _erase_meta_user(meta_user_id):
    """Delete Meta tokens + Meta-derived data in every workspace whose stored Meta user id matches. Returns workspace count."""
    from . import connections, settings, tenancy
    hits = 0
    def one():
        nonlocal hits
        if str(settings.get("meta_user_id", "") or "") != str(meta_user_id): return
        for cid in ("meta_ads", "social_meta"):
            try: connections.clear(cid, "meta_data_deletion")
            except Exception: pass
        for k in ("meta_user_id", "live_meta_enabled", "meta_allowlist", "meta_currency"): settings.put(k, None, "meta_data_deletion")
        for t in ("meta_campaigns", "meta_calls", "meta_idem"):
            try: db.x(f"DELETE FROM {t}")
            except Exception: pass
        db.audit("meta_data_deletion", "meta_user_data_deleted", "meta", "Meta data deletion callback")
        hits += 1
    with db.use(db.DB): one()
    for t in tenancy.all_tenants():
        if t.get("legacy") or t.get("status") != "active": continue
        try:
            with tenancy.use(t): one()
        except Exception: pass
    return hits

def _code(): return "DEL-" + secrets.token_hex(6).upper()

@router.post("/meta/data-deletion", include_in_schema=False)
async def meta_data_deletion(request: Request):
    raw = (await request.body())[:16384].decode("utf-8", "ignore")   # form-encoded; parsed by hand (no python-multipart dependency)
    sr = (urllib.parse.parse_qs(raw).get("signed_request") or [""])[0]
    try: data = parse_signed_request(sr, _env("OPERATOR_META_APP_SECRET"))
    except ValueError as e: return JSONResponse({"error": str(e)}, status_code=400)
    uid = str(data.get("user_id") or "")
    if not uid: return JSONResponse({"error": "no user_id"}, status_code=400)
    _init(); code = _code(); n = _erase_meta_user(uid)
    subj = hashlib.sha256(uid.encode()).hexdigest()[:16]   # don't keep the raw Facebook id after deletion
    with db.use(db.DB):
        db.x("INSERT INTO data_deletion_requests VALUES(?,?,?,?,?,?,?)", (code, "meta_callback", subj, "deleted", f"{n} workspace(s) cleared", time.time(), time.time()))
        db.audit("meta", "data_deletion_request", code, f"{n} workspace(s)")
    base = (details()["OPERATOR_PUBLIC_URL"] or str(request.base_url)).rstrip("/")
    return {"url": f"{base}/data-deletion/status?code={code}", "confirmation_code": code}

@router.get("/data-deletion/status", include_in_schema=False)
def data_deletion_status(code: str = ""):
    _init(); e = html.escape
    with db.use(db.DB): r = db.q("SELECT * FROM data_deletion_requests WHERE code=?", ((code or "").strip().upper(),), one=True)
    if not r: return _page("Deletion request", f"<p>No request found for <code>{e(code)}</code>. Check the code, or contact us: {_contact()}</p>")
    when = time.strftime("%d %b %Y %H:%M UTC", time.gmtime(r["done"] or r["created"]))
    st = "Completed: your data has been deleted." if r["status"] == "deleted" else f"Status: {e(r['status'])}"
    return _page("Deletion request", f"<p>Request <code>{e(r['code'])}</code>. {st} ({when}).</p>")

@router.get("/api/legal/readiness")
def legal_readiness(u=Depends(auth.require("settings"))): return readiness()
