"""Junior's standing approval for member ad renders on Higgsfield (26 Nov 2026, 12:14 UK).

The approval itself is the reviewed, shipped file operator_ai/media_approval.json (owner-written decision recorded in the repo; no
env switch turns it on or raises a cap). It names the provider, the exact model endpoints, the per-job ceiling for each, the caps
(5 ads per member workspace per UTC day, 30 across all members per UTC day, at most N attempts per ad, a daily USD guard) and the
member price (60 credits per image or video render, the existing media_render price).

ai_ledger.check() consults this module for provider "higgsfield" BEFORE its own activation/standing logic, so every member render
is still reserved in the authoritative hash-chained ledger (health, hold, per-call ceiling, caps counted from the chain under its
file lock). Counting is per AD (the creative job id carried in the ledger binding as `ad`), not per HTTP attempt, so a quality
retry doesn't use up a member's daily allowance; attempts per ad are capped separately. Reservations that were released (refused
before render, never billed) don't count. Owner workspace renders are outside this approval (scope: member workspaces).

Names only, never a key."""
import datetime as _dt
import json
from decimal import Decimal
from pathlib import Path

FILE = Path(__file__).resolve().parent / "media_approval.json"
REQUIRED = ("id", "enabled", "approver", "approved_at", "provider", "scope", "per_member_daily_ads", "global_daily_ads",
            "max_attempts_per_ad", "daily_usd_ceiling", "member_credit_price", "models")
PROVIDER = "higgsfield"
OWNER_TENANTS = ("owner", "", "None", "system")


def _path():
    return FILE   # deliberately no env override: only a reviewed commit changes the approval (tests monkeypatch FILE)


def record():
    try: return json.loads(_path().read_text(encoding="utf-8"))
    except Exception: return None


def state():
    """ACTIVE / OFF / HELD with plain reasons."""
    rec = record()
    if rec is None: return {"state": "OFF", "reasons": ["no member media approval file"], "record": None}
    if rec.get("enabled") is not True: return {"state": "OFF", "reasons": ["member media approval switched off"], "record": rec}
    reasons = [f"media approval missing: {f}" for f in REQUIRED if rec.get(f) in (None, "", [], {})]
    if not reasons:
        if rec["provider"] != PROVIDER: reasons.append("media approval names another provider")
        if rec["scope"] != "member_workspaces": reasons.append("media approval scope must be member_workspaces")
        try:
            caps = [int(rec["per_member_daily_ads"]), int(rec["global_daily_ads"]), int(rec["max_attempts_per_ad"])]
            if any(c <= 0 for c in caps) or caps[0] > caps[1]: reasons.append("media approval caps must be positive (member cap <= global cap)")
            if not (0 < float(rec["daily_usd_ceiling"]) <= 500): reasons.append("daily_usd_ceiling must be between 0 and 500 USD")
        except (TypeError, ValueError): reasons.append("media approval caps are not numbers")
        for m, row in (rec.get("models") or {}).items():
            try:
                if not str(m).startswith("higgsfield:/") or "*" in m: reasons.append(f"model {m!r} must be a named Higgsfield endpoint")
                if not (0 < float(row["est_usd"]) <= float(row["max_cost_usd"]) <= 80): reasons.append(f"model {m!r}: 0 < est_usd <= max_cost_usd <= 80")
                if not row.get("purpose"): reasons.append(f"model {m!r}: no purpose")
            except (KeyError, TypeError, ValueError): reasons.append(f"model {m!r}: est_usd/max_cost_usd missing or not numbers")
    if reasons: return {"state": "HELD", "reasons": reasons, "record": rec}
    return {"state": "ACTIVE", "reasons": [], "record": rec}


def active(): return state()["state"] == "ACTIVE"


def approval_id(rec=None): return "media-" + str((rec or record() or {}).get("id"))


def is_member_tenant(tenant): return str(tenant or "") not in OWNER_TENANTS


def model_row(model, purpose=None):
    st = state()
    if st["state"] != "ACTIVE": return None
    row = (st["record"]["models"] or {}).get(str(model))
    if not row:
        from . import ai_ledger, higgsfield_registry
        binding = ai_ledger._BIND.get() or {}
        if binding.get("quoted_model") != model or not binding.get("ad"):
            return None
        entry = higgsfield_registry.ENTRIES.get(str(model).removeprefix("higgsfield:"))
        row = st["record"].get("quoted_models",{}).get(str(model))
        if (not entry or not row or not entry["quote_required"] or row.get("confirmation") != "exact_quote"
            or row.get("max_cost_usd") != entry["usd_max"] or ai_ledger.price_problem(model,"job")):
            return None
    if purpose is not None and str(purpose) not in [str(p) for p in row.get("purpose") or []]: return None
    return row


def estimate(model, units=1, seconds=None):
    """USD worst case for this approval's model row, or None when the approval doesn't name it."""
    row = model_row(model)
    if not row: return None
    base = Decimal(str(row["est_usd"]))
    pinned = int((row.get("params") or {}).get("duration") or 0)
    if seconds and pinned > 0 and row.get("confirmation")=="exact_quote":
        return round(float(base)*int(seconds)*int(units)/pinned, 6)
    if seconds and pinned > 0 and ("text-to-video" in str(model) or "image-to-video" in str(model)):
        base = (base / Decimal(pinned)) * Decimal(int(seconds))
    return float(base * Decimal(str(units or 1)))


def params(purpose):
    """Provider params the approval pins for a purpose (image: 2k/high; video: std 5 s silent; ugc: std 5 s with speech)."""
    st = state()
    if st["state"] != "ACTIVE": return {}
    for row in st["record"]["models"].values():
        if purpose in (row.get("purpose") or []): return dict(row.get("params") or {})
    return {}


