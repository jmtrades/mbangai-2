"""Authoritative ledger for PAID AI evaluation spend (Package 42).

One append-only, hash-chained JSONL ledger per data dir:  <OPERATOR_DATA_DIR>/ai_ledger/ledger.jsonl
with a fixed identity written once to ledger_id.json. Every line carries (seq, prev, h) exactly like
knowledge_store's ledger; rewriting any line breaks the chain and verify() reports it, after which the
module refuses to append (fails closed) until a human inspects the file.

Money rules (from the execution contract, CLAUDE_CODE_COVERAGE_BUILD_PROMPTS.md):
  * TOTAL_CAP_USD = 40.00 is the ceiling for the whole paid evaluation.
  * SMOKE_CAP_USD = 15.00 is the ceiling for the smoke slice and it is INCLUDED IN the 40.00, not added to it:
    smoke $15 + everything else $25 = $40, never $55.
  * A cap is a CEILING, NOT activation permission. Nothing here can spend until a human writes the activation
    record (OPERATOR_AI_LEDGER_ACTIVATION) binding approver, candidate commit, model, provider, pricing table
    version, rubric id and cap. Absent or mismatched => state HELD, allowed() is False, reserve() raises.
  * Outstanding reservations and UNKNOWN outcomes (request sent, result unclear) count against the cap until
    a human reconciles them with evidence. There is deliberately no API to reset, delete, top up or clear.
  * The only entry kinds are: identity, reserve, commit, release, unknown, reconcile, hold, note.

Supplier/verifier: supplier() reports where the key comes from (env/file/none) and a sha256 fingerprint
prefix only - the key itself is never read back out of here, logged or stored.
"""
import datetime as _dt
import hashlib
import json
import os
import subprocess
import threading
import uuid
from pathlib import Path

from . import config

TOTAL_CAP_USD = 40.00          # ceiling for the whole paid evaluation
SMOKE_CAP_USD = 15.00          # ceiling for the smoke slice; INCLUDED in TOTAL_CAP_USD (not additive)
SMOKE_PURPOSE_PREFIX = "smoke"  # reservations whose purpose starts with this count against the smoke cap too
PROVIDER = "xai"
PRICING_FILE = Path(__file__).resolve().parent / "ai_pricing.json"
GENESIS = "0" * 64
ENTRY_OPS = ("identity", "reserve", "commit", "release", "unknown", "reconcile", "hold", "note")
ACTIVATION_FIELDS = ("approver", "candidate_commit", "model", "provider", "pricing_version", "rubric_id", "cap_usd")

_lock = threading.RLock()


class LedgerError(Exception): pass
class LedgerHeld(LedgerError): pass           # activation missing/mismatched, supplier unverified, chain broken
class LedgerExists(LedgerError): pass         # a second ledger/identity may never be created
class LedgerOverCap(LedgerHeld): pass


# ---------------------------------------------------------------- paths / helpers
def _dir() -> Path: return Path(config.DATA_DIR) / "ai_ledger"
def _ledger_path() -> Path: return _dir() / "ledger.jsonl"
def _id_path() -> Path: return _dir() / "ledger_id.json"
def _now() -> str: return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")
def _canon(d) -> str: return json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
def _h(e) -> str: return hashlib.sha256(_canon({k: v for k, v in e.items() if k != "h"}).encode()).hexdigest()
def _usd(x) -> float: return round(float(x), 6)


def enforce() -> bool:
    """Ledger enforcement in llm.chat/stream is OFF unless OPERATOR_AI_LEDGER=1 (existing behaviour unchanged)."""
    return os.environ.get("OPERATOR_AI_LEDGER", "").strip() == "1"


# ---------------------------------------------------------------- pricing
def pricing() -> dict:
    try:
        return json.loads(PRICING_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"version": None, "models": {}}

def pricing_version():
    return pricing().get("version")

