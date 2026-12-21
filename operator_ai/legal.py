"""Public legal pages Meta, Google and TikTok app review require, served by the app itself (no login):
  GET  /privacy, /terms, /data-deletion          real pages describing what MBang AI actually does with data
  POST /meta/data-deletion                       Meta "Data Deletion Request Callback" (signed_request, HMAC-SHA256 with the app secret)
  GET  /data-deletion/status?code=...            the status page Meta's callback response points people to
  GET  /refunds, /acceptable-use, /cookies       launch package C (Refunds and credits, Acceptable use, Cookies)
  GET  /ai-disclaimer                            Phase 4: what AI output is and isn't (not advice, can be wrong, review before use)
  GET  /api/legal/readiness                      which business details are still missing before review (owner check list)

DRAFT: needs solicitor review. Every page here is draft wording written to match what the code does; it is not legal advice.

Business details come from the server environment, never invented:
  OPERATOR_LEGAL_ENTITY (registered company or sole-trader name), OPERATOR_LEGAL_ADDRESS, OPERATOR_SUPPORT_EMAIL,
  OPERATOR_PUBLIC_URL (https origin the pages live on), OPERATOR_LEGAL_COUNTRY (governing law, default England and Wales),
  OPERATOR_LEGAL_COMPANY_NO and OPERATOR_LEGAL_VAT_NO (set the number, or "none" when not incorporated / not VAT-registered).
Until they're set every page shows the visible placeholder ({COMPANY_LEGAL_NAME}, {REGISTERED_ADDRESS}, {COMPANY_NUMBER}, {VAT_NUMBER})
and a DRAFT banner, and readiness() fails while any placeholder remains."""
from __future__ import annotations
from . import plurals as _pl
import base64, hashlib, hmac, html, json, os, re, secrets, time, urllib.parse
from fastapi import APIRouter, Body, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse
from . import auth, db

router = APIRouter()
UPDATED = "21 December 2026"
VERSION = "2026-12-21"   # bump on any wording change; the hash of each page body is recorded in legal_versions
SUPPORT_EMAIL_DEFAULT = "hello@mbangai.com"   # fix 13 Nov (Junior): the public contact. The one hard-coded fallback; OPERATOR_SUPPORT_EMAIL wins. A RECEIVING address: never mailed by the app.
FIELDS = [("OPERATOR_LEGAL_ENTITY", "Legal entity (company or sole-trader name)"), ("OPERATOR_LEGAL_ADDRESS", "Registered or trading address"),
          ("OPERATOR_SUPPORT_EMAIL", "Support / privacy email"), ("OPERATOR_PUBLIC_URL", "Public https address of the app")]
OPTIONAL = [("OPERATOR_LEGAL_TRADING_NAME", "Trading name (the name the business trades under)"), ("OPERATOR_LEGAL_COMPANY_NO", "Company number (or \"none\" if not incorporated)"), ("OPERATOR_LEGAL_VAT_NO", "VAT number (or \"none\" if not registered)")]
ICO_ENV = "OPERATOR_LEGAL_ICO_NO"   # Launch FINAL A-10: ICO data-protection registration number, shown when set (never required, never invented)
PLACEHOLDER = {"OPERATOR_LEGAL_ENTITY": "{COMPANY_LEGAL_NAME}", "OPERATOR_LEGAL_ADDRESS": "{REGISTERED_ADDRESS}", "OPERATOR_LEGAL_TRADING_NAME": "{TRADING_NAME}",
               "OPERATOR_LEGAL_COMPANY_NO": "{COMPANY_NUMBER}", "OPERATOR_LEGAL_VAT_NO": "{VAT_NUMBER}"}
PLACEHOLDER_RX = re.compile(r"\{[A-Z][A-Z_]{2,}\}|\[\[[^\]]*\]\]")   # any {COMPANY_LEGAL_NAME}-style (or old [[...]]) token
NOT_APPLICABLE = {"none", "n/a", "na", "not applicable"}
PAGES = {"terms": "Terms of Service", "privacy": "Privacy Policy", "refunds": "Refunds and Credits", "acceptable-use": "Acceptable Use Policy",
         "cookies": "Cookie Policy", "ai-disclaimer": "AI Disclaimer", "data-deletion": "Data Deletion", "support": "Support",
         "dpa": "Data Processing Agreement"}   # launch-push: /dpa was a 404 (gap A8)
DRAFT_TEXT = "Draft: pending legal review. Business details to be confirmed."
# Fix 13 Nov (legal P1): a visitor never sees a raw {TOKEN} or the yellow draft banner. An unset detail reads "details on request" with the
# contact address; nothing is invented. The owner still sees what is missing at /api/legal/readiness. OPERATOR_LEGAL_SHOW_DRAFT=1 brings the
# banner back (only if Junior explicitly keeps the draft; then the landing must not present the product as generally available).
ON_REQUEST_EMAIL = "hello@mbangai.com"
ON_REQUEST = f"Details on request, contact {ON_REQUEST_EMAIL}"
# Junior, 5 Dec 2026 (Meta business verification): who operates the site, on every public page footer and in place of
# "Business details: Details on request" on the legal pages. No address is published. Also in web/src/door/Door.tsx (Footer).
OPERATOR_NAME = "Junior Martin and Ramsey Elkhatib"
OPERATED_BY = f"MBang AI is operated by {OPERATOR_NAME}."
def _show_draft(): return _env("OPERATOR_LEGAL_SHOW_DRAFT") in ("1", "true", "yes")   # raw {TOKEN} placeholders (owner preview only)
# Launch FINAL A-10 (NR-05): until the business details land, every legal page carries the "Draft: pending legal review" banner. It goes
# away by itself once readiness() is green; OPERATOR_LEGAL_SHOW_DRAFT=0 hides it early (only if Junior says so in writing).
def _show_banner(): return _env("OPERATOR_LEGAL_SHOW_DRAFT") not in ("0", "false", "no")

# CM d2 (GA-02): the owner can enter the trader details in the owner console (POST /api/owner/legal). A saved value wins over the server
# environment for these keys only; nothing else here reads the settings table, and nothing is ever invented.
OWNER_KEYS = {"OPERATOR_LEGAL_ENTITY": "legal_entity", "OPERATOR_LEGAL_TRADING_NAME": "trading_name", "OPERATOR_LEGAL_ADDRESS": "address",
              "OPERATOR_LEGAL_COMPANY_NO": "company_number", "OPERATOR_LEGAL_VAT_NO": "vat_number", ICO_ENV: "ico_number"}
SETTING = "legal_details"

def _saved():
    try:
        from . import settings
        with db.use(db.DB): v = settings.get(SETTING, None)
        return v if isinstance(v, dict) else {}
    except Exception: return {}

def _env(k, d=""):
    if k in OWNER_KEYS:
        v = str(_saved().get(OWNER_KEYS[k]) or "").strip()
        if v: return v
    from .oauth_connect import env
    try: return (env(k) or d).strip()
    except Exception: return (os.environ.get(k) or d).strip()

def details():
    d = {k: _env(k) for k, _ in FIELDS}
    d["OPERATOR_SUPPORT_EMAIL"] = d["OPERATOR_SUPPORT_EMAIL"] or SUPPORT_EMAIL_DEFAULT
    d["OPERATOR_LEGAL_COUNTRY"] = _env("OPERATOR_LEGAL_COUNTRY", "England and Wales")
    for k, _ in OPTIONAL: d[k] = _env(k)
    return d

def _reviewed():
    """Solicitor review is recorded only by a human on the box (scripts/tenant_admin.py signoff legal_reviewed_at ...)."""
    try:
        from . import settings
        with db.use(db.DB): at = settings.get("legal_reviewed_at", None); note = settings.get("legal_reviewer_note", "") or ""
    except Exception: at, note = None, ""
    return {"solicitor_reviewed": bool(at), "reviewed_at": at, "reviewer_note": note}

def _is_placeholder(v): return (not v) or bool(PLACEHOLDER_RX.search(v))

