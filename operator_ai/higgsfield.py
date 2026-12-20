"""Higgsfield generation layer (master prompt P7): optional, never a dependency. Builds always finish without it.
Layers on media_providers (credentials + aliases, idempotent submit through ai_ledger) and adds:
  estimate -> approval card -> reserve under caps -> submit (Idempotency-Key stored first) -> poll/webhook -> download
  immediately (outputs expire after 7 days) -> creative_gate -> tenant asset library ("AI-generated") -> settle or release;
  error classes (401/403/404/423/429/503) as friendly states; Standard Webhooks verification with dedupe;
  safety + likeness rules enforced in code (no real people except a consenting member, no fake proof imagery, no logos)."""
import base64, hashlib, hmac, json, random, re, threading, time, uuid
from pathlib import Path
from contextlib import contextmanager
import os
from . import higgsfield_models as HM
from . import media_providers as MP

API = MP.API
_LOCK = threading.Lock()
STATES = {"ok": "Media generation is ready.", "needs_key": "Higgsfield isn't connected (no API key).", "disabled": "Media generation is switched off.",
          "invalid_credentials": "Higgsfield credentials invalid.", "empty_balance": "Higgsfield balance is empty.",
          "unavailable": "Model temporarily unavailable.", "rate_limited": "Higgsfield is busy; try again shortly."}
MEMBER_FALLBACK = "Media generation is off right now; your pages use your own photos and designed layouts."


class HFError(Exception):
    def __init__(self, msg, state="error", status=None, retry_after=None, retryable=False):
        super().__init__(msg); self.state, self.status, self.retry_after, self.retryable = state, status, retry_after, retryable


def _env(n):
    from . import oauth_connect
    return oauth_connect.env(n)


def _dir():
    from .config import DATA_DIR
    d = Path(DATA_DIR) / "higgsfield"; d.mkdir(parents=True, exist_ok=True); return d


def _read(name, default):
    try: return json.loads((_dir() / name).read_text())
    except Exception: return default