def estimate(model, prompt_tokens, completion_tokens):
    """USD for the given token counts under the pricing table, or None when the model is unknown (=> HELD)."""
    row = (pricing().get("models") or {}).get(str(model or ""))
    if not row: return None
    try:
        return _usd((float(prompt_tokens or 0) / 1000.0) * float(row["prompt"]) + (float(completion_tokens or 0) / 1000.0) * float(row["completion"]))
    except Exception:
        return None

def estimate_request(model, messages, max_tokens):
    """Pre-call worst-case estimate: prompt chars/4 (rounded up) + the full max_tokens completion."""
    chars = sum(len(str((m or {}).get("content", ""))) for m in (messages or []))
    return estimate(model, (chars + 3) // 4 + 16, int(max_tokens or 0))

def cost_from_usage(model, usage):
    """Actual cost from an API usage block: a provider-reported cost wins, else the pricing table."""
    u = usage or {}
    for k in ("cost", "cost_usd", "total_cost"):
        if isinstance(u.get(k), (int, float)): return _usd(u[k])
    return estimate(model, u.get("prompt_tokens", 0), u.get("completion_tokens", 0))


# ---------------------------------------------------------------- identity and chain
def _read_entries():
    p = _ledger_path()
    if not p.exists(): return []
    out = []
    with open(p, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line: continue
            try: out.append(json.loads(line))
            except Exception: out.append({"_corrupt": line})
    return out

def verify() -> dict:
    """Walk the chain. ok only if every line parses, seq is contiguous from 1, prev links, h recomputes and the
    identity line matches ledger_id.json. Never repairs anything."""
    with _lock:
        entries = _read_entries()
        idf = _id_path()
        rep = {"ok": True, "entries": len(entries), "broken_at": None, "reason": None}
        prev = GENESIS
        for i, e in enumerate(entries, 1):
            if "_corrupt" in e: rep.update(ok=False, broken_at=i, reason="unparseable line"); return rep
            if e.get("seq") != i: rep.update(ok=False, broken_at=i, reason="seq not contiguous"); return rep
            if e.get("prev") != prev: rep.update(ok=False, broken_at=i, reason="prev link mismatch"); return rep
            if e.get("h") != _h(e): rep.update(ok=False, broken_at=i, reason="hash mismatch (line rewritten)"); return rep
            if e.get("op") not in ENTRY_OPS: rep.update(ok=False, broken_at=i, reason="unknown op"); return rep
            prev = e["h"]
        if entries:
            if entries[0].get("op") != "identity": rep.update(ok=False, broken_at=1, reason="first entry is not the identity"); return rep
            if not idf.exists(): rep.update(ok=False, broken_at=1, reason="ledger_id.json missing"); return rep
            try: idd = json.loads(idf.read_text(encoding="utf-8"))
            except Exception: rep.update(ok=False, broken_at=1, reason="ledger_id.json unreadable"); return rep
            if idd.get("ledger_id") != entries[0].get("ledger_id") or idd.get("h") != entries[0].get("h"):
                rep.update(ok=False, broken_at=1, reason="identity file does not match the ledger's identity line"); return rep
        elif idf.exists():
            rep.update(ok=False, broken_at=0, reason="identity file exists but the ledger is empty (ledger removed?)")
        return rep

def _append(entry: dict) -> dict:
    """Append one chained line. Refuses when the existing chain does not verify (fail closed)."""
    with _lock:
        entries = _read_entries()
        if entries or _id_path().exists():
            v = verify()
            if not v["ok"]: raise LedgerHeld(f"ledger chain broken at {v['broken_at']}: {v['reason']}; refusing to append")
        seq = len(entries) + 1
        prev = entries[-1]["h"] if entries else GENESIS
        e = dict(entry, seq=seq, ts=_now(), prev=prev)
        e["h"] = _h(e)
        _dir().mkdir(parents=True, exist_ok=True)
        with open(_ledger_path(), "a", encoding="utf-8") as f:
            f.write(_canon(e) + "\n"); f.flush()
            try: os.fsync(f.fileno())
            except Exception: pass
        return e

def init_ledger() -> dict:
    """Create THE ledger for this data dir. Raises LedgerExists if any identity or ledger already exists:
    a second ledger/identity can never be created here, which is what makes 'reset by new ledger' impossible."""
    with _lock:
        if _id_path().exists() or _ledger_path().exists():
            raise LedgerExists("an AI ledger already exists in this data dir; a second one may not be created")
        lid = "ldg-" + uuid.uuid4().hex
        e = _append({"op": "identity", "ledger_id": lid, "total_cap_usd": TOTAL_CAP_USD, "smoke_cap_usd": SMOKE_CAP_USD,
                     "smoke_included_in_total": True, "provider": PROVIDER})
        _id_path().write_text(_canon({"ledger_id": lid, "created": e["ts"], "h": e["h"]}) + "\n", encoding="utf-8")
        return {"ledger_id": lid, "created": e["ts"], "h": e["h"]}

def identity() -> dict:
    """The fixed identity record. Created once on first use; afterwards always the same, cross-checked against the chain."""
    with _lock:
        if not _id_path().exists():
            if _ledger_path().exists(): raise LedgerHeld("ledger.jsonl exists without ledger_id.json; refusing to invent a new identity")
            return init_ledger()
        try: idd = json.loads(_id_path().read_text(encoding="utf-8"))
        except Exception as ex: raise LedgerHeld(f"ledger_id.json unreadable: {type(ex).__name__}")
        v = verify()
        if not v["ok"]: raise LedgerHeld(f"ledger chain broken at {v['broken_at']}: {v['reason']}")
        return {"ledger_id": idd.get("ledger_id"), "created": idd.get("created"), "h": idd.get("h")}


# ---------------------------------------------------------------- supplier / verifier
def supplier() -> dict:
    """Where the key comes from and whether the provider has answered it since the last failure. Never returns the key."""
    from . import llm
    key = ""
    try: key = llm._load_key() or ""
    except Exception: key = ""
    src = getattr(llm, "KEY_SOURCE", "none")
    if key and src == "none": src = "env"      # a key is present but _load_key did not run here: env is the only other source
    if not key: src = "none"
    fp = hashlib.sha256(key.encode()).hexdigest()[:8] if key else None
    st = dict(llm._ST)
    verified = bool(key) and bool(st.get("last_ok")) and (not st.get("last_err_at") or st["last_ok"] > st["last_err_at"])
    return {"source": src, "fingerprint": fp, "verified": verified}

def current_candidate():
    """The candidate commit this process runs: OPERATOR_AI_CANDIDATE_COMMIT, else git HEAD of the repo, else None."""
    c = os.environ.get("OPERATOR_AI_CANDIDATE_COMMIT", "").strip()
    if c: return c
    try:
        r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(config.ROOT), capture_output=True, text=True, timeout=5)
        if r.returncode == 0 and r.stdout.strip(): return r.stdout.strip()
    except Exception:
        pass
    return None

def _read_activation():
    p = os.environ.get("OPERATOR_AI_LEDGER_ACTIVATION", "").strip()
    if not p: return None, "no activation file configured (OPERATOR_AI_LEDGER_ACTIVATION unset)"
    try: rec = json.loads(Path(p).read_text(encoding="utf-8"))
    except FileNotFoundError: return None, "activation file absent"
    except Exception as ex: return None, f"activation file unreadable: {type(ex).__name__}"
    if not isinstance(rec, dict): return None, "activation file is not a JSON object"
    return rec, None

def verify_requirements(candidate_commit, model, provider, pricing_version_, rubric_id) -> list:
    """Compare the caller's binding against the human-written activation record. Returns a list of mismatch strings (empty = bound)."""
    rec, err = _read_activation()
    if err: return [err]
    out = []
    for f in ACTIVATION_FIELDS:
        if rec.get(f) in (None, ""): out.append(f"activation missing field: {f}")
    if out: return out
    want = {"candidate_commit": candidate_commit, "model": model, "provider": provider, "pricing_version": pricing_version_, "rubric_id": rubric_id}
    for f, v in want.items():
        if str(rec.get(f)) != str(v): out.append(f"{f}: activation={rec.get(f)!r} actual={v!r}")
    try:
        cap = float(rec.get("cap_usd"))
        if cap <= 0 or cap > TOTAL_CAP_USD: out.append(f"cap_usd: activation={cap} exceeds TOTAL_CAP_USD={TOTAL_CAP_USD} or is not positive")
    except Exception:
        out.append("cap_usd: not a number")
    return out

def activation() -> dict:
    """ACTIVE only when a human-written activation record binds exactly this process: candidate commit, model
    (config.LLM_MODEL, which must also be priceable), provider, pricing table version and rubric. Otherwise HELD."""
    rec, err = _read_activation()
    if err: return {"state": "HELD", "reasons": [err], "record": None, "cap_usd": 0.0}
    model = config.LLM_MODEL
    reasons = verify_requirements(current_candidate(), model, PROVIDER, pricing_version(), rec.get("rubric_id"))
    if estimate(model, 1, 1) is None: reasons.append(f"model {model!r} not in pricing table {pricing_version()!r}: cannot estimate")
    if current_candidate() is None: reasons.append("candidate commit unknown (set OPERATOR_AI_CANDIDATE_COMMIT or run inside the repo)")
    shown = {k: rec.get(k) for k in ACTIVATION_FIELDS}
    if reasons: return {"state": "HELD", "reasons": reasons, "record": shown, "cap_usd": 0.0}
    return {"state": "ACTIVE", "reasons": [], "record": shown, "cap_usd": min(TOTAL_CAP_USD, float(rec["cap_usd"]))}


# ---------------------------------------------------------------- state derived from the chain
def _state():
    """Replay the chain into reservations. Nothing is ever recomputed from anywhere else."""
    res = {}
    for e in _read_entries():
        op = e.get("op"); rid = e.get("rid")
        if op == "reserve":
            res[rid] = {"rid": rid, "purpose": e.get("purpose", ""), "est_usd": float(e.get("est_usd", 0)), "state": "open", "actual_usd": None, "meta": e.get("meta") or {}}
        elif op == "commit" and rid in res:
            res[rid].update(state="committed", actual_usd=float(e.get("actual_usd", 0)))
        elif op == "release" and rid in res:
            res[rid].update(state="released", actual_usd=0.0)
        elif op == "unknown" and rid in res:
            res[rid].update(state="unknown")
        elif op == "reconcile" and rid in res:
            res[rid].update(state="reconciled", actual_usd=float(e.get("actual_usd", 0)))
    return res

def _counted(r):
    """What a reservation costs against the cap right now."""
    if r["state"] == "open": return r["est_usd"]
    if r["state"] == "unknown": return r["est_usd"]           # stays counted until a human reconciles with evidence
    if r["state"] in ("committed", "reconciled"): return r["actual_usd"] or 0.0
    return 0.0

def _is_smoke(purpose): return str(purpose or "").lower().startswith(SMOKE_PURPOSE_PREFIX)

def summary() -> dict:
    res = _state()
    reserved = sum(r["est_usd"] for r in res.values() if r["state"] == "open")
    committed = sum(r["actual_usd"] or 0.0 for r in res.values() if r["state"] in ("committed", "reconciled"))
    unknown = sum(r["est_usd"] for r in res.values() if r["state"] == "unknown")
    smoke_used = sum(_counted(r) for r in res.values() if _is_smoke(r["purpose"]))
    act = activation()
    cap = act["cap_usd"] if act["state"] == "ACTIVE" else TOTAL_CAP_USD
    used = reserved + committed + unknown
    try: ident = identity() if (_id_path().exists() or _ledger_path().exists()) else None
    except LedgerError as ex: ident = {"error": str(ex)}
    return {"identity": ident, "activation": act["state"], "activation_reasons": act["reasons"],
            "cap_usd": _usd(cap), "total_cap_usd": TOTAL_CAP_USD, "smoke_cap_usd": SMOKE_CAP_USD, "smoke_included_in_total": True,
            "reserved_usd": _usd(reserved), "committed_usd": _usd(committed), "unknown_usd": _usd(unknown),
            "smoke_used_usd": _usd(smoke_used), "remaining_usd": _usd(max(0.0, cap - used)),
            "open": [r["rid"] for r in res.values() if r["state"] == "open"],
            "unknown": [r["rid"] for r in res.values() if r["state"] == "unknown"], "chain": verify()}

def allowed(cost_estimate, purpose="eval") -> bool:
    """True only when ACTIVE, the chain verifies, the supplier is verified and the estimate fits under every applicable cap
    (total 40 including everything outstanding or unknown; smoke 15 for smoke purposes)."""
    try: _why_not(cost_estimate, purpose); return True
    except LedgerError: return False

PROBE_PURPOSE = "probe"   # llm._probe_bg's 1-token check: the only purpose allowed while the supplier is still unverified,
                          # because that check IS how the supplier becomes verified. It still needs ACTIVE and fits under the caps.

def _why_not(cost_estimate, purpose):
    if cost_estimate is None: raise LedgerHeld("cannot estimate cost (unknown model/pricing)")
    est = float(cost_estimate)
    if est < 0: raise LedgerHeld("negative estimate")
    act = activation()
    if act["state"] != "ACTIVE": raise LedgerHeld("HELD: " + "; ".join(act["reasons"]))
    v = verify()
    if not v["ok"]: raise LedgerHeld(f"HELD: ledger chain broken at {v['broken_at']}: {v['reason']}")
    sup = supplier()
    if sup["source"] == "none": raise LedgerHeld("HELD: no supplier (no key source)")
    if not sup["verified"] and str(purpose) != PROBE_PURPOSE: raise LedgerHeld(f"HELD: supplier unverified (source={sup['source']})")
    s = summary()
    if est > s["remaining_usd"] + 1e-9:
        raise LedgerOverCap(f"over cap: estimate {est:.4f} > remaining {s['remaining_usd']:.4f} of {s['cap_usd']:.2f} (reserved+committed+unknown count)")
    if _is_smoke(purpose) and s["smoke_used_usd"] + est > SMOKE_CAP_USD + 1e-9:
        raise LedgerOverCap(f"over smoke cap: {s['smoke_used_usd']:.4f}+{est:.4f} > {SMOKE_CAP_USD:.2f} (smoke is included in the {TOTAL_CAP_USD:.2f} total)")


# ---------------------------------------------------------------- entries (the only ways to write)
def reserve(purpose, est_usd, meta=None) -> str:
    """Hold est_usd against the cap before a paid call. Fails closed (raises LedgerHeld/LedgerOverCap) when HELD,
    over cap including outstanding reservations and unknowns, or the supplier is unverified."""
    with _lock:
        identity()
        _why_not(est_usd, purpose)
        rid = "r-" + uuid.uuid4().hex[:16]
        act = activation()
        _append({"op": "reserve", "rid": rid, "purpose": str(purpose), "est_usd": _usd(est_usd), "meta": _public_meta(meta),
                 "binding": act["record"]})
        return rid

def _public_meta(meta):
    """Never let a key or bearer token into the ledger."""
    out = {}
    for k, v in (meta or {}).items():
        lk = str(k).lower()
        if any(t in lk for t in ("key", "token", "secret", "authorization", "bearer")): continue
        out[str(k)] = v if isinstance(v, (int, float, bool, type(None))) else str(v)[:300]
    return out

def _open_or_unknown(rid, allow=("open",)):
    r = _state().get(rid)
    if not r: raise LedgerError(f"unknown reservation {rid}")
    if r["state"] not in allow: raise LedgerError(f"reservation {rid} is {r['state']}, expected one of {allow}")
    return r

def commit(rid, actual_usd, usage=None) -> dict:
    with _lock:
        _open_or_unknown(rid)
        return _append({"op": "commit", "rid": rid, "actual_usd": _usd(actual_usd), "usage": _public_meta(usage)})

def release(rid, why) -> dict:
    """Only for a reservation whose request was NEVER sent or was rejected before processing. Never for an unknown outcome."""
    with _lock:
        _open_or_unknown(rid)
        return _append({"op": "release", "rid": rid, "why": str(why)[:300]})

def unknown(rid, why) -> dict:
    """Request sent, outcome unclear: the reservation keeps counting against the cap until reconcile()."""
    with _lock:
        _open_or_unknown(rid)
        return _append({"op": "unknown", "rid": rid, "why": str(why)[:300]})

def reconcile(rid, actual_usd, evidence) -> dict:
    """Human closes an unknown outcome with evidence (invoice line, console screenshot id, provider usage export)."""
    if not str(evidence or "").strip() or len(str(evidence).strip()) < 8: raise LedgerError("reconcile needs evidence (>= 8 chars describing the source)")
    with _lock:
        _open_or_unknown(rid, allow=("unknown",))
        return _append({"op": "reconcile", "rid": rid, "actual_usd": _usd(actual_usd), "evidence": str(evidence)[:600]})

def hold(reason) -> dict:
    """Record that a human (or the guard) placed/observed a hold. Informational; HELD state itself comes from activation()."""
    with _lock: identity(); return _append({"op": "hold", "reason": str(reason)[:300]})

def note(text) -> dict:
    with _lock: identity(); return _append({"op": "note", "text": str(text)[:600]})


# ---------------------------------------------------------------- llm.py hooks (called only when enforce() is on)
def begin(body, purpose="chat") -> str:
    """Pre-call gate for llm.chat/stream: estimate, require allowed(), reserve. Raises LedgerHeld before any network I/O."""
    est = estimate_request(body.get("model"), body.get("messages"), body.get("max_tokens"))
    _why_not(est, purpose)
    return reserve(purpose, est, {"model": body.get("model"), "max_tokens": body.get("max_tokens")})

def finish(rid, body, usage) -> dict:
    """Post-call: commit with the actual usage; if the usage cannot be priced the request stays UNKNOWN (never released)."""
    cost = cost_from_usage(body.get("model"), usage)
    if cost is None: return unknown(rid, "response usage could not be priced")
    return commit(rid, cost, usage)

def failed(rid, http_status=None, error=None) -> dict:
    """Post-send failure. Provider rejections that are never billed (401/402/403/404/429) release; anything else
    (5xx, timeouts, connection errors after send, malformed replies) is UNKNOWN and keeps counting until reconciled."""
    if http_status in (401, 402, 403, 404, 429):
        return release(rid, f"HTTP {http_status}: rejected before processing, not billed")
    why = f"HTTP {http_status}" if http_status else (str(error)[:200] if error else "unknown failure")
    return unknown(rid, why)

def ledger_status() -> dict:
    """Compact block for llm.status()."""
    try:
        s = summary()
        return {"state": s["activation"], "remaining_usd": s["remaining_usd"], "cap_usd": s["cap_usd"], "unknown_usd": s["unknown_usd"],
                "chain_ok": s["chain"]["ok"], "ledger_id": (s["identity"] or {}).get("ledger_id"), "supplier": supplier()}
    except Exception as ex:
        return {"state": "HELD", "error": type(ex).__name__}
