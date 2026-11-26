"""Launch package G: one read-only production readiness report, shared by GET /api/owner/launch/readiness (owner only) and
scripts/prod_readiness.py. It changes nothing, calls no provider (a live-mode Stripe check is NOT allowed, so the Stripe account
is "unknown, confirm in dashboard" until a human records it with scripts/tenant_admin.py signoff), and prints env var NAMES only.

ready is True only when every blocking item passes. While any legal placeholder remains it is always False."""
from __future__ import annotations
import os, re, time
from pathlib import Path
from . import config, db

ROOT = Path(__file__).resolve().parent.parent
GATED_NAMES = ("OPERATOR_ENV", "OPERATOR_CREDITS_STRIPE_LIVE", "OPERATOR_SQUARE_MODE", "OPERATOR_PAYPAL_MODE", "OPERATOR_QUICKBOOKS_MODE",
               "OPERATOR_TIKTOK_CONTENT_MODE")
SANDBOX_DEFAULTS = {"OPERATOR_SQUARE_MODE": ("", "sandbox"), "OPERATOR_PAYPAL_MODE": ("", "sandbox"), "OPERATOR_QUICKBOOKS_MODE": ("", "sandbox"),
                    "OPERATOR_TIKTOK_CONTENT_MODE": ("", "sandbox")}


def _item(key, label, ok, detail="", blocking=True, owner="Owner"):
    return {"key": key, "label": label, "ok": bool(ok), "status": "pass" if ok else ("fail" if blocking else "warn"),
            "detail": detail, "blocking": blocking, "owner": owner}


def _setting(name):
    try:
        from . import settings
        with db.use(db.DB): return settings.get(name, None)
    except Exception: return None


def _open_errors():
    """OPEN_ERRORS.md rows whose Status column is Open (Blocked rows name their blocker and don't count as Claude-open)."""
    try: t = (ROOT / "OPEN_ERRORS.md").read_text(encoding="utf-8")
    except OSError: return None, []
    rows = [l for l in t.splitlines() if l.startswith("| E-")]
    opened = [l.split("|")[1].strip() for l in rows if len(l.split("|")) > 6 and l.split("|")[6].strip().lower().startswith("open")]
    blocked = [l.split("|")[1].strip() for l in rows if len(l.split("|")) > 6 and l.split("|")[6].strip().lower().startswith("blocked")]
    return opened, blocked


def _latest_backup():
    bk = Path(os.environ.get("OPERATOR_BACKUP_DIR") or (ROOT / "backups"))
    try: files = sorted([p for p in bk.glob("*.tgz*") if p.is_file()], key=lambda p: p.stat().st_mtime)
    except OSError: files = []
    return (files[-1].name, (time.time() - files[-1].stat().st_mtime) / 3600) if files else (None, None)


def _e2e():
    """Package H result file (qa/e2e_launch/latest.json, written by the E2E run). Missing = not run."""
    import json
    p = ROOT / "qa" / "e2e_launch" / "latest.json"
    try: j = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError): return None
    return j