def checkout_ready():
    """CM d2: paid checkout opens only when every trader detail is set (entity, trading name, address, company, VAT and ICO numbers, each a
    value or "none" where allowed) AND a human recorded the legal review. Returns (ok, missing labels)."""
    r = readiness(); miss = list(r["missing"])
    if _is_placeholder(_env(ICO_ENV)): miss.append("ICO registration number")
    if not r["solicitor_reviewed"]: miss.append("Legal review recorded")
    return (not miss, miss)
_checkout_ready = checkout_ready   # the real check (tests/conftest.py stubs checkout_ready for the billing suites)
def _na(v): return (v or "").strip().lower() in NOT_APPLICABLE

def readiness():
    d = details(); missing = [label for k, label in FIELDS if _is_placeholder(d[k])]
    missing += [label for k, label in OPTIONAL if _is_placeholder(d[k])]   # Phase 4: a number, or "none"; never a placeholder left on a page
    if d["OPERATOR_PUBLIC_URL"] and not d["OPERATOR_PUBLIC_URL"].startswith("https://"): missing.append("Public address must be https:// (Meta and Google reject http)")
    base = d["OPERATOR_PUBLIC_URL"].rstrip("/") or "<public https address>"
    rv = _reviewed()
    return {"ready": not missing, "missing": missing, "missing_env": [k for k, _ in FIELDS + OPTIONAL if _is_placeholder(d[k])],
            "placeholders": [PLACEHOLDER[k] for k in PLACEHOLDER if _is_placeholder(d[k])],
            "optional_missing": [label for k, label in OPTIONAL if _is_placeholder(d[k])], **rv,
            "launch_ready": not missing and rv["solicitor_reviewed"],
            "pages": {k: f"{base}/{k}" for k in PAGES}, "version": VERSION, "updated": UPDATED,
            "urls": {"privacy": f"{base}/privacy", "terms": f"{base}/terms", "data_deletion": f"{base}/data-deletion", "support": f"{base}/support",
                     "refunds": f"{base}/refunds", "acceptable_use": f"{base}/acceptable-use", "cookies": f"{base}/cookies", "ai_disclaimer": f"{base}/ai-disclaimer",
                     "meta_data_deletion_callback": f"{base}/meta/data-deletion"},
            "meta_app_secret_set": bool(_env("OPERATOR_META_APP_SECRET"))}

def _record_version(slug, body):
    """Store the hash of each published wording once (page, version, sha256). Never blocks the page."""
    h = hashlib.sha256(body.encode()).hexdigest()
    try:
        with db.use(db.DB):
            db.x("CREATE TABLE IF NOT EXISTS legal_versions(page TEXT, version TEXT, sha256 TEXT, first_seen REAL, PRIMARY KEY(page, version, sha256))")
            db.x("INSERT OR IGNORE INTO legal_versions VALUES(?,?,?,?)", (slug, VERSION, h, time.time()))
    except Exception: pass
    return h

def record_acceptance(username, tid, via="signup"):
    """Sign-up: the member ticked the (unticked by default) terms box; keep which wording they accepted."""
    try:
        with db.use(db.DB): db.audit(str(username)[:80], "terms_accepted", f"tenant:{tid}", json.dumps({"version": VERSION, "via": via}))
    except Exception: pass
    return VERSION

# ------------------------------------------------------------------ pages
from .public_style import LEGAL_CSS as CSS   # v5 design system (public_style.py); keeps overflow-wrap and .tw table scrolling

_NAV = "".join(f"<a href='/{k}'>{v.replace(' Policy', '').replace(' of Service', '')}</a>" for k, v in PAGES.items()) + "<a href='/subprocessors'>Subprocessors</a>"

def _v(k):
    """A business detail for display: the env value, or the visible placeholder. Never invented."""
    d = details(); e = html.escape; val = d.get(k) or ""
    if not _is_placeholder(val): return e(val)
    if _show_draft(): return f"<span class='ph'>{e(PLACEHOLDER.get(k, '{NOT_SET}'))}</span>"
    return f"<span class='onreq'>details on request (contact <a href='mailto:{e(ON_REQUEST_EMAIL)}'>{e(ON_REQUEST_EMAIL)}</a>)</span>"

def _party():
    """Who the member contracts with, for the terms, privacy and DPA sentences. The legal entity once it is set; until then the named operator,
    never a 'details on request' fragment in the middle of a sentence and never an invented company."""
    d = details()
    if not _is_placeholder(d["OPERATOR_LEGAL_ENTITY"]) or _show_draft(): return _v("OPERATOR_LEGAL_ENTITY")
    return f"the operator of MBang AI, {html.escape(OPERATOR_NAME)}"

def _addr_clause():
    """' (address: ...)' only when an address is on file (or the owner preview shows placeholders); otherwise nothing, and the Contact line says details are on request."""
    d = details()
    if not _is_placeholder(d["OPERATOR_LEGAL_ADDRESS"]) or _show_draft(): return f" (address: {_v('OPERATOR_LEGAL_ADDRESS')})"
    return ""