def _write(name, v):
    path = _dir() / name
    tmp = path.with_suffix("." + uuid.uuid4().hex + ".tmp")
    try:
        tmp.write_text(json.dumps(v), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


@contextmanager
def _exclusive(name="state"):
    # Linux workers share the same on-disk store. Short updates share one
    # lock. Downloading a job takes only that job's lock, never the global one.
    with (_dir() / ("." + name + ".lock")).open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def _log(event, **kw):
    """Append-only event log (never reset): estimate, reserve, submit, complete, refund, cancel, failures."""
    with (_dir() / "events.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"at": time.time(), "event": event, **kw}) + "\n")


def _tenant():
    try:
        from . import tenancy
        t = tenancy.current()
        return str((t or {}).get("id") if isinstance(t, dict) else (t or "owner"))
    except Exception:
        return "owner"


def _http(method, url, **kw):
    import requests
    kw["allow_redirects"] = False
    return requests.request(method, url, timeout=kw.pop("timeout", 30), **kw)


# ---------------------------------------------------------------- state
def enabled():
    v = (_env("OPERATOR_HIGGSFIELD_ENABLED") or "").strip()
    return v != "0" and MP.configured()


def state():
    if not MP.configured(): return "needs_key"
    if (_env("OPERATOR_HIGGSFIELD_ENABLED") or "").strip() == "0": return "disabled"
    return _read("state.json", {}).get("state") or "ok"


def _set_state(s, note=""):
    _write("state.json", {"state": s, "at": time.time(), "note": note[:200]})


def usage_check():
    """Non-generating credentials check. No buyer data, usage rows, keys or account costs leave the server."""
    if not enabled():
        return {"ok": False, "state": state()}
    now = time.time()
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    try:
        r = _http("GET", API + "/models/usage", headers=MP._hdr(), timeout=10, allow_redirects=False,
                  params={"start": time.strftime(fmt, time.gmtime(now - 86400)),
                          "end": time.strftime(fmt, time.gmtime(now)), "timeframe": "day", "expand": "time_series"})
        if r.status_code != 200:
            # Analytics scope can be restricted separately from generation.
            reason = {401: "invalid_credentials", 403: "usage_unavailable", 429: "rate_limited"}.get(r.status_code)
            return {"ok": False, "state": reason or "unavailable"}
        data = r.json()
        if isinstance(data, dict) and isinstance(data.get("time_series"), list):
            return {"ok": True, "state": "usage_verified"}
        return {"ok": False, "state": "unexpected_response"}
    except Exception:
        return {"ok": False, "state": "unavailable"}


def _price_usd(payload):
    """Read a single explicit USD quote. Never treat a usage cost, balance or credits as an estimate."""
    from decimal import Decimal, InvalidOperation
    if not isinstance(payload, dict):
        raise ValueError("missing_price")
    prices = []
    # Keep currency scoped to the estimate. Never infer it from a balance,
    # a credits field, or a neighbouring branch in the response.
    explicit = ("usd", "USD", "price_usd", "total_usd", "cost_in_usd", "usd_price", "estimated_price_usd",
                "estimated_cost_usd", "cost_usd", "estimate_usd", "amount_usd", "total_price_usd",
                "total_cost_usd")
    money = ("price", "estimate", "cost", "amount", "total", "total_cost", "total_price",
             "estimated_price", "estimated_cost")
    containers = ("data", "result")

    def visit(obj, depth=0, parent_currency=""):
        if (depth > 3 or not isinstance(obj, dict) or obj.get("error") or obj.get("errors")
                or obj.get("success", True) is not True or obj.get("ok", True) is not True
                or str(obj.get("status", "ok")).strip().lower() not in
                {"ok", "success", "succeeded", "completed", "estimated", "200"}):
            raise ValueError("price_response_error")
        currency = str(obj.get("currency", parent_currency)).strip().upper()
        if currency and currency != "USD":
            raise ValueError("currency_mismatch")
        for key in explicit + containers + money:
            if key not in obj:
                continue
            value = obj[key]
            if key in containers or (isinstance(value, dict) and key in money):
                visit(value, depth+1, currency)
                continue
            if key in money and currency != "USD":
                continue
            raw = str(value).strip()
            if len(raw)>48 or not re.fullmatch(r"(?:USD\s*|\$)?\d+(?:\.\d+)?(?:\s*USD)?", raw, re.I):
                raise ValueError("unexpected_response")
            try:
                price = Decimal(re.sub("USD|\\$", "", raw, flags=re.I).strip())
            except InvalidOperation:
                raise ValueError("unexpected_response") from None
            if not price.is_finite() or price < 0:
                raise ValueError("unexpected_response")
            if price == 0:
                raise ValueError("zero_estimate")
            prices.append(price)
    visit(payload)
    if not prices:
        raise ValueError("missing_price")
    if len(set(prices)) != 1:
        raise ValueError("conflicting_quotes")
    return prices[0]


def _live_price(result, path, body):
    """Use the exact published tariff only when a successful estimate lacks a USD field."""
    try:
        return _price_usd(result), "account"
    except ValueError as exc:
        if (str(exc) != "missing_price" or not isinstance(result, dict)
                or not set(result).difference({"_correlation_id"})):
            raise
        from . import higgsfield_tariff
        price = higgsfield_tariff.live(path, body)
        if price is None:
            raise
        return price, "catalog"


def _sample_request(kind):
    from . import media_approval
    params = media_approval.params(kind)
    if not params or kind not in ("image", "video", "ugc"):
        return None
    return MP.body_for("video" if kind == "ugc" else kind, {**params, "aspect_ratio":"9:16"},
                       "A cobalt ceramic bowl turning in window light on a wooden potter's wheel. No text or people.")


def history_check(kind):
    """Evidence of a recent completion at the provider, never a claim about a new render or its delivery."""
    from decimal import Decimal, InvalidOperation
    if not enabled():
        return "not_configured"
    request = _sample_request(kind)
    if not request:
        return "disabled"
    model = request[0].lstrip("/")
    now, fmt = time.time(), "%Y-%m-%dT%H:%M:%SZ"
    try:
        reply = _http("GET", API + "/models/usage", headers=MP._hdr(), timeout=10, allow_redirects=False,
                      params={"model":model, "start":time.strftime(fmt, time.gmtime(now-29*86400)),
                              "end":time.strftime(fmt, time.gmtime(now)), "timeframe":"day","expand":"time_series"})
        if reply.status_code != 200:
            return "usage_unavailable"
        periods = reply.json().get("time_series")
        if not isinstance(periods, list):
            return "unexpected_response"
        for bucket in periods:
            for item in bucket["results"]:
                if str(item.get("model","")).lstrip("/") != model:
                    continue
                qty = Decimal(str(item["quantity"]))
                if not qty.is_finite() or qty < 0:
                    return "unexpected_response"
                if qty > 0:
                    return "recent_usage"
        return "no_recent_evidence"
    except (KeyError, TypeError, ValueError, AttributeError, InvalidOperation):
        return "unexpected_response"
    except Exception:
        return "unavailable"


def quote_check(kind):
    """Validate the member request without starting a render. Expose only fixed diagnostic codes."""
    from decimal import Decimal
    from . import media_approval
    if not enabled():
        return "not_configured"
    sample = _sample_request(kind)
    if not sample:
        return "disabled"
    path, body = sample
    row = media_approval.model_row("higgsfield:" + path + ("#presenter" if kind == "ugc" else ""), kind)
    if not row:
        return "missing_access"
    try:
        r = _http("POST", API + "/estimate" + path, headers=MP._hdr({"Accept":"application/json"}), json=body, timeout=12, allow_redirects=False)
        if r.status_code != 200:
            return {401:"invalid_credentials",403:"forbidden",404:"unavailable",429:"rate_limited",
                    400:"request_rejected",422:"request_rejected"}.get(r.status_code,"provider_error")
        try:
            result = r.json()
        except ValueError:
            return "price_not_json"
        try:
            usd, source = _live_price(result, path, body)
        except ValueError as err:
            return str(err) if str(err) in {"price_response_error", "missing_price", "zero_estimate", "currency_mismatch",
                                          "conflicting_quotes"} else "unexpected_response"
        limit = Decimal(str(row["max_cost_usd"]))
        if kind == "ugc":
            limit = min(limit, Decimal(str(row["est_usd"])))
        if usd > limit:
            return "over_approved_price"
        return "catalog_verified" if source == "catalog" else "quote_verified"
    except Exception:
        return "unavailable"


def owner_panel():
    """System panel: key presence (names only), balance state, month spend per member and platform, recent failures."""
    names = [n for n in ("OPERATOR_HIGGSFIELD_API_KEY", "OPERATOR_HIGGSFIELD_API_SECRET", "HIGGSFIELD_API_KEY", "HF_API_KEY_ID", "HF_API_KEY_SECRET",
                         "OPERATOR_HIGGSFIELD_WEBHOOK_SECRET") if MP._secret(n)]
    c = _caps()
    fails = []
    try:
        for line in (_dir() / "events.jsonl").read_text(encoding="utf-8").splitlines()[-200:]:
            e = json.loads(line)
            if e["event"] in ("failed", "http_error"): fails.append({k: e.get(k) for k in ("at", "state", "status", "model")})
    except OSError: pass
    return {"keys_present": names, "state": state(), "message": STATES.get(state(), ""), "month": c["month"], "platform_spent": c["platform"],
            "platform_cap": platform_cap(), "members": c["members"], "failures": fails[-10:]}


def classify(status, retry_after=None):
    """HTTP status -> HFError with the documented handling."""
    if status == 401: return HFError(STATES["invalid_credentials"], "invalid_credentials", 401)
    if status == 403: return HFError(STATES["empty_balance"], "empty_balance", 403)
    if status == 404: return HFError("That model isn't available to this Higgsfield account.", "unavailable", 404)
    if status in (423, 503): return HFError(STATES["unavailable"], "unavailable", status, retryable=status == 503)
    if status == 429: return HFError(STATES["rate_limited"], "rate_limited", 429, retry_after=retry_after, retryable=True)
    if status == 409: return HFError("Still running.", "running", 409, retryable=True)
    if status == 422: return HFError("Higgsfield rejected the request (validation or idempotency key mismatch).", "invalid", 422)
    if status >= 500: return HFError("Higgsfield had a server error.", "server", status, retryable=True)
    return HFError(f"Higgsfield refused the request ({status}).", "invalid", status)


def _call(method, path, body=None, idem=None, sleep=time.sleep, attempts=4):
    """One API call with retries for network errors, 5xx and 429 (Retry-After honoured), same Idempotency-Key every time."""
    hdr = MP._hdr({"Idempotency-Key": idem} if idem else None)
    last = None
    for i in range(attempts):
        try:
            r = _http(method, API + path, json=body, headers=hdr, timeout=60)
        except Exception:   # network error / timeout: ambiguous -> resubmit with the SAME key (no double charge)
            last = HFError("Couldn't reach Higgsfield.", "network", None, retryable=True)
            if i + 1 < attempts:
                sleep(min(10, 2 * 1.5 ** i))
            continue
        cid = r.headers.get("X-Correlation-ID", "") if hasattr(r, "headers") else ""
        if r.status_code < 300:
            try: d = r.json()
            except ValueError:
                raise HFError("Unexpected response from the renderer.", "invalid") from None
            if not isinstance(d, dict):
                raise HFError("Unexpected response from the renderer.", "invalid")
            d["_correlation_id"] = cid
            return d
        ra = None
        try: ra = float(r.headers.get("Retry-After")) if r.headers.get("Retry-After") else None
        except (TypeError, ValueError): ra = None
        # A request that has not propagated yet says nothing about the
        # availability of the model. Do not disable it for other workspaces.
        if method == "GET" and path.startswith("/requests/") and r.status_code == 404:
            raise HFError("The render is not visible yet.", "pending", 404, retryable=True)
        err = classify(r.status_code, ra)
        _log("http_error", status=r.status_code, state=err.state, path=path.split("?")[0], correlation_id=cid)
        if err.state in ("invalid_credentials", "empty_balance", "unavailable") and not err.retryable: _set_state(err.state)
        if not err.retryable: raise err
        last = err
        if ra is not None and ra > 60:
            # A long rate limit must not tie up a worker or retry too soon.
            raise err
        if i + 1 < attempts:
            sleep(ra if ra is not None and ra > 0 else min(10, 2 * 1.5 ** i))
    if last and last.state == "unavailable": _set_state("unavailable")
    raise last or HFError("Higgsfield call failed.")


# ---------------------------------------------------------------- caps (reserve -> settle / release)
def _month(): return time.strftime("%Y-%m", time.gmtime())


def _caps():
    c = _read("caps.json", {})
    if c.get("month") != _month(): c = {"month": _month(), "platform": 0.0, "members": {}, "reserved": {}}
    return c


def member_cap(member):
    over = _read("member_caps.json", {}).get(str(member))
    try: return float(over if over is not None else (_env("OPERATOR_HIGGSFIELD_MEMBER_CAP_USD") or 10))
    except ValueError: return 10.0


def platform_cap():
    try: return float(_env("OPERATOR_HIGGSFIELD_PLATFORM_CAP_USD") or 40)
    except ValueError: return 40.0


def remaining(member):
    c = _caps()
    res_m = sum(v["usd"] for v in c["reserved"].values() if v["member"] == str(member))
    res_all = sum(v["usd"] for v in c["reserved"].values())
    return {"member": round(member_cap(member) - c["members"].get(str(member), 0.0) - res_m, 4),
            "platform": round(platform_cap() - c["platform"] - res_all, 4)}


class OverCap(HFError):
    pass


def reserve(member, usd, key):
    with _LOCK, _exclusive():
        left = remaining(member)
        if usd > left["member"]: raise OverCap(f"This would go over your monthly media budget (${left['member']:.2f} left). The owner can raise it.", "over_cap")
        if usd > left["platform"]: raise OverCap("The platform's monthly media budget is used up. The owner can raise it.", "over_cap")
        c = _caps(); c["reserved"][key] = {"member": str(member), "usd": float(usd), "at": time.time()}; _write("caps.json", c)
    _log("reserve", member=str(member), usd=usd, key=key)


def settle(key, actual_usd=None):
    with _LOCK, _exclusive():
        c = _caps(); r = c["reserved"].pop(key, None)
        if not r: return
        usd = float(r["usd"] if actual_usd is None else actual_usd)
        c["members"][r["member"]] = round(c["members"].get(r["member"], 0.0) + usd, 4); c["platform"] = round(c["platform"] + usd, 4)
        _write("caps.json", c)
    _log("settle", key=key, usd=usd, member=r["member"])


def release(key, why=""):
    with _LOCK, _exclusive():
        c = _caps(); r = c["reserved"].pop(key, None); _write("caps.json", c)
    if r: _log("refund", key=key, usd=r["usd"], member=r["member"], why=why)


def raise_member_cap(member, usd, approved_by):
    """Owner approval to raise one member's cap."""
    m = _read("member_caps.json", {}); m[str(member)] = float(usd); _write("member_caps.json", m)
    _log("cap_raise", member=str(member), usd=usd, by=approved_by)


# ---------------------------------------------------------------- safety and likeness
_PROOF = re.compile(r"testimonial|review(?:s)? screenshot|chat screenshot|whatsapp|imessage|dm screenshot|dashboard|revenue|stripe|paypal screen|bank (?:statement|screen|balance)|"
                    r"payout|income proof|earnings|before[ /-]and[ /-]after|before/after|award badge|press logos?|as seen (?:on|in)|trustpilot|5[- ]star", re.I)
_STYLE_OF = re.compile(r"\b(?:in the style of|looks? like|lookalike|resembl\w+|impersonat\w+|deepfake|face swap)\b", re.I)
_LOGO = re.compile(r"\blogo\b|trademark|™|®", re.I)
_DENY = re.compile(r"\bm-?bang\b|jo[eë]l|jeremy haynes|\bhaynes\b|elon|musk|oprah|trump|biden|taylor swift|kardashian|mrbeast|hormozi|tony robbins|gary vee|\bceleb", re.I)
_PERSON = re.compile(r"\b(?:Mr|Mrs|Ms|Dr|Sir)\.?\s+[A-Z][a-z]+|\b[A-Z][a-z]{2,}\s+[A-Z][a-z]{2,}\b")
_FACE = re.compile(r"\b(?:face|portrait|headshot|selfie|person|man|woman|people|avatar|likeness|presenter|host|speaker|me|myself)\b", re.I)
_SAFE_CAPS = {"Higgsfield", "Kling"}


def consent_record(member, scope, source_photos):
    """The member's consent for their own likeness. Exact scope text required."""
    if scope != "my own face and voice for my marketing": raise ValueError("consent scope must be exactly 'my own face and voice for my marketing'")
    if not source_photos: raise ValueError("upload photos of yourself first")
    rec = {"member": str(member), "at": time.time(), "scope": scope, "source_photos": list(source_photos)}
    c = _read("consent.json", {}); c[str(member)] = rec; _write("consent.json", c)
    _log("consent", member=str(member))
    return rec


def consent_for(member): return _read("consent.json", {}).get(str(member))


def check_prompt(prompt, member, purpose="ad_creative", reference_faces=None, member_name=""):
    """-> (ok, reason). reference_faces: list of True/False/None per reference image (True = a face matching the member,
    False = a face that doesn't match, None = unsure). Unsure counts as not matching."""
    p = str(prompt or "")
    if _DENY.search(p): return False, "Prompts can't name or depict real people other than you."
    if _STYLE_OF.search(p): return False, "Prompts can't ask for a real person's look or style."
    if _PROOF.search(p): return False, "Generated images can't stand in for proof (no testimonials, dashboards, revenue or before/after shots)."
    if _LOGO.search(p): return False, "Generated media can't include logos or trademarks."
    names = [m.group(0) for m in _PERSON.finditer(p) if m.group(0).split()[0] not in _SAFE_CAPS and m.group(0).lower() != (member_name or "").lower()]
    if names: return False, f"Prompts can't name people ({names[0]})."
    wants_face = bool(_FACE.search(p)) or bool(reference_faces)
    if wants_face:
        if not consent_for(member): return False, "Faces need your recorded consent to use your own likeness (and only yours)."
        if any(f is not True for f in reference_faces or []): return False, "Reference images may only show you."
    return True, ""


SAFE_SUFFIX = " No text overlays claiming results, no logos, no real people" + "."


# ---------------------------------------------------------------- estimate -> card -> submit
def estimate(model_key, body):
    d = _call("POST", "/estimate" + HM.path(model_key), body)
    try: usd = float(_live_price(d, HM.path(model_key), body)[0])
    except (TypeError, ValueError): raise HFError("Higgsfield didn't return a price estimate.", "invalid")
    import math
    if not math.isfinite(usd) or usd <= 0:
        raise HFError("Higgsfield didn't confirm a valid price.", "invalid")
    _log("estimate", model=model_key, usd=usd)
    return usd


def propose(member, purpose, model_key, prompts, aspect="1:1", member_name="", reference_faces=None):
    """Build the approval card (estimate + remaining cap). No generation happens here."""
    if not MP.configured(): return {"state": "needs_key", "message": MEMBER_FALLBACK}
    if not enabled(): return {"state": "disabled", "message": MEMBER_FALLBACK}
    for pr in prompts:
        ok, why = check_prompt(pr, member, purpose, reference_faces, member_name)
        if not ok: return {"state": "refused", "message": why}
    bodies = [{"prompt": pr + SAFE_SUFFIX, "aspect_ratio": aspect} for pr in prompts]
    try: total = round(sum(estimate(model_key, b) for b in bodies), 4)
    except HFError as e: return {"state": e.state, "message": MEMBER_FALLBACK, "owner_note": str(e)}
    card = {"id": uuid.uuid4().hex, "state": "awaiting_approval", "member": str(member), "tenant": _tenant(), "purpose": purpose, "model": model_key, "count": len(bodies),
            "estimate_usd": total, "remaining": remaining(member), "bodies": bodies, "created": time.time()}
    _put_card(card)
    return card


def approve(card_id, approved_by, sleep=time.sleep):
    """The member's tap on the card: reserve the estimate, write the job rows (Idempotency-Key first), submit.
    Only the card's own member, in the same workspace, can approve it (a foreign card id reads as not found)."""
    with _LOCK, _exclusive():   # S0: claim the card first, so a double tap (or two workers) can never submit and pay for it twice
        cards = _read("cards.json", {}); card = cards.get(card_id)
        if not card or card.get("tenant", "owner") != _tenant() or str(approved_by) != card["member"]:
            raise HFError("That card wasn't found.", "not_found")
        if card["state"] != "awaiting_approval": raise HFError("That card isn't waiting for approval.", "invalid")
        card["state"] = "submitting"; cards[card_id] = card; _write("cards.json", cards)
    try: reserve(card["member"], card["estimate_usd"], card_id)
    except BaseException:
        card["state"] = "awaiting_approval"; _put_card(card)
        raise
    jobs = []
    try:
        for b in card["bodies"]:
            jid = uuid.uuid4().hex
            job = {"id": jid, "card": card_id, "member": card["member"], "tenant": card.get("tenant", "owner"), "model": card["model"], "idem": str(uuid.uuid4()), "status": "queued", "created": time.time(),
                   "purpose": card["purpose"], "prompt_summary": b["prompt"][:120]}
            _save_job(job)                                     # the key is stored before anything is sent
            d = _call("POST", HM.path(card["model"]), b, idem=job["idem"], sleep=sleep)
            if not isinstance(d.get("request_id"), str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,180}", d["request_id"]):
                raise HFError("Higgsfield returned no request identifier.", "invalid")
            job.update(request_id=d.get("request_id"), status="queued", correlation_id=d.get("_correlation_id"), status_url=d.get("status_url"))
            _save_job(job); jobs.append(job)
            _log("submit", job=jid, request_id=job["request_id"], model=card["model"], member=card["member"], purpose=card["purpose"])
    except HFError as e:
        job.update(status="failed", error=e.state)
        _save_job(job)
        card["jobs"] = [j["id"] for j in jobs]
        card["state"] = "partial" if jobs else "failed"
        _put_card(card)
        if not jobs:
            release(card_id, e.state)
        else:
            _maybe_close_card(card_id)
        raise
    card["state"] = "approved"; card["approved_by"] = approved_by; card["jobs"] = [j["id"] for j in jobs]; _put_card(card)
    _maybe_close_card(card_id)
    return jobs


def _put_card(card):
    with _LOCK, _exclusive():
        cards = _read("cards.json", {}); cards[card["id"]] = card; _write("cards.json", cards)


def _save_job(job):
    with _LOCK, _exclusive():
        js = _read("jobs.json", {})
        js[job["id"]] = job
        _write("jobs.json", js)


def job(jid): return _read("jobs.json", {}).get(jid)


def job_for(jid, member):
    """Job lookup for a caller: same workspace and same member only."""
    j = job(jid)
    return j if j and j.get("tenant", "owner") == _tenant() and j.get("member") == str(member) else None


# ---------------------------------------------------------------- poll / webhook / complete
TERMINAL = {"completed", "failed", "nsfw", "canceled"}


def backoff_schedule(n=12, rnd=random.random):
    out, d = [], 2.0
    for _ in range(n):
        out.append(round(min(10.0, d) * (0.9 + 0.2 * rnd()), 3)); d *= 1.5
    return out


def poll(jid, sleep=time.sleep, clock=time.time, rnd=random.random):
    j = job(jid)
    if not j or not isinstance(j.get("request_id"), str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,180}", j["request_id"]):
        raise HFError("The render reference is unavailable.", "invalid")
    if j["status"] in TERMINAL:
        return j
    start, waits = clock(), backoff_schedule(1000, rnd)
    missing = 0
    for w in waits:
        try: d = _call("GET", f"/requests/{j['request_id']}/status", sleep=sleep)
        except HFError as e:
            if e.status == 404:
                missing += 1
            if e.status in (401, 403) or missing > 2:
                return complete(jid, {"status": "failed", "error": "The renderer did not confirm this job."})
            d = {"status": "in_progress"}
        # A newly accepted job may briefly be absent from the status service,
        # and the output file can appear a little later than the final state.
        if d.get("request_id", j["request_id"]) != j["request_id"]:
            raise HFError("The renderer returned a different job.", "invalid")
        if d.get("status") == "completed" and not MP.outputs(d, HM.kind(j["model"])) and missing < 2:
            missing += 1
        elif d.get("status") in TERMINAL:
            return complete(jid, d)
        if clock() - start > HM.timeout(j["model"]): return complete(jid, {"status": "failed", "error": "timed out"})
        sleep(w)
    return complete(jid, {"status": "failed", "error": "timed out"})


def verify_webhook(headers, body, secret, tolerance=300, now=None):
    """Standard Webhooks: HMAC-SHA256 over f"{id}.{timestamp}.{body}" with the base64 secret after 'whsec_'."""
    h = {k.lower(): v for k, v in (headers or {}).items()}
    wid, ts, sig = h.get("webhook-id"), h.get("webhook-timestamp"), h.get("webhook-signature") or ""
    if not (wid and ts and sig and secret): return False
    try:
        if abs((now or time.time()) - int(ts)) > tolerance: return False
        key = base64.b64decode(secret.split("_", 1)[1] if secret.startswith("whsec_") else secret)
    except (ValueError, TypeError): return False
    raw = body if isinstance(body, bytes) else str(body).encode()
    want = base64.b64encode(hmac.new(key, f"{wid}.{ts}.".encode() + raw, hashlib.sha256).digest()).decode()
    return any(hmac.compare_digest(want, s.split(",", 1)[1]) for s in sig.split() if s.startswith("v1,"))


def webhook(headers, body):
    """-> (http_status, note). Verified, deduplicated by webhook-id, answered fast; the poller remains the recovery path."""
    secret = MP._secret("OPERATOR_HIGGSFIELD_WEBHOOK_SECRET")
    if not verify_webhook(headers, body, secret): return 401, "bad signature"
    wid = {k.lower(): v for k, v in headers.items()}["webhook-id"]
    try:
        d = json.loads(body)
    except ValueError:
        return 400, "bad json"
    rid = d.get("request_id") if isinstance(d, dict) else None
    if not isinstance(rid, str) or not rid:
        return 400, "missing request identifier"
    if d.get("status") not in TERMINAL:
        return 200, "pending"
    if wid in _read("webhooks_seen.json", []):
        return 200, "duplicate"
    j = next((x for x in _read("jobs.json", {}).values() if x.get("request_id") == rid), None)
    if not j:
        return 200, "unknown request"
    # Record completion only after successful processing. A transient media
    # fetch failure must leave both the poller and a redelivery able to retry.
    complete(j["id"], d)
    with _LOCK, _exclusive():
        seen = _read("webhooks_seen.json", [])
        if wid not in seen:
            _write("webhooks_seen.json", (seen + [wid])[-5000:])
    return 200, "ok"


def complete(jid, d, fetch=None, gate=None):
    with _exclusive("result-" + hashlib.sha256(str(jid).encode()).hexdigest()[:16]):
        return _complete(jid, d, fetch, gate)


def _complete(jid, d, fetch=None, gate=None):
    """Terminal status -> download now (outputs expire after 7 days), creative_gate, store, settle; or release on failure."""
    j = job(jid)
    if j["status"] in TERMINAL or d.get("status") not in TERMINAL:
        return j
    if d.get("request_id") and d["request_id"] != j.get("request_id"):
        return j
    st = d.get("status")
    if st != "completed":
        j.update(status=st if st in TERMINAL else "failed", error=str(d.get("error") or st)[:200]); _save_job(j)
        _log("failed" if st != "canceled" else "cancel", job=jid, state=st, model=j["model"])
        if st == "nsfw": _log("nsfw_discarded", job=jid)
        _maybe_close_card(j["card"])
        return j
    urls = MP.outputs(d, HM.kind(j["model"]))
    assets = []
    for u in urls:
        data = (fetch or _fetch)(u)
        a = store_asset(j["member"], data, kind=HM.kind(j["model"]), model=j["model"], request_id=j.get("request_id"), prompt_summary=j.get("prompt_summary"),
                        gate=gate)
        if a: assets.append(a)
    j.update(status="completed" if assets else "failed", assets=[a["id"] for a in assets], error=None if assets else "quality check failed"); _save_job(j)
    _log("complete", job=jid, request_id=j.get("request_id"), assets=len(assets))
    if assets:
        try: _http("DELETE", f"{API}/requests/{j['request_id']}", headers=MP._hdr(), timeout=15)
        except Exception: pass
    _maybe_close_card(j["card"])
    return j


def _maybe_close_card(card_id):
    cards = _read("cards.json", {}); card = cards.get(card_id)
    if not card: return
    js = [job(x) for x in card.get("jobs") or []]
    if not js or any(x["status"] not in TERMINAL for x in js): return
    ok = sum(1 for x in js if x["status"] == "completed")
    if ok: settle(card_id, round(card["estimate_usd"] * ok / len(card.get("bodies") or js), 4))
    else: release(card_id, "no successful generations")
    card["state"] = "done"; _put_card(card)


def _fetch(url):
    from .render_files import retrieve
    try:
        return retrieve(url)
    except ValueError:
        raise HFError("The generated file is not available yet.", "unavailable", retryable=True) from None


# ---------------------------------------------------------------- asset library
def store_asset(member, data, kind="image", model="", request_id="", prompt_summary="", gate=None, tenant_dir=None):
    """Tenant-scoped, hashed, labelled 'AI-generated'. Never usable as proof."""
    if not data: return None
    ext = ".mp4" if kind == "video" else ".png"
    if tenant_dir is None:
        from .agent_memory import scope_dir
        tenant_dir = scope_dir("assets")
    d = Path(tenant_dir) / "ai"; d.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256(data).hexdigest()
    f = d / f"{h[:24]}{ext}"; f.write_bytes(data)
    ok = True
    if gate is not None: ok = gate(f, kind)
    else:
        try:
            from . import creative_gate
            ok = creative_gate.check(f, kind).get("ok", True) if hasattr(creative_gate, "check") else True
        except Exception: ok = True
    if not ok: f.unlink(missing_ok=True); return None
    meta = {"id": h[:24], "file": str(f), "sha256": h, "mime": "video/mp4" if kind == "video" else "image/png", "kind": kind, "model": model, "request_id": request_id,
            "prompt_summary": prompt_summary, "member": str(member), "label": "AI-generated", "ai_generated": True, "proof_eligible": False, "created_at": time.time()}
    try:
        from PIL import Image
        if kind == "image":
            with Image.open(f) as im: meta["width"], meta["height"] = im.size
    except Exception: pass
    (d / f"{h[:24]}.json").write_text(json.dumps(meta))
    return meta


def attach_to_proof(asset):
    """Generated media can never become proof (P7.3 rule 9 / Appendix F5.8)."""
    raise ValueError("AI-generated media can't be used as proof. Add a real screenshot or video to your proof vault instead.")


# ---------------------------------------------------------------- graceful degradation
def media_or_fallback(member, need, photos=(), tokens=None):
    """What the builder uses for a media slot. Real photos always win; otherwise a designed treatment, plus a generate
    offer only when Higgsfield is ready. Never raises, never blocks a build."""
    if photos: return {"source": "member_photo", "src": photos[0]}
    st = state()
    treat = {"source": "designed", "treatment": "gradient" if (tokens or {}).get("mode") == "dark" else "typographic"}
    if st == "ok": treat["offer"] = {"action": "generate", "need": need}
    else: treat["notice"] = MEMBER_FALLBACK; treat["owner_state"] = STATES.get(st, st)
    return treat