def report():
    from . import legal, credits, live_ops, ai_ledger
    items = []
    lr = legal.readiness()
    items.append(_item("legal_details", "Legal entity, address and public https URL set", lr["ready"],
                       "missing: " + ", ".join(lr["missing_env"]) if lr["missing_env"] else "set"))
    items.append(_item("legal_reviewed", "Solicitor reviewed Terms/Privacy/Refunds/AUP/Cookies", lr["solicitor_reviewed"],
                       "record with: scripts/tenant_admin.py signoff legal_reviewed_at \"<note>\" --juniors-yes \"...\""))
    items.append(_item("support_email", "OPERATOR_SUPPORT_EMAIL set in the environment", bool((os.environ.get("OPERATOR_SUPPORT_EMAIL") or "").strip()),
                       f"pages currently use the configured fallback address", blocking=False))
    from . import signup_mail as _sm   # Phase 4: sign-up email verification and password-reset links need a real mail provider
    _ms = _sm.provider_status(); _tr = _sm.transport()
    items.append(_item("signup_mail", "Sign-up verification and password-reset emails can be sent (OPERATOR_SIGNUP_MAIL=provider)",
                       _tr == "provider" and _ms["configured"],
                       "transport " + _tr + ("" if _tr == "provider" else ": no verification or reset email leaves the server")
                       + (("; missing: " + ", ".join(_ms["missing"])) if _tr == "provider" and _ms["missing"] else "")))
    _lb = _sm.link_base_status()   # F-1: names the host and a yes/no only, never a token or an env value
    items.append(_item("signup_link_base", "Sign-up email links are absolute https", _lb["absolute_https"],
                       f"sign-up link base: absolute https on {_lb['host']}" if _lb["absolute_https"] else "sign-up link base: NOT absolute https (real sends are refused)"))
    items.append(_item("optional_legal", "Company / VAT number (only if incorporated / registered)", not lr["optional_missing"],
                       ", ".join(lr["optional_missing"]) or "set", blocking=False))
    acct = _setting("stripe_account_verified_at")
    items.append(_item("stripe_account", "Stripe account verified (identity, business, bank)", bool(acct),
                       "unknown: confirm in the Stripe dashboard, then record it (no live-mode API check is allowed)"))
    items.append(_item("stripe_tax", "Stripe Tax registrations confirmed by the owner", bool(_setting("stripe_tax_confirmed_at")), "owner sign-off"))
    items.append(_item("accountant_vat", "Accountant sign-off on VAT and breakage", bool(_setting("accountant_vat_signoff_at")), "owner sign-off"))
    try: mode = credits.stripe_mode()
    except Exception as e: mode = f"unknown ({type(e).__name__})"
    items.append(_item("stripe_mode", "Stripe mode (TEST until the owner flips it)", True, f"currently {mode}", blocking=False))
    try:   # Phase 2: the price book in force (a published one on the disk wins over the defaults) must clear 4.5x everywhere
        from . import price_book
        fc = price_book.floor_check(); ver = price_book.current().get("version")
        items.append(_item("price_floor", f"Every price >= {price_book.FLOOR_MULTIPLE:g}x worst-case cost at the cheapest credit price", fc["below"] == [],
                           f"book {ver}: " + ("all clear" if not fc["below"] else "below: " + ", ".join(fc["below"]) + " (publish a newer price book from the owner page)")))
    except Exception as e:
        items.append(_item("price_floor", "Every price >= 4.5x worst-case cost", False, f"couldn't check ({type(e).__name__})"))
    b = ai_ledger.budget_status()
    items.append(_item("ai_budget", "AI budget active and non-zero", b.get("state") == "ACTIVE" and (b.get("cap_usd") or 0) > 0,
                       f"state {b.get('state')}: {b.get('reason') or 'ok'} (enabling live spend is a GATED step for the owner)"))
    name, age = _latest_backup()
    items.append(_item("backups", "A backup newer than 26 hours exists", age is not None and age < 26,
                       f"latest {name} ({age:.1f} h old)" if name else "no backup archive found in OPERATOR_BACKUP_DIR", owner="Owner / Render"))
    from . import ops_alerts as _oa   # G4: a set DSN is now actually used (built-in reporter, no SDK); an invalid one says so
    ts = _oa.tracker_status(); sk = _oa.sink_status()
    items.append(_item("error_tracker", "Error tracker configured (OPERATOR_SENTRY_DSN)", ts["configured"], ts["state"] + "; errors also go to data/logs/errors.jsonl",
                       blocking=False, owner="Ramsey"))
    items.append(_item("alert_sink", "Push alerts configured (OPERATOR_ALERT_WEBHOOK / OPERATOR_ALERT_EMAIL)", sk["configured"],
                       sk["state"] + (": " + ", ".join(sk["channels"]) if sk["channels"] else ""), blocking=False, owner="Owner"))
    try:   # JI-10 (NJ-2): the platform sending domain (names only, never a key value)
        from . import readiness as _rd
        pm = _rd.platform_mail_domain()
        items.append(_item("platform_mail_domain", f"Platform sending domain ({pm['domain']}) authenticated", pm["status"] == "ready",
                           "ready" if pm["status"] == "ready" else "BLOCKED: " + "; ".join(pm["reasons"]) + ". " + (pm["needs"] or ""), blocking=False))
    except Exception as e:
        items.append(_item("platform_mail_domain", "Platform sending domain authenticated", False, f"BLOCKED: couldn't check ({type(e).__name__})", blocking=False))
    try:   # WIRING 2026-11-23: the sandbox test accounts Autopilot may use (env NAMES only)
        from . import test_accounts as _ta
        ta = _ta.config()
        items.append(_item("sandbox_test_accounts", "Sandbox test accounts set (Meta, Google Ads manager, GoHighLevel sandbox)", ta["status"] == "ready",
                           "ready: " + ", ".join(ta["present"]) if ta["status"] == "ready" else "BLOCKED: " + ta["reason"], blocking=False, owner="Owner"))
    except Exception as e:
        items.append(_item("sandbox_test_accounts", "Sandbox test accounts set", False, f"BLOCKED: couldn't check ({type(e).__name__})", blocking=False))
    from . import offsite_backup as _ob   # G5
    oo = _ob.status()
    items.append(_item("offsite_backup", "Off-site backup copy (S3/R2/B2) configured and fresh", oo["configured"] and oo.get("fresh") is True,
                       oo["state"], blocking=False, owner="Owner"))
    opened, blocked = _open_errors()
    items.append(_item("open_errors", "OPEN_ERRORS.md has no open item", opened == [], "open: " + ", ".join(opened or []) if opened else
                       (f"blocked on a named person: {', '.join(blocked)}" if blocked else "none"), owner="Claude"))
    e2e = _e2e()
    items.append(_item("e2e", "Live end-to-end plan (package H) green", bool(e2e and e2e.get("all_green")),
                       "not run yet" if not e2e else f"{e2e.get('passed', 0)} passed, {e2e.get('failed', 0)} failed, {e2e.get('blocked', 0)} blocked", owner="Claude"))
    gated = {"OPERATOR_ENV": "production" if live_ops.production() else "not production",
             "OPERATOR_CREDITS_STRIPE_LIVE": "set" if (os.environ.get("OPERATOR_CREDITS_STRIPE_LIVE") or "").strip() else "unset",
             **{k: (os.environ.get(k) or "").strip().lower() or "default (sandbox)" for k in SANDBOX_DEFAULTS}}
    from . import price_book
    flags = {f: price_book.flag(f) for f in price_book.FLAGS}
    blockers = [i["label"] for i in items if i["blocking"] and not i["ok"]]
    return {"ready": not blockers, "blockers": blockers, "items": items, "gated_names": gated, "billing_flags": flags,
            "flipped": False, "note": "Prepared, not flipped. The owner performs every GATED step in docs/launch/PRODUCTION_FLIP.md in person.",
            "checked_at": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())}