def _page(title, body, slug="", desc=None):
    d = details(); r = readiness(); e = html.escape
    banner = "" if (r["ready"] or not _show_banner() or (slug and slug not in PAGES)) else (f"<div class='draft' id='draft'><b>{DRAFT_TEXT}</b> These details are still missing: " + e("; ".join(r["missing"])) + ".</div>")
    sha = _record_version(slug or title, body)
    base = d["OPERATOR_PUBLIC_URL"].rstrip("/")
    desc = desc or f"MBang AI {title.lower()}, in plain English."
    canon = (f"<link rel='canonical' href='{e(base)}/{e(slug)}'><meta property='og:url' content='{e(base)}/{e(slug)}'>"
             f"<meta property='og:image' content='{e(base)}/og-image.png'>") if base and slug else ""
    doc = (f"<!doctype html><html lang='en-GB'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
           f"<title>{e(title)} · MBang AI</title><meta name='description' content='{e(desc)}'>{canon}<meta name='theme-color' content='#030303'>"
           f"<meta property='og:title' content='{e(title)} · MBang AI'><meta property='og:description' content='{e(desc)}'><meta property='og:type' content='website'>"
           f"<meta name='twitter:card' content='summary_large_image'><meta name='twitter:title' content='{e(title)} · MBang AI'><meta name='twitter:description' content='{e(desc)}'><link rel='icon' href='/favicon.ico'><style>{CSS}</style></head><body>"
           f"<nav class='muted' aria-label='Legal pages'>{_NAV}</nav>"
           f"<main><h1>{e(title)}</h1><p class='muted'>{_operator_line()} Version {VERSION}, last updated {UPDATED}.</p>{banner}{body}</main>"
           f"<footer class='muted'>{_NAV}<p data-operated-by>{e(OPERATED_BY)}</p><p>Contact: {_contact()}</p><p data-sha='{sha[:12]}'>Page version {VERSION}.</p></footer></body></html>")
    return HTMLResponse(doc, headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; form-action 'self'", "X-Frame-Options": "DENY"})

def _operator_line():
    d = details(); e = html.escape
    if not _is_placeholder(d["OPERATOR_LEGAL_ENTITY"]) or _show_draft(): return f"MBang AI, operated by {_v('OPERATOR_LEGAL_ENTITY')}."
    return e(OPERATED_BY)

def _contact():
    d = details(); e = html.escape
    em = d["OPERATOR_SUPPORT_EMAIL"]; no = d["OPERATOR_LEGAL_COMPANY_NO"]; vat = d["OPERATOR_LEGAL_VAT_NO"]
    # Phase 4: company and VAT number show their placeholder until set; "none" (not incorporated / not registered) hides the line
    if not _show_draft():   # fix 13 Nov: only the details that are really set; the rest "on request", never a token
        bits = [f"email <a href='mailto:{e(em)}'>{e(em)}</a>"]
        tn = d["OPERATOR_LEGAL_TRADING_NAME"]   # J2: trading name, shown when set ("none" = trades under the legal name)
        if not _is_placeholder(tn) and not _na(tn): bits.insert(0, f"trading as {e(tn)}")
        if not _is_placeholder(d["OPERATOR_LEGAL_ADDRESS"]): bits.append(f"post: {e(d['OPERATOR_LEGAL_ADDRESS'])}")
        if not _is_placeholder(no) and not _na(no): bits.append(f"company number {e(no)}")
        if not _is_placeholder(vat) and not _na(vat): bits.append(f"VAT number {e(vat)}")
        ico = _env(ICO_ENV)
        if ico and not _na(ico) and not _is_placeholder(ico): bits.append(f"ICO registration {e(ico)}")
        unset = any(_is_placeholder(d[k]) for k in ("OPERATOR_LEGAL_ADDRESS", "OPERATOR_LEGAL_TRADING_NAME", "OPERATOR_LEGAL_COMPANY_NO", "OPERATOR_LEGAL_VAT_NO"))
        return "; ".join(bits) + (f". Other business details on request, contact <a href='mailto:{e(ON_REQUEST_EMAIL)}'>{e(ON_REQUEST_EMAIL)}</a>." if unset else ".")
    return (("" if _na(d["OPERATOR_LEGAL_TRADING_NAME"]) else f"trading as {_v('OPERATOR_LEGAL_TRADING_NAME')}; ")
            + f"email <a href='mailto:{e(em)}'>{e(em)}</a>; post: {_v('OPERATOR_LEGAL_ADDRESS')}"
            + ("" if _na(no) else f"; company number {_v('OPERATOR_LEGAL_COMPANY_NO')}")
            + ("" if _na(vat) else f"; VAT number {_v('OPERATOR_LEGAL_VAT_NO')}")
            + (f"; ICO registration {e(_env(ICO_ENV))}" if _env(ICO_ENV) and not _na(_env(ICO_ENV)) else "") + ".")

# CLAUDE_JUNIOR_ITEMS_d108d5db JI-01 (NJ-14): ONE list of the companies that process data for us. The Privacy "Who processes data for us"
# list and the public /subprocessors page are both built from it, so they can't drift. category: core | on_use (member_connected is
# generated from the connector registry below). `active` says whether that on-use processor is switched on on this server.
HOSTING_REGION = "United States (Oregon)"   # JI-02: Render region of this service; OPERATOR_HOSTING_REGION overrides it
def hosting_region():
    v = _env(HOSTING_ENV)
    v = re.sub(r"(?i)^the\s+", "", v or "").strip()   # the sentence already says "in the ..."
    return v[:120] if v and not _is_placeholder(v) else HOSTING_REGION

def backup_provider():
    """The off-site backup storage provider, named from the configured endpoint host (never invented)."""
    from urllib.parse import urlsplit
    host = (urlsplit(_env("OPERATOR_OFFSITE_S3_ENDPOINT")).hostname or "").lower()
    if not host: return None
    for suffix, name in (("r2.cloudflarestorage.com", "Cloudflare R2"), ("backblazeb2.com", "Backblaze B2"), ("amazonaws.com", "AWS S3"),
                         ("wasabisys.com", "Wasabi"), ("digitaloceanspaces.com", "DigitalOcean Spaces")):
        if host == suffix or host.endswith("." + suffix): return name
    return host

def _offsite_on():
    try:
        from . import offsite_backup
        return offsite_backup.configured()
    except Exception: return False

def _sentry_on(): return bool(_env("OPERATOR_SENTRY_DSN") or _env("SENTRY_DSN"))

def _twilio_on():
    if _env("OPERATOR_TWILIO_ACCOUNT_SID") or _env("TWILIO_ACCOUNT_SID"): return True
    try:
        from . import connections
        with db.use(db.DB): return bool(connections.has("sms"))
    except Exception: return False

SUBPROCESSORS = [
    {"company": "Render Services, Inc.", "purpose": "Hosting and the database", "data": "All workspace data", "location": "United States (Oregon)", "category": "core"},
    {"company": "xAI Corp.", "purpose": "the language model that drafts answers, copy and reports", "data": "What you type and the context needed to answer it", "location": "United States", "category": "core"},
    {"company": "Twilio SendGrid", "purpose": "Transactional email (sign-in, receipts, messages you approve)", "data": "Recipient address and the message", "location": "United States", "category": "core"},
    {"company": "Cloudflare, Inc.", "purpose": "DNS, network protection and inbound email routing", "data": "Network data (IP address, request) and inbound email", "location": "Global / United States", "category": "core"},
    {"company": "Stripe", "purpose": "Payments, subscriptions, invoices and tax", "data": "Billing details (we never see your full card number)", "location": "Ireland / United States", "category": "core"},
    {"company": "Brave Software, Inc.", "purpose": "Web search for public business profiles (lead search)", "data": "The search words; no member personal data", "location": "United States", "category": "core"},
    {"company": "Google LLC", "purpose": "\u201cContinue with Google\u201d sign-in", "data": "Your name and email from Google", "location": "United States", "category": "core"},
    {"company": "Higgsfield", "purpose": "Image and video generation, only when you ask for creatives", "data": "The creative brief", "location": "United States", "category": "on_use"},
    {"company": "LiveKit", "purpose": "Live audio and video calls, only when you start a call", "data": "Call audio and video in transit", "location": "United States", "category": "on_use"},
    {"company": "ElevenLabs", "purpose": "Voice, only if you choose an ElevenLabs voice (the text to be spoken is sent to it)", "data": "The text to be spoken", "location": "United States", "category": "on_use"},
    {"company": "Telegram", "purpose": "Alerts to the platform owner only", "data": "Operational alerts (no member content)", "location": "Global", "category": "on_use"},
    {"company": "Slack", "purpose": "Messages to your Slack, when you connect it", "data": "What you ask the app to post", "location": "United States", "category": "on_use"},
    {"company": "Twilio", "purpose": "Text messages (SMS), once switched on", "data": "Recipient number and the message", "location": "United States", "category": "on_use", "active": _twilio_on},
    {"company": "Sentry", "purpose": "Error reports, once error tracking is switched on", "data": "Technical error details", "location": "United States", "category": "on_use", "active": _sentry_on},
    {"company": "backup", "purpose": "Encrypted off-site backups, once configured", "data": "Encrypted database backups", "location": "Depends on the storage region", "category": "on_use", "active": _offsite_on},
]
def _commas():
    from . import whop_billing
    return whop_billing.provider() == "commas"


def _billing_notice():
    if _commas():
        return "Commas processes new MBang AI purchases on its hosted checkout. We receive the order reference, payment status and subscription details. We do not receive your full card number."
    return "Your payment provider handles your card details on its hosted checkout."


def _speech_notice():
    return ("If you use chat voice or send audio for transcription, xAI may process the recording or the text to read aloud. "
            "If you choose browser dictation or playback, your device or browser provider may process the audio or text. "
            "Browser dictation puts words in your draft for review. "
            "If you choose an ElevenLabs voice, the text to be spoken is sent to ElevenLabs.")


def subprocessors():
    out = []
    for s in SUBPROCESSORS:
        d = {k: v for k, v in s.items() if k != "active"}
        fn = s.get("active")
        d["active"] = True if fn is None else bool(fn())
        if s["company"] == "Stripe" and _commas():
            d.update(purpose="Earlier Stripe purchases and related records", category="on_use")
            out.append({"company": "Commas (FanBasis)", "purpose": "Hosted checkout for new MBang AI purchases",
                        "data": "Payment details entered at checkout, order reference, amount and subscription details",
                        "location": "United States", "category": "on_use", "active": True})
        if s["company"] == "xAI Corp.":
            d["data"] += ". Audio or text when you use chat voice or send a recording for transcription."
        if s["company"] == "backup":
            bp = backup_provider() if d["active"] else None
            d["company"] = f"Backup storage ({bp})" if bp else "Backup storage (not configured)"
        out.append(d)
    return out

def member_connected():
    """JI-01: services a member connects themselves (not our subprocessors), generated from the connector registry."""
    from . import oauth_connect
    return sorted(((k, v.get("label") or k) for k, v in oauth_connect.PROV.items()), key=lambda x: x[1].lower())

def _processors():
    e = html.escape
    items = "".join(f"<li data-sp='{e(s['company'])}'><b>{e(s['company'])}</b> ({e(s['purpose'])}{'' if s['active'] else '; not active on this server'}).</li>"
                    for s in subprocessors())
    stt = f"<li>{e(_speech_notice())}</li>"
    return (f"<ul>{items}{stt}<li>The services you connect yourself (for example Meta, Google, Microsoft, TikTok, GoHighLevel, Calendly, Slack), which "
            "receive only what you ask the app to send them.</li></ul><p>The full list, with what each one receives and where, is on the "
            "<a href='/subprocessors'>Subprocessors</a> page.</p>")

EXPORT_PARTS = ("tables", "agent_memory", "notifications", "schedules", "playbooks", "sites", "manifest.json")
EXPORT_TEXT = ("The workspace owner can download everything the workspace holds at any time in Settings \u2192 Privacy &amp; data \u2192 Download. "
               "The file is a ZIP of machine-readable JSON files (one per data table, plus your saved memory, notifications, schedules, playbooks "
               "and the pages the app built for you, with a manifest). Passwords, sign-in sessions and connected-app tokens are never included.")

def _backup_days():
    if not _offsite_on(): return None
    try: return max(1, int(_env("OPERATOR_OFFSITE_KEEP", "14")))
    except ValueError: return 14

def deletion_text():
    n = _backup_days()
    return ("When you close your account or ask us to delete your data, we delete the workspace from our live systems within 30 days. "
            + (f"Encrypted backups are kept for up to {n} days and then overwritten. " if n else "")
            + "Invoices and payment records are kept for 6 years because the law requires it. Disconnecting a service deletes its stored token immediately.")

def transfers_text():
    return (f"Your workspace data is stored on servers run by Render in the {e_(hosting_region())}. Some of our other providers also process data in "
            "the United States (see <a href='/subprocessors'>Subprocessors</a>). Transfers out of the UK and EEA rely on the UK International "
            "Data Transfer Addendum or the EU Standard Contractual Clauses.")

def e_(v): return html.escape(str(v))

def _lead_search_notice():
    em = html.escape(details().get("OPERATOR_SUPPORT_EMAIL") or SUPPORT_EMAIL_DEFAULT)
    return ("<h2>Lead search</h2><p>MBang AI helps members find businesses that publicly advertise services. We use only public business information "
            "(such as a business name, public profile and public contact route), note where and when it was found, and let members choose whether "
            "to contact a business. Every first message says how to opt out, and we stop all contact from every MBang AI workspace as soon as someone "
            f"asks. To object, email <a href='mailto:{em}'>{em}</a>.</p>")

GOOGLE_POLICY_URL = "https://developers.google.com/terms/api-services-user-data-policy"
GOOGLE_PERMISSIONS_URL = "https://myaccount.google.com/connections"
# t943u: Google OAuth verification. The Google user data section and the pre-consent notice (api_oauth /api/oauth/google/notice) are both
# built from google_areas(), whose permission column is read from oauth_connect.GOOGLE_SCOPES, so the disclosure can't drift from the code.
def _gs(aid):
    """Short names of the Google scopes an area requests (oauth_connect.GOOGLE_SCOPES), so this page always matches the code."""
    from . import oauth_connect as oc
    return [x.rsplit("/", 1)[-1] for x in oc.GOOGLE_SCOPES.get(aid) or []]

def google_areas():
    """(area id, feature, Google permissions, what MBang AI accesses and does, what it keeps). Wording depends on the scopes actually requested:
    a narrower claim ("cannot read your email", "only files it created") is only made when the narrow scope is the one in use."""
    cal, gm, sh = _gs("booking"), _gs("email_send"), _gs("sheets")
    cal_read = ("the events on calendars you own" if "calendar.events.owned" in cal else "your calendar events")
    gm_use = ("Sends the emails you approve from your Gmail address. It cannot read, search, label or delete your email." if gm == ["gmail.send"] else
              "Sends the emails you approve from your Gmail address, and checks message headers (sender and subject) for unsubscribe requests and bounces "
              "so nobody is emailed again after saying stop.")
    sh_use = ("Creates one 'MBang AI report' spreadsheet in your Google Drive and adds rows to it when you ask for a report. It can only open files "
              "it created, not the rest of your Drive." if sh == ["drive.file"] else
              "Creates one 'MBang AI report' spreadsheet in your Google Drive (or uses the one you name) and adds rows to it when you ask for a report.")
    return [
        ("signin", "Sign in with Google", ["openid", "email", "profile"],
         "Your Google account ID, email address, name and profile picture, used only to sign you in and to show which Google account is connected.",
         "Your email address and name on your account, and your Google account ID so only that Google account can sign in as you."),
        ("booking", "Google Calendar (booking calls)", cal,
         (f"Your busy times (start and end only) so it only offers free slots, and {cal_read} when you ask what is on your calendar. "
          "After you approve, it creates, moves or cancels the call on your calendar and Google emails the invite to your guest."),
         "The ID, time and guest email of each call it booked for you. Calendar details shown in a chat are saved with that chat."),
        ("email_send", "Gmail (sending email)", gm, gm_use,
         "A record of each email you approved: recipient, subject, text, time and the message ID Gmail returns."),
        ("sheets", "Google Sheets reports", sh, sh_use, "The ID of the report spreadsheet."),
        ("google_ads", "Google Ads", _gs("google_ads"),
         ("Reads your ad accounts, campaigns and results to report on them. After you approve each change it creates campaigns (paused until you "
          "switch them on), pauses them or changes a budget, inside the caps you set."),
         "Account and campaign IDs, the changes you approved, and the results in reports you asked for."),
    ]

def _google_section():
    e = html.escape
    rows = "".join(f"<tr data-google-area='{e(aid)}'><td>{e(a)}</td><td><code>{e(', '.join(sc))}</code></td><td>{e(use)}</td><td>{e(keep)}</td></tr>"
                   for aid, a, sc, use, keep in google_areas())
    return f"""<h2 id='google-user-data'>Google user data</h2>
<p>You choose which Google features to connect, one at a time, in <b>Connections</b>. Before Google's permission screen opens, MBang AI tells you
what it will access and why. It only asks for the permissions below, and only for the feature you're connecting.</p>
<table><tr><th>Feature</th><th>Google permission</th><th>What MBang AI accesses and does</th><th>What it keeps</th></tr>{rows}</table>
<p><b>How it's used.</b> Google user data is used only to provide the features above, which you can see and control in the app. Anything that
sends to another person, publishes, or spends money waits for your approval first. We don't use Google user data for advertising, we don't sell it,
we don't use it to judge creditworthiness, and we don't let anyone else use it for those things.</p>
<p><b>AI processing.</b> When you ask MBang AI about your Google data (for example "what's on my calendar this week" or "how are my Google Ads
doing"), the relevant details are sent to the language model provider listed below, only to write the answer you asked for. Google user data is
never used to create, train or improve any general AI or machine-learning model, ours or anyone else's.</p>
<p><b>Sharing.</b> Google user data is shared only with the service providers that run MBang AI for you (hosting and the language model provider
listed below), only to provide these features, and otherwise only if the law requires it, to investigate abuse or security problems, or as part of a
merger or sale of the business after asking for your explicit consent.</p>
<p><b>People.</b> Our staff don't read your Google user data unless you ask us to and agree to it for a specific item (for example a support
request), it's needed for security (such as investigating abuse or a bug), or the law requires it.</p>
<p><b>Storage and security.</b> Google access tokens are encrypted at rest with a per-workspace key and are never shown to you or anyone else.
Data is sent over HTTPS and stored on our hosting provider's servers in the {e(hosting_region())}.</p>
<p><b>Deleting it.</b> Disconnect a Google feature in <b>Connections</b> and its token is deleted straight away. When you disconnect the last Google
feature, MBang AI also revokes its access at Google. You can also remove access at any time at
<a href='{GOOGLE_PERMISSIONS_URL}'>myaccount.google.com/connections</a>. To delete the records listed above, delete your workspace or ask us
(see <a href='/data-deletion'>Data deletion</a>). We delete them within 30 days.</p>
<p><b>Limited Use.</b> MBang AI's use and transfer to any other app of information received from Google APIs will adhere to the
<a href='{GOOGLE_POLICY_URL}'>Google API Services User Data Policy</a>, including the Limited Use requirements.</p>"""

@router.get("/privacy", include_in_schema=False)
def privacy():
    from . import billing_state as BS
    return _page("Privacy Policy", f"""
<p>MBang AI is a business assistant for coaches and small agencies. This policy explains what data the app handles, why, and your rights. The data controller is {_party()}. Contact: {_contact()}</p>
<h2>What we collect</h2>
<ul><li><b>Account data</b>: your name, login email or username and a salted password hash; session tokens; which version of the terms you accepted.</li>
<li><b>Workspace content</b>: what you type into the app, files you upload, leads and contacts you add, drafts, approvals and an audit log of actions.</li>
<li><b>Connected accounts</b>: when you connect a service (for example Meta, Google, TikTok, GoHighLevel, Stripe, a mailbox), its access token or key. Tokens are stored encrypted per workspace and are never shown back to you or anyone else.</li>
<li><b>Advertising data you authorise</b>: if you connect Meta, Google Ads or TikTok, the app reads your ad accounts, campaigns, ad sets, ads, Pages and performance insights so it can report results and, only after you approve each change, create, pause or edit ads. Spending money or publishing always waits for your explicit approval unless you turn on a standing permission with a daily cap.</li>
<li><b>Calls and voice</b>: only if you use calls or voice features, the audio is processed to produce transcripts and replies.</li>
<li><b>Billing</b>: your plan, credit balance and history, and invoices. {_billing_notice()}</li>
<li><b>Abuse prevention</b>: to stop free credits being claimed twice, we keep one-way keyed hashes (not the raw values) of the email, phone, card fingerprint, device and network range used.</li>
<li><b>Technical data</b>: basic server logs (time, path, status code) for security and reliability.</li></ul>
<h2>Why, and the lawful basis (UK GDPR / EU GDPR)</h2>
<ul><li>Running the service you signed up for: <b>contract</b>.</li><li>Billing records and tax: <b>legal obligation</b>.</li>
<li>Security, fraud and abuse prevention: <b>legitimate interests</b>.</li><li>Optional ad measurement on members' published pages: <b>consent</b>, which can be withdrawn at any time.</li></ul>
<h2>What we don't do</h2>
<ul><li>We don't sell personal data or use your connected-account data for advertising.</li>
<li>We don't use data from Meta, Google or TikTok APIs for anything other than the features you use in your own workspace, and we don't transfer it to data brokers.</li>
<li>Google user data is handled in line with the Google API Services User Data Policy, including its Limited Use requirements (see <a href='#google-user-data'>Google user data</a> below).</li></ul>
{_google_section()}
<h2>Who processes data for us</h2>{_processors()}
{_lead_search_notice()}
<h2>International transfers</h2><p>{transfers_text()}</p>
<h2>How long we keep it</h2>
<p>Workspace data is kept while your account is active. If a paid plan ends because payment failed, your data is kept for {BS.DATA_KEEP_DAYS} days so that paying restores everything, and then it is reviewed for deletion. {deletion_text()}</p>
<h2>Your rights</h2>
<p>{EXPORT_TEXT} The owner can also request deletion there. You can also ask to access, correct, export or delete your data, object to processing, or withdraw consent, by emailing us (above). You can also complain to the Information Commissioner's Office (ico.org.uk). See <a href='/data-deletion'>Data deletion</a> for how to delete, and the <a href='/support'>Support</a> page for help.</p>
<h2>Cookies</h2><p>See the <a href='/cookies'>Cookie Policy</a>.</p>
<h2>Children</h2><p>MBang AI is for businesses and is not meant for anyone under 18.</p>
<h2>Security</h2>
<p>Connection secrets are encrypted at rest with a per-workspace key; workspaces are isolated from each other; every outgoing action is logged.</p>
<h2>Changes</h2><p>We'll update the version and date above and tell active users in the app about material changes.</p>""", "privacy", "How MBang AI collects, uses, stores and deletes your data, who processes it, and your rights under UK GDPR.")

@router.get("/subprocessors", include_in_schema=False)
def subprocessors_page():
    e = html.escape
    def row(s):
        state = "active" if s["active"] else "not active"
        return (f"<tr data-sp='{e(s['company'])}'><td>{e(s['company'])}</td><td>{e(s['purpose'])}</td><td>{e(s['data'])}</td>"
                f"<td>{e(s['location'])}</td><td>{state}</td></tr>")
    sp = subprocessors()
    head = "<tr><th>Company</th><th>What for</th><th>What it receives</th><th>Where</th><th>On this server</th></tr>"
    core = "".join(row(s) for s in sp if s["category"] == "core"); on = "".join(row(s) for s in sp if s["category"] == "on_use")
    mc = "".join(f"<li data-mc='{e(k)}'>{e(label)}</li>" for k, label in member_connected())
    return _page("Subprocessors", f"""
<p>We use the companies below to run MBang AI. Each is bound by a data-processing agreement and handles only the data needed for its job. We will update this page at least 30 days before adding a new core subprocessor. Last updated {UPDATED}.</p>
<p>Your workspace data is stored on servers run by Render in the {e(hosting_region())}.</p>
<h2>Core</h2><div class='tw'><table>{head}{core}</table></div>
<h2>Only when used</h2><div class='tw'><table>{head}{on}</table></div>
<p>{e(_speech_notice())}</p>
<h2>Services you connect yourself</h2><p>These are not our subprocessors: you connect them to your own workspace and they receive only what you ask the app to send. Listed for transparency.</p><ul>{mc}</ul>
<p>Questions: {_contact()}</p>""", "subprocessors", "The companies that process data for MBang AI, what each one receives and where.")

@router.get("/terms", include_in_schema=False)
def terms():
    d = details(); e = html.escape
    return _page("Terms of Service", f"""
<p>These terms are an agreement between you and {_party()}{_addr_clause()} for use of MBang AI. Contact: {_contact()}</p>
<h2>The service</h2><p>MBang AI drafts content, analyses results and, when you connect your own accounts and approve, takes actions in them (for example launching or pausing ads). You stay responsible for your accounts, your ad spend, your content and compliance with each platform's policies.</p>
<h2>Accounts and eligibility</h2><p>You must be 18 or over and using MBang AI for a business. Keep your login safe; you are responsible for what happens in your workspace.</p>
<h2>Your content</h2><p>You own what you put in and what the app makes for you. You give us permission to store and process it only to run the service for you.</p>
<h2>AI output</h2><p>AI output can be wrong. Review everything before you publish, send or rely on it. Coaching answers are grounded in the programme's method where it covers your question and say so when it doesn't; they are not the words of any real person. See the <a href='/ai-disclaimer'>AI Disclaimer</a>.</p>
<h2>Approvals and spend</h2><p>Actions that send messages, publish, or spend money wait for your approval, unless you turn on a standing permission with a cap you set. You are responsible for what you approve. You can switch any connection off or disconnect it at any time.</p>
<h2>No guarantees of results</h2><p>We make no income claims. We don't promise any income, sales, leads or advertising results.</p>
<h2>Acceptable use</h2><p>Follow the <a href='/acceptable-use'>Acceptable Use Policy</a>. Don't use the service to send spam, impersonate anyone, mislead people, break the law or breach any connected platform's terms.</p>
<h2>Connected services</h2><p>Services you connect (Meta, Google, Stripe and others) have their own terms, which apply to your use of them. How MBang AI handles data from a connected Google account is set out in the <a href='/privacy#google-user-data'>Privacy Policy</a>.</p>
<h2>Membership, renewal and cancelling</h2><p>The MBang AI membership is {e(_membership_line())}, as shown on <a href='/pricing'>Pricing</a>. You get {e(_membership_credits())}. New members get a 7-day free trial, then $297/mo or $2,497/yr. A card is required at checkout. The trial includes 5,000 credits and unlocks 50,000 a month once billed. Checkout is hosted by Commas. After the trial it renews automatically at the end of each monthly or yearly period, at the price you signed up for, until you cancel. Cancel before the trial ends to avoid the first charge. Cancel any time in Billing: cancelling stops the next renewal and you keep access until the end of the period you've paid for, or until the trial ends if you have not been charged yet. Features marked "Coming soon" in the app are not part of what you pay for until they are switched on.</p>
<h2>Plans, credits and billing</h2><p>Prices, what each plan includes and the billing period are shown before you pay. Usage is paid for in credits. New memberships, credit packs and Studio Video Ads are paid on the Commas hosted checkout. We receive the order reference, payment status and subscription details, never your full card number. Cancellation, refunds, expiry, automatic top-up and failed payments are explained in <a href='/refunds'>Refunds and Credits</a>. Third-party costs (ad spend you approve in your own ad accounts) are billed by those providers.</p>
<h2>Suspension and ending</h2><p>You can stop using the service and delete your data at any time (<a href='/data-deletion'>how</a>). We may suspend or close accounts that break these terms, and we'll tell you why unless the law stops us.</p>
<h2>Liability</h2><p>Nothing here limits liability that can't be limited by law. Otherwise our total liability is limited to the fees you paid us in the 12 months before the claim.</p>
<h2>Changes</h2><p>We'll tell you in the app before material changes take effect; the version you accepted is kept with your account.</p>
<h2>Law</h2><p>These terms are governed by the laws of {e(d['OPERATOR_LEGAL_COUNTRY'])}.</p>""", "terms", "The terms for using MBang AI: accounts, credits, approvals, acceptable use, liability and cancelling.")

@router.get("/refunds", include_in_schema=False)
def refunds():
    """Exactly the rules the billing code enforces (price_book, billing_ops, billing_state, auto_refill): nothing more or less generous."""
    from . import price_book, billing_ops, billing_state as BS, auto_refill
    b = price_book.current(); months = round(int(b.get("topup_expiry_days", 365)) / 30.4)
    roll = max([int(f.get("rollover_pct") or 0) for f in (b.get("plan_features") or {}).values()] or [50])
    e = html.escape; rd = billing_ops.REFUND_DAYS
    return _page("Refunds and Credits", f"""
<p>This page explains cancelling, refunds and how credits work. Contact: {_contact()}</p>
<h2>Membership price</h2><p id='refund-membership'>The MBang AI membership is {e(_membership_line())}, in US dollars. You get {e(_membership_credits())}. New members start with a 7-day free trial, then $297/mo or $2,497/yr. Card required. Auto-renews after 7 days unless canceled before the trial ends. The trial includes 5,000 credits and unlocks 50,000 a month once billed. Monthly renews every month and yearly renews every year, until you cancel. Payment is taken on the Commas hosted checkout.</p>
<h2>Cancel any time</h2><p>Cancel in Billing (Manage billing). During the 7-day free trial, cancel before the trial ends and you will not be charged; access ends when the trial ends. After you have been charged, cancelling takes effect at the end of the period you've already paid for (the month, or the year on yearly); you keep your plan and credits until then and we don't charge again.</p>
<h2>Cooling-off</h2><p>If you buy as a consumer you can cancel within <span id='refund-days'>{rd}</span> days of starting a plan or buying a pack and get the price back, less the value of credits you have already used. By using credits during those {rd} days you ask us to start the service straight away.</p>
<h2>How a refund is applied</h2><p>Ask us at the contact above, or use the Commas receipt for that payment. When Commas confirms a full refund of a membership, credit pack or Studio Video Ads purchase, we take back the access that payment granted: the membership ends, unused credits from that pack are removed, and unused video grants from that purchase are removed. Credits or videos you have already used cannot be restored. A partial refund is reviewed before any access change.</p>
<h2>Credit packs</h2><ul><li>An unused pack can be refunded in full within {rd} days of purchase.</li><li>Credits that have been used can't be refunded.</li>
<li>Top-up credits expire <span id='topup-months'>{months}</span> months after purchase. The expiry date is on your receipt and in your history. The oldest credits are used first.</li></ul>
<h2>Monthly allowance</h2><p>Your plan's credits are added each billing cycle. Up to <span id='rollover-pct'>{roll}</span>% of an unused allowance rolls over once and expires at the end of the next cycle. The Free plan has no rollover. Welcome credits expire 30 days after they are added.</p>
<h2>Automatic top-up</h2><p>Off unless you turn it on. When you do, you agree to this text, which we store with the time and connection it came from:</p>
<blockquote>{e(auto_refill.CONSENT_DESCRIBED)}</blockquote><p>Turn it off in Billing with one click; it stops immediately. If your bank asks to confirm a payment we ask you first and charge nothing until you do. After two declined payments in a row it turns itself off and we tell you.</p>
<h2>Price changes</h2><p>We give at least 30 days' notice before a plan price changes for existing subscribers; your price stays until your first renewal at least 30 days after the notice. Changes to the credits an action costs need 14 days' notice. Founding prices don't go up while your subscription stays active without a break.</p>
<h2>Failed payments</h2><p>If a payment fails your credits keep working while the card is retried for about {BS.PAST_DUE_DAYS} days, then {BS.GRACE_DAYS} more days of grace. After that the workspace moves to the Free plan. Your data is kept for {BS.DATA_KEEP_DAYS} days and live pages stay up for {BS.FUNNELS_LIVE_DAYS} days, then show a "paused" page. Paying restores everything.</p>
<h2>Disputes</h2><p>If you dispute a card payment with your bank, paid actions are paused until the dispute is resolved.</p>
<h2>VAT and sales tax</h2><p>Prices exclude VAT and sales tax. Where it applies, tax is calculated for your billing address and added at checkout. Business customers can add a tax ID.</p>""", "refunds", "How MBang AI credits work, when unused credits roll over, and how refunds are handled.")

def _membership_line():
    from . import price_book
    return price_book.membership_price_line()


def _membership_credits():
    from . import price_book
    return price_book.membership_credits_line() or "the monthly credit allowance shown on Pricing"


@router.get("/dpa", include_in_schema=False)
def dpa():
    """launch-push (gap A8/C13): the data processing terms that apply when a member's workspace holds personal data about THEIR clients and
    leads. Business details come from the same settings as every legal page (placeholders and the draft banner until Junior gives them)."""
    return _page("Data Processing Agreement", f"""
<p>This Data Processing Agreement ("DPA") forms part of the <a href='/terms'>Terms of Service</a> between you (the "customer") and {_party()}{_addr_clause()} for MBang AI. It applies when you put personal data about other people (your clients, leads, contacts or team) into MBang AI. Contact: {_contact()}</p>
<h2>Roles</h2><p>For personal data about the people in your workspace, you are the controller and we are your processor. For your own account details (name, email, billing) we are the controller, as described in the <a href='/privacy'>Privacy Policy</a>.</p>
<h2>What we process and why</h2><p>Contact details, messages, call recordings and transcripts, notes, lead and pipeline records, files and anything else you add, only to run MBang AI for you: storing it, answering your questions, drafting and, when you approve, sending or publishing through the accounts you connect. We keep it for as long as your workspace exists, then delete it as set out in <a href='/data-deletion'>Data Deletion</a>.</p>
<h2>Our commitments</h2><ul>
<li>We process the data only on your documented instructions (your use of the app and its settings), unless the law requires otherwise, in which case we tell you first where we lawfully can.</li>
<li>Everyone who can access it is bound by confidentiality.</li>
<li>We keep appropriate technical and organisational security measures: encryption in transit, encrypted storage of connected-account tokens, a separate database per workspace, and access limited to the people who run the service.</li>
<li>We use only the subprocessors listed on <a href='/subprocessors'>Subprocessors</a>, each under written terms at least as protective as these, and give at least 30 days' notice before adding a new core one so you can object.</li>
<li>We help you answer requests from people exercising their data-protection rights, and with security, breach notification, impact assessments and consultations where they relate to our processing.</li>
<li>We tell you without undue delay after becoming aware of a personal data breach affecting your data.</li>
<li>At the end of the service we delete your data (or return it, using the export in Settings), unless the law requires us to keep it.</li>
<li>We make available the information needed to show we meet these terms, and allow reasonable audits on notice.</li>
</ul>
<h2>International transfers</h2><p>{transfers_text()}</p>
<h2>Your commitments</h2><p>You have a lawful basis to put the data into MBang AI and to ask us to contact the people concerned, and you have given them any notices the law requires.</p>
<h2>Order of precedence</h2><p>If this DPA and the Terms conflict about personal data, this DPA wins. The UK GDPR and, where it applies, the EU GDPR Article 28 terms are incorporated by this DPA.</p>""", "dpa", "How MBang AI processes personal data on your behalf: roles, security, subprocessors, breaches and deletion.")


@router.get("/acceptable-use", include_in_schema=False)
def acceptable_use():
    return _page("Acceptable Use Policy", f"""
<p>You may not use MBang AI, or pages and messages made with it, to:</p>
<ul><li>send spam or unsolicited bulk messages, or message people who haven't agreed to hear from you;</li>
<li>impersonate any real person or business, including the people who teach the programme, in copy, voice, images, video or sender name;</li>
<li>use anyone's likeness (face or voice) without their recorded consent;</li>
<li>publish fake testimonials, invented results, income claims, fake reviews, fake scarcity or countdown timers that don't point at a real deadline;</li>
<li>scrape websites in breach of their terms or robots.txt, or log in to other people's accounts;</li>
<li>break the law, infringe copyright or trademarks, or publish illegal or hateful content;</li>
<li>upload or publish material you do not have the rights to. If you believe your copyright has been infringed, email us with the page address, the work concerned and your contact details;</li>
<li>break the policies of the ad platforms and services you connect.</li></ul>
<h2>Enforcement</h2><p>We may remove content, pause publishing or sending, or suspend or close accounts that break this policy.</p>
<h2>Report abuse</h2><p>Contact us ({_contact()}) with the page address or message and what's wrong.</p>""", "acceptable-use", "What you may and may not use MBang AI for, including no spam, impersonation or false income claims.")

# Cookies and storage keys the app and the pages it publishes really set (scan: operator_ai/*.py set_cookie, web/src localStorage).
COOKIES = [("opai_session", "Cookie", "Keeps you signed in to the app", "Strictly necessary", "Session, or until sign-out if you choose to stay signed in"),
           ("opai_known", "Cookie", "Marks a device you have signed in on before, so someone else's wrong password guesses can't lock you out on it", "Strictly necessary", "180 days (until you close the browser if \"keep me signed in\" is off)"),
           ("opai_csrf", "Cookie", "A random value the app repeats with every change you make, so another website can't act as you while you are signed in", "Strictly necessary", "30 days"),
           ("members-only page login (per published site)", "Cookie", "Signs a visitor in to a member's members-only page", "Strictly necessary", "Up to 30 days"),
           ("trk_&lt;site&gt;", "Cookie", "Remembers a visitor's yes or no to ad measurement on a member's page", "Strictly necessary (stores the choice)", "180 days"),
           ("mbai_trk", "Local storage", "The same yes or no on funnel pages", "Strictly necessary (stores the choice)", "Until cleared"),
           ("theme, nav-more, agent.speak, agent_checklist_hidden", "Local storage", "Display preferences in the app", "Strictly necessary", "Until cleared"),
           ("Meta pixel and Google Tag Manager", "Cookies set by Meta / Google", "Ad measurement on a member's own published pages", "Marketing: only after the visitor allows it", "Set by the provider")]

@router.get("/cookies", include_in_schema=False)
def cookies():
    rows = "".join(f"<tr><td>{n}</td><td>{t}</td><td>{w}</td><td>{c}</td><td>{l}</td></tr>" for n, t, w, c, l in COOKIES)
    return _page("Cookie Policy", f"""
<p>MBang AI itself uses only strictly necessary cookies and storage, so the app doesn't need to ask for consent. We count page visits without cookies or tracking identifiers. Checkout is hosted by Commas on its own site, which may set its own cookies under the Commas policy. Pages that members publish with MBang AI may use a Meta pixel or Google Tag Manager to measure their ads: those load <b>only after the visitor chooses Allow</b>, and saying no is just as easy. The choice can be changed later from the page.</p>
<div class='tw'><table><tr><th>Name</th><th>Type</th><th>What it does</th><th>Category</th><th>How long</th></tr>{rows}</table></div>
<p>Contact: {_contact()}</p>""", "cookies", "MBang AI uses one essential sign-in cookie and no analytics or advertising cookies.")

@router.get("/ai-disclaimer", include_in_schema=False)
def ai_disclaimer():
    return _page("AI Disclaimer", f"""
<p>MBang AI uses artificial intelligence to draft answers, copy, scripts, funnels, webinars, images, video and reports. Please read this before relying on anything it makes.</p>
<h2>AI output can be wrong</h2><p>AI can make mistakes, miss context or state things confidently that aren't true. Check facts, figures, names, prices and dates before you publish, send or rely on them.</p>
<h2>Not professional advice</h2><p>Nothing MBang AI produces is legal, financial, tax, medical or other professional advice. For decisions that matter, speak to a qualified professional.</p>
<h2>No promised results</h2><p>We make no income claims. Suggestions about ads, offers, funnels or sales are ideas to test, not a promise of income, leads or results.</p>
<h2>You review before anything goes out</h2><p>Messages, posts, published pages and ad spend wait for your approval unless you turn on a standing permission with a cap you set. You are responsible for what you approve and publish, and for following the rules of each platform you use.</p>
<h2>Results and earnings</h2><p>Any figure, forecast or example in the app is an illustration, not a promise of income, leads, sales or advertising results. Past results, including anyone else's, do not predict yours. See also the <a href='/terms'>Terms of Service</a>.</p>
<h2>Not a real person</h2><p>Coaching answers, voices and avatars are generated. They are not the words or likeness of any real person, and the app doesn't impersonate anyone. Answers cite programme material where it exists and say so when they have no source.</p>
<h2>Your data</h2><p>What you type and upload is sent to the AI providers listed in the <a href='/privacy'>Privacy Policy</a> only to produce your results. It isn't used to advertise to you.</p>
<p>Questions: {_contact()}</p>""", "ai-disclaimer", "MBang AI is an AI assistant, not a person. Check important answers before you act; nothing is sent without your approval.")

@router.get("/support", include_in_schema=False)
def support():
    return _page("Support", f"""
<p>Questions, problems with the app, a connected account, billing, or your data: {_contact()}</p>
<p>Tell us the login you use and what happened (page, time, and any reference code the app showed). We reply within two working days.</p>
<h2>Quick answers</h2>
<ul><li><b>Disconnect a service</b>: open its card in the app and choose Disconnect; its stored token is deleted straight away.</li>
<li><b>Nothing is sent or spent without you</b>: messages, posts and ad spend wait for your approval in the app.</li>
<li><b>Billing and refunds</b>: membership, credits and video purchases are paid on the Commas hosted checkout. See <a href='/refunds'>Refunds and Credits</a> for cancelling and refunds, or email us with the receipt reference.</li>
<li><b>Delete your data</b>: see <a href='/data-deletion'>Data deletion</a>.</li>
<li><b>Legal pages</b>: <a href='/terms'>Terms</a>, <a href='/privacy'>Privacy</a>, <a href='/dpa'>DPA</a>, <a href='/cookies'>Cookies</a>, <a href='/acceptable-use'>Acceptable use</a>, <a href='/ai-disclaimer'>AI disclaimer</a> and <a href='/subprocessors'>Subprocessors</a>.</li></ul>""", "support", "Get help with MBang AI by email at hello@mbangai.com. We reply within two working days.")

HOSTING_ENV = "OPERATOR_HOSTING_REGION"   # G13 (Junior decision): e.g. "the United States (Oregon)". Unset = neutral wording, no place named.
def _hosting_sentence():
    _env(HOSTING_ENV)
    return transfers_text()

def _self_serve_steps():
    """G13: the public page says exactly what Settings → Privacy & data does (office.export_bytes / request_delete / cancel_delete)."""
    try:
        from . import office
        cancel, erase, phrase, closes = office.CANCEL_DAYS, office.ERASE_DAYS, office.DELETE_PHRASE, office.wipe_enabled()
    except Exception: cancel, erase, phrase, closes = 7, 30, "DELETE MY ACCOUNT", False
    after = ("Your workspace closes straight away. To change your mind, contact us within the cancel window." if closes else
             f"Nothing is erased for {cancel} days: until then you can cancel it on the same card, and the workspace keeps working.")
    return (f"<h2>Do it yourself in the app (workspace owner)</h2>"
            f"<p>Open <b>Settings → Privacy &amp; data</b>. Only the owner of a workspace sees this card; team members ask their workspace owner.</p>"
            f"<ul><li><b>Download my data</b>: {EXPORT_TEXT}</li>"
            f"<li><b>Request deletion</b>: type <b>{html.escape(phrase)}</b> and confirm. You get a reference code at once. {after} "
            f"After that we complete the deletion within {erase} days of your request. You can check the reference below at any time. "
            f"{deletion_text()}</li></ul>")

@router.get("/data-deletion", include_in_schema=False)
def data_deletion_page():
    return _page("Data Deletion", f"""
<p>You can download or delete the data MBang AI holds about you. The quickest way is in the app; you can also email us.</p>
{_self_serve_steps()}
<h2>Other ways</h2>
<ol><li><b>Disconnect a service</b>: in the app open the service's card and choose Disconnect. Its stored token is deleted straight away.</li>
<li><b>Remove MBang AI from your Google account</b>: go to <a href='https://myaccount.google.com/connections'>myaccount.google.com/connections</a>, choose MBang AI and remove its access. Disconnecting the last Google feature in the app does this for you too.</li>
<li><b>Remove MBang AI from Facebook</b>: Facebook Settings → Apps and Websites → MBang AI → Remove, and tick the option to delete. Meta tells us automatically; we delete your Meta tokens and the Meta data in your workspace and give you a confirmation code you can check below.</li>
<li><b>Ask us</b>: {_contact()} Tell us the login you use; we'll confirm and delete within 30 days.</li></ol>
<h2>By email (if you can't sign in, or you're not the workspace owner)</h2>
<p>Email <a href='mailto:{ON_REQUEST_EMAIL}'>{ON_REQUEST_EMAIL}</a> from the address you sign in with and say "export my data" or "delete my
workspace". We send the export, or complete the deletion and email you a receipt, within 30 days (UK GDPR Articles 15 and 17).</p>
<h2>Where your data is kept</h2><p>{_hosting_sentence()}</p>
<h2>Check a deletion request</h2>
<form method='get' action='/data-deletion/status'><input name='code' placeholder='Confirmation code' aria-label='Confirmation code' required> <button>Check</button></form>""", "data-deletion", "How to delete your MBang AI data and connected-account tokens, and how to check a deletion request.")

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
        db.x("INSERT INTO data_deletion_requests VALUES(?,?,?,?,?,?,?)", (code, "meta_callback", subj, "deleted", f"{_pl.n(n, 'workspace')} cleared", time.time(), time.time()))
        db.audit("meta", "data_deletion_request", code, f"{_pl.n(n, 'workspace')}")
    base = (details()["OPERATOR_PUBLIC_URL"] or str(request.base_url)).rstrip("/")
    return {"url": f"{base}/data-deletion/status?code={code}", "confirmation_code": code}

@router.get("/data-deletion/status", include_in_schema=False)
def data_deletion_status(code: str = ""):
    _init(); e = html.escape
    with db.use(db.DB): r = db.q("SELECT * FROM data_deletion_requests WHERE code=?", ((code or "").strip().upper(),), one=True)
    if not r: return _page("Deletion request", f"<p>No request found for <code>{e(code)}</code>. Check the code, or contact us: {_contact()}</p>")
    when = time.strftime("%d %b %Y %H:%M UTC", time.gmtime(r["done"] or r["created"]))
    rc = None
    if r["status"] == "deleted" and r["source"] == "workspace_owner":
        try:
            from .erasure import receipt_for_request
            rc = receipt_for_request(r["code"])
        except Exception: rc = None
    st = {"deleted": "Completed: your data has been deleted." + (f" Erase receipt {e(rc)}." if rc else ""), "pending": "Requested: not erased yet. It is completed within 30 days of the request.",
          "cancelled": "Cancelled: nothing was erased."}.get(r["status"]) or f"Status: {e(r['status'])}"
    return _page("Deletion request", f"<p>Request <code>{e(r['code'])}</code>. {st} ({when}).</p>")

@router.get("/api/legal/readiness")
def legal_readiness(u=Depends(auth.require("settings"))): return readiness()

def _owner_gate():
    from fastapi import HTTPException
    from . import tenancy
    if tenancy.is_client(): raise HTTPException(403, "Not available in this workspace")

LABELS = {"legal_entity": "Legal entity", "trading_name": "Trading name", "address": "Registered or trading address",
          "company_number": "Company number (or none)", "vat_number": "VAT number (or none)", "ico_number": "ICO registration number"}

@router.get("/api/owner/legal")
def owner_legal(u=Depends(auth.require("settings"))):
    """CM d2: the owner's Legal details form: saved values, what is still missing, and whether paid checkout can open."""
    _owner_gate(); sv = _saved(); ok, miss = checkout_ready()
    vals = {f: (sv.get(f) or _env(k) or "") for k, f in OWNER_KEYS.items()}
    vals = {f: ("" if _is_placeholder(v) else v) for f, v in vals.items()}
    return {"fields": [{"key": f, "label": LABELS[f], "value": vals[f]} for f in LABELS], "missing": miss, "checkout_ready": ok,
            "reviewed": _reviewed()["solicitor_reviewed"],
            "review_note": "The legal review is recorded on the server by a person (scripts/tenant_admin.py signoff legal_reviewed_at)."}

@router.post("/api/owner/legal")
def owner_legal_save(p: dict = Body(default={}), u=Depends(auth.require("settings"))):
    _owner_gate()
    from . import settings
    p = p or {}; sv = dict(_saved())
    for f in LABELS:
        if f in p: sv[f] = str(p.get(f) or "").strip()[:300]
    with db.use(db.DB): settings.put(SETTING, sv, by=(u or {}).get("username") or "owner")
    return owner_legal(u)

@router.get("/api/legal/business")
def legal_business():
    """J2: the business details the public footer shows, only the ones that are really set (they are public on every legal page anyway).
    No secrets, no placeholders. `draft` stays true until every detail is set (the legal pages keep the draft banner meanwhile)."""
    d = details(); out = {}
    for k, key in (("OPERATOR_LEGAL_TRADING_NAME", "trading_name"), ("OPERATOR_LEGAL_ENTITY", "entity"), ("OPERATOR_LEGAL_ADDRESS", "address"),
                   ("OPERATOR_LEGAL_COMPANY_NO", "company_number"), ("OPERATOR_LEGAL_VAT_NO", "vat_number")):
        v = d.get(k) or ""
        if not _is_placeholder(v) and not _na(v): out[key] = v[:200]
    return {**out, "draft": not readiness()["ready"]}