def _today(): return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%d")


def _counted(r):
    from . import ai_ledger as L
    return L._counted_d(r)


def tally(res, tenant=None, day=None):
    """From the ledger's replayed reservations: ads today (global and for `tenant`), attempts per ad, USD today.
    A reservation counts unless it was released (refused before render: never billed)."""
    aid, day = approval_id(), day or _today()
    mine = [r for r in res.values() if r.get("approval_id") == aid and str(r.get("ts") or "")[:10] == day and r["state"] != "released"]
    ads_all, ads_t, attempts = set(), set(), {}
    usd = Decimal(0)
    for r in mine:
        ad = str(r.get("ad") or r.get("rid"))
        attempt_key = f"{ad}:{r.get('segment')}" if r.get("segment") is not None else ad
        ads_all.add(ad); attempts[attempt_key] = attempts.get(attempt_key, 0) + 1; usd += _counted(r)
        if tenant is not None and str(r.get("tenant")) == str(tenant): ads_t.add(ad)
    return {"ads_global": ads_all, "ads_tenant": ads_t, "attempts": attempts, "usd": usd}


def check(est, purpose, provider, model, tenant, member, ad, res):
    """Called by ai_ledger.check under its lock. None when this approval doesn't cover the call (the ledger's own rules then apply);
    else the approval dict (covered and within caps), or raises LedgerHeld / LedgerOverCap with a stable code and plain reason."""
    from . import ai_ledger as L
    if provider != PROVIDER or not is_member_tenant(tenant): return None
    st = state()
    if st["state"] != "ACTIVE": return None
    rec = st["record"]
    row = model_row(model, purpose)
    if not row: return None
    if est is None: raise L.LedgerHeld(f"cannot estimate the cost of this {model!r} job", "no_estimate")
    try: est = L._dx(est)
    except Exception: raise L.LedgerHeld(f"estimate {est!r} is not an amount", "no_estimate") from None
    if not est.is_finite() or est <= 0: raise L.LedgerHeld("negative, zero or non-finite estimate", "no_estimate")
    if row.get("confirmation") == "exact_quote" and est != L._dx((L._BIND.get() or {}).get("quoted_usd") or 0):
        raise L.LedgerHeld("The order differs from its confirmed price.", "no_approval")
    mc = L._dx(row["max_cost_usd"])
    if est > mc: raise L.LedgerOverCap(f"estimate ${est:.4f} exceeds the approved per-job max ${mc:.4f} for {model}", "over_call_max")
    t = tally(res, tenant)
    ad = str(ad or "")
    try:
        from . import ai_ledger as _L
        seg = (_L._BIND.get() or {}).get("segment")
    except Exception:
        seg = None
    attempt_key = f"{ad}:{seg}" if ad and seg is not None else ad
    new_ad = not ad or ad not in t["ads_global"]
    if new_ad and len(t["ads_tenant"]) >= int(rec["per_member_daily_ads"]):
        raise L.LedgerOverCap(f"this workspace has used today's {int(rec['per_member_daily_ads'])} professional renders (resets 00:00 UTC)", "over_member_daily")
    if new_ad and len(t["ads_global"]) >= int(rec["global_daily_ads"]):
        raise L.LedgerOverCap(f"today's {int(rec['global_daily_ads'])} professional renders across all members are used (resets 00:00 UTC)", "over_global_daily")
    if attempt_key and t["attempts"].get(attempt_key, 0) >= int(rec["max_attempts_per_ad"]):
        raise L.LedgerOverCap(f"this ad already used its {int(rec['max_attempts_per_ad'])} render attempts", "over_attempts")
    if t["usd"] + est > L._dx(rec["daily_usd_ceiling"]):
        raise L.LedgerOverCap(f"today's ${float(rec['daily_usd_ceiling']):.2f} render budget is used (resets 00:00 UTC)", "over_daily_usd")
    return {"id": approval_id(rec), "tenant": str(tenant), "member": str(member), "purpose": str(purpose), "provider": provider, "model": str(model),
            "max_cost_usd": float(mc), "max_total_usd": float(rec["daily_usd_ceiling"]), "standing": True, "media": True}


def usage(tenant):
    """What a member sees: today's professional renders used / left for their workspace and across the platform (no vendor names)."""
    st = state()
    if st["state"] != "ACTIVE": return {"on": False, "used": 0, "limit": 0, "left": 0, "global_left": 0, "resets": "00:00 UTC"}
    rec = st["record"]
    try:
        from . import ai_ledger as L
        with L._locked():
            res = L._state() if L.health()["ok"] else {}
    except Exception:
        res = {}
    t = tally(res, tenant)
    lim, glim = int(rec["per_member_daily_ads"]), int(rec["global_daily_ads"])
    used, gused = len(t["ads_tenant"]), len(t["ads_global"])
    return {"on": True, "used": used, "limit": lim, "left": max(0, lim - used), "global_used": gused, "global_limit": glim,
            "global_left": max(0, glim - gused), "credits_per_render": int(rec["member_credit_price"].get("credits") or 60), "resets": "00:00 UTC"}


def can_start(tenant):
    """(ok, reason_code) before a job is queued: the ledger stays the authority at reserve time (race-safe under its lock)."""
    u = usage(tenant)
    if not u["on"]: return False, "approval_off"
    if u["left"] <= 0: return False, "member_cap"
    if u["global_left"] <= 0: return False, "global_cap"
    return True, None
