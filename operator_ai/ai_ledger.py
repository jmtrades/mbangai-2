"""Authoritative ledger and MANDATORY spend gate for every chargeable provider call (Package 42).

One append-only, hash-chained JSONL ledger per data dir:  <OPERATOR_DATA_DIR>/ai_ledger/ledger.jsonl
with a fixed identity written once to ledger_id.json and a head pointer (last seq + hash) in ledger_head.json. Every line
carries (seq, prev, h); rewriting, deleting or truncating lines breaks verify(), after which every chargeable call is denied
(fail closed) until a human inspects the files.

The gate is ALWAYS ON. There is no environment switch that lets a paid call run unmetered: OPERATOR_AI_LEDGER is ignored
(it used to switch enforcement on; absence of it no longer means anything). A chargeable call (xAI chat/stream/vision/probe,
xAI images/video/speech, Higgsfield jobs, ElevenLabs voice creation, the evaluation runner) may go out only when ALL hold:
  1. the ledger exists and is healthy: identity + chain + head pointer verify (missing/lost/truncated/hash mismatch => deny);
  2. a human-written activation record (OPERATOR_AI_LEDGER_ACTIVATION) binds approver, candidate commit, primary model,
     provider, pricing table version AND sha256, rubric id, cap and THIS ledger's id, and carries at least one approval;
  3. the pricing entry for the exact model and unit is VERIFIED (verified_by / verified_at / source filled in by a human);
     placeholder or unverified pricing => deny with reason "pricing not verified";
     Higgsfield member workspaces use media_approval. The owner workspace uses `_owner_higgsfield`
     (listed per-unit ceiling + daily caps) when the API key is configured. While the ledger is not activated
     that allowance may use a listed ceiling even if the row is still a placeholder. An activated ledger still
     denies unverified pricing unless the shipped table has a verified row for that exact Higgsfield endpoint,
     so a submit cannot leave the box on a placeholder price. The owner allowance does not mark the price verified;
  4. an approval in that record binds the call: tenant, member, purpose, provider, model, per-call max cost, approval total;
  5. a reservation for the worst-case estimate fits under the per-call max, the approval total, the activation lifetime
     ceiling (TOTAL_CAP_USD $40 unless OPERATOR_AI_STANDING_LIFETIME_USD raises it, or the owner turns that ceiling off)
     and, for smoke purposes, the $15 smoke cap. Reserved + committed + UNKNOWN all count;
  6. (xAI only) a key is present and verified by a real call since the last failure (the 'probe' purpose is the exception).

Money rules (CLAUDE_CODE_COVERAGE_BUILD_PROMPTS.md Package 42):
  * TOTAL_CAP_USD = 40.00 is the ceiling for the whole paid evaluation; SMOKE_CAP_USD = 15.00 is INCLUDED in it, never added.
  * A cap is a CEILING, NOT activation permission. Nothing can spend until a human writes the activation record.
  * Outstanding reservations and UNKNOWN outcomes (request sent, result unclear) count against the caps until a human
    reconciles them with evidence. Reservations left open by a process that ended (restart/crash) become UNKNOWN on recover(),
    never free. There is deliberately no API to reset, delete, top up or clear.
  * Entry kinds: identity, reserve, commit, release, unknown, reconcile, hold, note.

Concurrency: every read-check-append runs under a process-local RLock AND an exclusive file lock on ai_ledger/.lock
(fcntl.flock; on Windows the venv's fcntl shim maps it onto msvcrt byte-range locks), so parallel reservations from threads
or worker processes can never jointly exceed a cap. Each process holds ai_ledger/owners/<token>.lock while alive; recover()
uses that to tell a live process's in-flight reservation from one orphaned by a restart.

The ledger is never created implicitly: a human runs `python -m operator_ai.ai_ledger init` once. Supplier/verifier: supplier()
reports where the key comes from (env/file/none) and a sha256 fingerprint prefix only - the key is never stored or logged.
"""
from . import swallowed as _sw   # audit 596beae5 item 31: swallowed exceptions on outbound paths are logged
import contextlib
import contextvars
import datetime as _dt
import hashlib
import json
import os
import re
import subprocess
import threading
import time
import uuid
from decimal import Decimal, ROUND_HALF_EVEN
from pathlib import Path

from . import config

try:
    import fcntl as _fcntl
except ImportError:          # Windows without the venv shim
    _fcntl = None
try:
    import msvcrt as _msvcrt
except ImportError:
    _msvcrt = None

TOTAL_CAP_USD = 40.00          # ceiling for the whole paid evaluation
SMOKE_CAP_USD = 15.00          # ceiling for the smoke slice; INCLUDED in TOTAL_CAP_USD (not additive)
SMOKE_PURPOSE_PREFIX = "smoke"  # reservations whose purpose starts with this count against the smoke cap too
PROVIDER = "xai"
PRICING_FILE = Path(__file__).resolve().parent / "ai_pricing.json"
GENESIS = "0" * 64
ENTRY_OPS = ("identity", "reserve", "commit", "release", "unknown", "reconcile", "hold", "note")
ACTIVATION_FIELDS = ("approver", "candidate_commit", "model", "provider", "pricing_version", "pricing_sha256", "rubric_id",
                     "cap_usd", "ledger_id")
APPROVAL_FIELDS = ("id", "tenant", "member", "purpose", "provider", "model", "max_cost_usd", "max_total_usd")
# Optional record-level limits (17 Nov, one-shot eval approval). When present they are enforced, never ignored:
#   expires_at      ISO-8601 UTC; at or after it the record is HELD ("activation expired").
#   max_total_usd   hard ceiling on everything counted (reserved+committed+unknown) under ALL of this record's approvals together.
#   single_use_run  true: every call must carry a run id (ai_ledger.binding(run=...)); once one run has a reservation under this
#                   record that was not released (i.e. it spent or may have spent), any other run id is refused. Requires expires_at.
ACTIVATION_LIMIT_FIELDS = ("expires_at", "max_total_usd", "single_use_run")
SINGLE_USE_MAX_HOURS = 48   # a single-use record may not live longer than this from approved_at
UNITS = ("tokens", "image", "image_input", "video_second", "audio_second", "tts_kchar", "job", "call")
PROBE_PURPOSE = "probe"   # llm._probe_bg's 1-token check: the only purpose allowed while the xAI supplier is unverified,
                          # because that check IS how the supplier becomes verified. It still needs every other condition.
NEVER_BILLED_HTTP = (401, 402, 403, 404, 429)   # provider rejections that are not processed/billed -> release

_lock = threading.RLock()
_depth = [0]
_lfh = [None]
_BIND = contextvars.ContextVar("opai_spend_binding", default=None)
_CHARGE = contextvars.ContextVar("opai_spend_charge", default=None)


class LedgerError(Exception):
    pass


_SECRETISH = re.compile(r"(xai-|Bearer\s+|sk-|hf_|ghp_|gho_)[A-Za-z0-9_\-]{6,}", re.I)


def log_block(code, reason):
    """One line in the process log for every spend-ledger denial. Never includes a key or token."""
    safe = _SECRETISH.sub(r"\1[REDACTED]", str(reason or ""))[:300]
    print(f"[ai_ledger] AI call blocked by spend check ({code}): {safe}", flush=True)


class LedgerHeld(LedgerError):
    """A chargeable call is denied. .code is a stable machine code, .reason the plain sentence shown to people."""
    code = "held"

    def __init__(self, reason, code=None):
        super().__init__(reason)
        self.reason = str(reason)
        if code:
            self.code = code
        try: log_block(self.code, self.reason)
        except Exception: _sw.note("ai_ledger.log_block")


class LedgerExists(LedgerError):
    pass


class LedgerOverCap(LedgerHeld):
    code = "over_cap"


SpendDenied = LedgerHeld   # the name callers outside this module use


def blocked_message(e) -> str:
    """The one sentence the UI/chat shows when spend is denied: plainly 'AI spend is blocked' and why."""
    return f"AI spend blocked: {getattr(e, 'reason', str(e))}"


# ---------------------------------------------------------------- paths / helpers
def _dir() -> Path: return Path(config.DATA_DIR) / "ai_ledger"
def _ledger_path() -> Path: return _dir() / "ledger.jsonl"
def _id_path() -> Path: return _dir() / "ledger_id.json"
def _head_path() -> Path: return _dir() / "ledger_head.json"
def _now() -> str: return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")
def _canon(d) -> str: return json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
def _h(e) -> str: return hashlib.sha256(_canon({k: v for k, v in e.items() if k != "h"}).encode()).hexdigest()
USD_QUANTUM = Decimal("0.000001")   # ledger amounts are exact to the micro-dollar, ROUND_HALF_EVEN


def _dx(x) -> Decimal:
    """Exact Decimal for a ledger amount. JSON floats in existing entries are read through repr() (their shortest round-trip
    text, i.e. exactly what was written), so every sum over the chain is exact; nothing is accumulated in binary floats."""
    if x is None: return Decimal(0)
    if isinstance(x, Decimal): return x
    if isinstance(x, bool): raise ValueError("a boolean is not an amount")
    if isinstance(x, float): return Decimal(repr(x))
    return Decimal(str(x).strip())


def _qd(x) -> Decimal: return _dx(x).quantize(USD_QUANTUM, rounding=ROUND_HALF_EVEN)


def _usd(x) -> float:
    """Storage/presentation form: the exact amount rounded half-even to 6 dp, emitted as a JSON number. The file format is unchanged
    (entries were always 6-dp JSON numbers), so the identity and hash chain of existing ledgers still verify."""
    return float(_qd(x))


def enforce() -> bool:
    """Always True. The gate is mandatory; OPERATOR_AI_LEDGER no longer switches anything (it can never make the gate looser)."""
    return True


def _flock(fh, nonblocking=False):
    if _fcntl is not None:
        _fcntl.flock(fh, _fcntl.LOCK_EX | (_fcntl.LOCK_NB if nonblocking else 0))
        return
    if _msvcrt is None:
        raise LedgerHeld("no file-lock primitive on this platform: refusing to write the spend ledger", "no_lock")
    fd = fh.fileno()
    while True:
        try:
            os.lseek(fd, 0, os.SEEK_SET)
            _msvcrt.locking(fd, _msvcrt.LK_NBLCK, 1)
            return
        except OSError:
            if nonblocking:
                raise BlockingIOError("locked by another process")
            time.sleep(0.05)


def _funlock(fh):
    try:
        if _fcntl is not None:
            _fcntl.flock(fh, _fcntl.LOCK_UN)
        elif _msvcrt is not None:
            os.lseek(fh.fileno(), 0, os.SEEK_SET)
            _msvcrt.locking(fh.fileno(), _msvcrt.LK_UNLCK, 1)
    except OSError:
        _sw.note("ai_ledger._funlock")


@contextlib.contextmanager
def _locked():
    """Process-local RLock + cross-process exclusive file lock (only when the ledger dir exists; it is never created here)."""
    with _lock:
        top = _depth[0] == 0
        if top:
            fh = None
            if _dir().is_dir():
                fh = open(_dir() / ".lock", "a+b")
                _flock(fh)
            _lfh[0] = fh
        _depth[0] += 1
        try:
            yield
        finally:
            _depth[0] -= 1
            if top:
                fh, _lfh[0] = _lfh[0], None
                if fh is not None:
                    _funlock(fh)
                    fh.close()


# ---------------------------------------------------------------- process liveness (restart recovery)
_OWN = {"pid": None, "token": None, "fh": {}}


def _token() -> str:
    if _OWN["pid"] != os.getpid():   # new process (spawn or fork): new identity, never inherit the parent's
        _OWN.update(pid=os.getpid(), token="p-" + uuid.uuid4().hex[:16], fh={})
    return _OWN["token"]


def _ensure_owner():
    tok = _token()
    key = str(_dir())
    if key in _OWN["fh"]:
        return tok
    od = _dir() / "owners"
    od.mkdir(exist_ok=True)
    fh = open(od / f"{tok}.lock", "a+b")
    _flock(fh, nonblocking=True)
    _OWN["fh"][key] = fh
    return tok


def _owner_alive(tok) -> bool:
    if not tok:
        return False
    if tok == _token():
        return True
    p = _dir() / "owners" / f"{tok}.lock"
    if not p.exists():
        return False
    try:
        fh = open(p, "a+b")
    except OSError:
        _sw.note("ai_ledger._owner_alive")
        return True
    try:
        _flock(fh, nonblocking=True)
    except OSError:
        fh.close()
        return True
    _funlock(fh)
    fh.close()
    try:
        p.unlink()
    except OSError:
        _sw.note("ai_ledger._owner_alive")
    return False


# ---------------------------------------------------------------- pricing
def _pricing_path() -> Path:
    p = os.environ.get("OPERATOR_AI_PRICING_FILE", "").strip()
    return Path(p) if p else PRICING_FILE


def pricing() -> dict:
    try:
        return json.loads(_pricing_path().read_text(encoding="utf-8"))
    except Exception:
        return {"version": None, "models": {}}


def pricing_version():
    return pricing().get("version")


def pricing_sha256():
    try:
        return hashlib.sha256(_pricing_path().read_bytes()).hexdigest()
    except Exception:
        _sw.note("ai_ledger.pricing_sha256")
        return None


def prices_fingerprint(path=None, *, before_rest_meter=False):
    """A1 (20 Nov): sha256 of the PRICES only (currency, units, every model row without its 'verification' block), so a byte-different
    copy of the same table (ai_activate.py re-writes /data/ai_activation/pricing.json with verified_by/verified_at and sorted keys)
    still matches. A real price change still changes it. None when the file can't be read."""
    try:
        d = json.loads(Path(path or _pricing_path()).read_text(encoding="utf-8"))
        rows = {m: {k: v for k, v in (r or {}).items() if k != "verification"} for m, r in (d.get("models") or {}).items()}
        if before_rest_meter:
            # Only reconstruct the pre-upgrade table. Never omit a named chat, vision or media rate.
            rows.pop("grok-voice-transcribe-2.0#rest", None)
        return hashlib.sha256(_canon({"currency": d.get("currency"), "units": d.get("units"), "models": rows}).encode()).hexdigest()
    except Exception:
        _sw.note("ai_ledger.prices_fingerprint")
        return None


def _standing_pricing_ok(rec) -> bool:
    """The standing approval's prices are the ones this process prices calls with: same file bytes, or the same prices."""
    if str(rec.get("pricing_sha256")) == str(pricing_sha256()): return True
    cur = prices_fingerprint()
    if cur is None: return False
    expected = rec.get("pricing_prices_sha256")
    if expected == cur: return True
    # The b05601cb standing approval covers chat, stream, vision and probe only.
    # An additive, separately approved REST speech meter must not turn off those calls.
    # Require an exact match of EVERY previous price and never grant the new meter.
    meter = "grok-voice-transcribe-2.0#rest"
    if "stt" not in STANDING_PURPOSES and isinstance(rec.get("models"), list) and meter not in rec["models"]:
        if not expected and rec.get("pricing_sha256") == "0b7c89c640e1ad08132ec1bd2068945d563b74df0a6144a40b02f478a4b9b878":
            # Legacy approval with only the byte digest of b05601cb's shipped file.
            expected = "8140cd2ebf360257349c39d3b540cb794e89147f178c796fa26133748fc4e3c8"
        if expected and expected == prices_fingerprint(before_rest_meter=True): return True
    if expected: return False
    try: shipped_sha = hashlib.sha256(PRICING_FILE.read_bytes()).hexdigest()
    except Exception: _sw.note("ai_ledger._standing_pricing_ok"); return False
    return str(rec.get("pricing_sha256")) == shipped_sha and prices_fingerprint(PRICING_FILE) == cur   # older records bound the shipped file


def _shipped_models():
    try:
        return json.loads(PRICING_FILE.read_text(encoding="utf-8")).get("models") or {}
    except Exception:
        _sw.note("ai_ledger._shipped_models")
        return {}


def _verified_row(row):
    v = (row or {}).get("verification") or {}
    return bool(row) and v.get("verified") is True and str(v.get("verified_by") or "").strip() and str(v.get("verified_at") or "").strip() and str(v.get("source") or "").strip()


def _production_pricing_copy():
    path = os.environ.get("OPERATOR_AI_PRICING_FILE", "").strip().replace("\\", "/")
    return path.endswith("/ai_activation/pricing.json")


def _row(model):
    key = str(model or "")
    row = (pricing().get("models") or {}).get(key)
    # Production keeps a disk copy of the table from activation day. If that copy still has an
    # unverified Higgsfield placeholder, use the shipped verified row so a deploy can unblock ads
    # without rewriting the activation hash. Tests and any other pricing path stay on the active file.
    # Only the new REST-specific meter can be absent from a pre-upgrade disk copy.
    # The general speech placeholder stays unverified. Approval checks still apply.
    if (key.startswith("higgsfield:") or (key == "grok-voice-transcribe-2.0#rest" and row is None)) and _production_pricing_copy() and not _verified_row(row):
        shipped = _shipped_models().get(key)
        if _verified_row(shipped):
            return shipped
    return row


def price_problem(model, unit=None):
    """None when the entry for this exact model (and unit, if given) is present and VERIFIED; else (code, plain reason)."""
    row = _row(model)
    if not row:
        return "pricing_missing", f"no pricing entry for model {model!r} in pricing table {pricing_version()!r}"
    if unit and row.get("unit", "tokens") != unit:
        return "pricing_unit_mismatch", f"pricing entry for {model!r} is per {row.get('unit', 'tokens')!r}, the call is per {unit!r}"
    v = row.get("verification") or {}
    if not (v.get("verified") is True and str(v.get("verified_by") or "").strip() and str(v.get("verified_at") or "").strip()
            and str(v.get("source") or "").strip()):
        return "pricing_unverified", f"pricing not verified for {model!r} ({row.get('unit', 'tokens')}): placeholder price, no verified_by/verified_at/source"
    if row.get("unit", "tokens") == "tokens":
        if not all(isinstance(row.get(k), (int, float)) and row[k] >= 0 for k in ("prompt", "completion")):
            return "pricing_invalid", f"pricing entry for {model!r} has no usable token prices"
    elif not (isinstance(row.get("per_unit"), (int, float)) and row["per_unit"] >= 0):
        return "pricing_invalid", f"pricing entry for {model!r} has no usable per-unit price"
    return None


def pricing_verified(model, unit=None) -> bool:
    return price_problem(model, unit) is None


def estimate(model, prompt_tokens, completion_tokens):
    """USD for the given token counts under the pricing table (verified or not), or None when the model is unknown."""
    row = _row(model)
    if not row or row.get("unit", "tokens") != "tokens":
        return None
    try:
        lc = row.get("long_context") or {}   # 16 Nov: grok-4.20 bills the whole request at the higher rate from 200k prompt tokens
        if lc.get("threshold_prompt_tokens") and int(prompt_tokens or 0) >= int(lc["threshold_prompt_tokens"]):
            row = {**row, "prompt": lc.get("prompt", row["prompt"]), "completion": lc.get("completion", row["completion"])}
        return _usd(_dx(prompt_tokens or 0) / 1000 * _dx(row["prompt"]) + _dx(completion_tokens or 0) / 1000 * _dx(row["completion"]))
    except Exception:
        _sw.note("ai_ledger.estimate")
        return None


def estimate_units(model, units):
    """USD for `units` of a per-unit priced model (images, seconds, kchars, jobs, calls), or None when it cannot be priced."""
    row = _row(model)
    if not row or row.get("unit", "tokens") == "tokens":
        return None
    try:
        return _usd(_dx(row["per_unit"]) * _dx(units))
    except Exception:
        _sw.note("ai_ledger.estimate_units")
        return None


IMAGE_INPUT_TOKENS = 2000   # worst-case prompt-token allowance per image sent as vision input (pre-call estimate only)


def estimate_request(model, messages, max_tokens, images=0):
    """Pre-call worst-case estimate: prompt chars/4 (rounded up) + an allowance per input image + the full max_tokens completion."""
    chars = 0
    for m in (messages or []):
        c = (m or {}).get("content", "")
        if isinstance(c, list):
            chars += sum(len(str(p.get("text", ""))) for p in c if isinstance(p, dict))
        else:
            chars += len(str(c))
    return estimate(model, (chars + 3) // 4 + 16 + int(images or 0) * IMAGE_INPUT_TOKENS, int(max_tokens or 0))


WORST_CASE_PER_MESSAGE_TOKENS = 8   # role + framing tokens a provider adds around each message


def worst_case_request(model, messages, max_tokens, images=0):
    """Audit 596beae5 item 23: the amount HELD against the caps before a token call. estimate_request guesses 4 characters a token;
    digits, symbols, code, JSON and non-English text run well above that, so a call could settle for more than was reserved and
    carry the total past the cap ($0.30285 committed on a $0.30 cap). A token is never shorter than one UTF-8 byte, so the byte
    length of everything sent (plus framing per message and the per-image allowance) bounds the prompt, and max_tokens bounds the
    completion. The hold is this worst case; the true cost replaces it when the call settles. None when the model can't be priced."""
    nbytes, n = 0, 0
    for m in (messages or []):
        n += 1
        c = (m or {}).get("content", "")
        if isinstance(c, list):
            nbytes += sum(len(str(p.get("text", "")).encode("utf-8", "replace")) for p in c if isinstance(p, dict))
        else:
            nbytes += len(str(c).encode("utf-8", "replace"))
        nbytes += len(str((m or {}).get("role", "")))
    return estimate(model, nbytes + 16 + n * WORST_CASE_PER_MESSAGE_TOKENS + int(images or 0) * IMAGE_INPUT_TOKENS, int(max_tokens or 0))


def cost_from_usage(model, usage):
    """Actual cost from an API usage block: a provider-reported cost wins, else the pricing table."""
    u = usage or {}
    for k in ("cost", "cost_usd", "total_cost"):
        if isinstance(u.get(k), (int, float)):
            return _usd(u[k])
    if "prompt_tokens" not in u and "completion_tokens" not in u:
        return None
    return estimate(model, u.get("prompt_tokens", 0), u.get("completion_tokens", 0))


# ---------------------------------------------------------------- identity, chain, head
_ENTRIES_CACHE = {}   # t984u: path -> ((size, content hash), entries). The owner AI-spend panel replayed the whole ledger ~20 times (15-20 s).


def _read_entries():
    p = _ledger_path()
    import hashlib
    try: raw = p.read_bytes()
    except FileNotFoundError:
        return []
    key = (len(raw), hashlib.blake2b(raw, digest_size=16).digest())   # keyed on the exact bytes: a same-size rewrite (tamper) is re-read
    hit = _ENTRIES_CACHE.get(str(p))
    if hit and hit[0] == key:
        return [dict(e) for e in hit[1]]
    out = _parse_lines(raw.decode("utf-8").split("\n"))   # same line split as reading the file (never splitlines: \u2028 inside a value)
    _ENTRIES_CACHE.clear(); _ENTRIES_CACHE[str(p)] = (key, out)
    return [dict(e) for e in out]


def _parse_lines(lines):
    out = []
    if True:
        for line in lines:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except Exception:
                out.append({"_corrupt": line})
    return out


def _read_head():
    try:
        return json.loads(_head_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        _sw.note("ai_ledger._read_head")
        return None
    except Exception:
        return {"_corrupt": True}


def _write_head(e):
    p = _head_path()
    tmp = p.with_name(f".head.{os.getpid()}.tmp")
    tmp.write_text(_canon({"seq": e["seq"], "h": e["h"]}) + "\n", encoding="utf-8")
    for i in range(20):
        try:
            os.replace(tmp, p)
            return
        except PermissionError:   # Windows: a reader in another process briefly holds it
            time.sleep(0.05)
    os.replace(tmp, p)


def verify() -> dict:
    """Walk the chain. ok only if every line parses, seq is contiguous from 1, prev links, h recomputes, the identity line
    matches ledger_id.json and the head pointer matches (so a truncated ledger is caught). Never repairs anything."""
    with _locked():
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
            head = _read_head()
            if head is None: rep.update(ok=False, broken_at=len(entries), reason="head pointer missing (ledger state unknown)"); return rep
            if head.get("_corrupt"): rep.update(ok=False, broken_at=len(entries), reason="head pointer unreadable"); return rep
            hs = int(head.get("seq") or 0)
            if len(entries) < hs:
                rep.update(ok=False, broken_at=len(entries) + 1, reason=f"ledger truncated: head says {hs} entries, file has {len(entries)}"); return rep
            if len(entries) > hs + 1:
                rep.update(ok=False, broken_at=hs + 2, reason=f"entries beyond the head pointer ({len(entries)} > {hs}+1)"); return rep
            if hs and entries[hs - 1].get("h") != head.get("h"):
                rep.update(ok=False, broken_at=hs, reason="head hash mismatch (ledger replaced or rewritten)"); return rep
        elif idf.exists():
            rep.update(ok=False, broken_at=0, reason="identity file exists but the ledger is empty (ledger removed?)")
        elif _head_path().exists():
            rep.update(ok=False, broken_at=0, reason="head pointer exists but the ledger is gone (ledger removed?)")
        return rep


def health() -> dict:
    """{'ok', 'code', 'reason'}: ledger_missing (never initialised), ledger_lost (files missing/truncated) or ledger_corrupt."""
    with _locked():
        idp, lp, hp = _id_path(), _ledger_path(), _head_path()
        if not (idp.exists() or lp.exists() or hp.exists()):
            return {"ok": False, "code": "ledger_missing",
                    "reason": "the spend ledger is not set up (a human must initialise it once: python -m operator_ai.ai_ledger init)"}
        v = verify()
        if v["ok"]:
            if not lp.exists() or v["entries"] == 0:
                return {"ok": False, "code": "ledger_lost", "reason": "the spend ledger is missing its entries (ledger lost)"}
            return {"ok": True, "code": "ok", "reason": None, "entries": v["entries"]}
        lost = any(t in (v["reason"] or "") for t in ("truncated", "missing", "removed", "gone", "empty"))
        return {"ok": False, "code": "ledger_lost" if lost else "ledger_corrupt",
                "reason": f"the spend ledger failed its integrity check (chain broken at {v['broken_at']}: {v['reason']})"}


def _append(entry: dict) -> dict:
    """Append one chained line + move the head pointer. Refuses when the existing chain does not verify (fail closed)."""
    with _locked():
        entries = _read_entries()
        if entries or _id_path().exists() or _head_path().exists():
            v = verify()
            if not v["ok"]:
                raise LedgerHeld(f"the spend ledger failed its integrity check (chain broken at {v['broken_at']}: {v['reason']}); refusing to append",
                                 "ledger_corrupt")
        seq = len(entries) + 1
        prev = entries[-1]["h"] if entries else GENESIS
        e = dict(entry, seq=seq, ts=_now(), prev=prev)
        e["h"] = _h(e)
        with open(_ledger_path(), "a", encoding="utf-8") as f:
            f.write(_canon(e) + "\n")
            f.flush()
            try: os.fsync(f.fileno())
            except Exception: _sw.note("ai_ledger._append")
        _write_head(e)
        return e


def init_ledger() -> dict:
    """Create THE ledger for this data dir (a deliberate human step). Raises LedgerExists if any identity, ledger or head
    already exists: a second ledger/identity can never be created here, which is what makes 'reset by new ledger' impossible."""
    _dir().mkdir(parents=True, exist_ok=True)
    with _locked():
        if _id_path().exists() or _ledger_path().exists() or _head_path().exists():
            raise LedgerExists("an AI ledger already exists in this data dir; a second one may not be created")
        lid = "ldg-" + uuid.uuid4().hex
        e = _append({"op": "identity", "ledger_id": lid, "total_cap_usd": TOTAL_CAP_USD, "smoke_cap_usd": SMOKE_CAP_USD,
                     "smoke_included_in_total": True, "provider": PROVIDER})
        _id_path().write_text(_canon({"ledger_id": lid, "created": e["ts"], "h": e["h"]}) + "\n", encoding="utf-8")
        return {"ledger_id": lid, "created": e["ts"], "h": e["h"]}


def identity() -> dict:
    """The fixed identity record, cross-checked against the chain. Never creates one (see init_ledger)."""
    with _locked():
        h = health()
        if not h["ok"]:
            raise LedgerHeld(h["reason"], h["code"])
        idd = json.loads(_id_path().read_text(encoding="utf-8"))
        return {"ledger_id": idd.get("ledger_id"), "created": idd.get("created"), "h": idd.get("h")}


def _ledger_id_on_disk():
    try:
        return json.loads(_id_path().read_text(encoding="utf-8")).get("ledger_id")
    except Exception:
        _sw.note("ai_ledger._ledger_id_on_disk")
        return None


# ---------------------------------------------------------------- supplier / verifier
def supplier() -> dict:
    """Where the xAI key comes from and whether the provider has answered it since the last failure. Never returns the key."""
    from . import llm
    key = ""
    try: key = llm._load_key() or ""
    except Exception: key = ""
    src = getattr(llm, "KEY_SOURCE", "none")
    if key and src == "none": src = "env"
    if not key: src = "none"
    fp = hashlib.sha256(key.encode()).hexdigest()[:8] if key else None
    st = dict(llm._ST)
    verified = bool(key) and bool(st.get("last_ok")) and (not st.get("last_err_at") or st["last_ok"] > st["last_err_at"])
    return {"source": src, "fingerprint": fp, "verified": verified}


_CAND = {"at": 0.0, "val": None}


def current_candidate():
    """The candidate commit this process runs: OPERATOR_AI_CANDIDATE_COMMIT, else git HEAD of the repo (cached 30 s), else None."""
    c = os.environ.get("OPERATOR_AI_CANDIDATE_COMMIT", "").strip()
    if c: return c
    if time.time() - _CAND["at"] < 30: return _CAND["val"]
    val = None
    try:
        r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(config.ROOT), capture_output=True, text=True, timeout=5)
        if r.returncode == 0 and r.stdout.strip(): val = r.stdout.strip()
    except Exception:
        _sw.note("ai_ledger.current_candidate")
    if not val:   # a container without .git (Render): the commit the host deployed
        val = next(((os.environ.get(k) or "").strip() for k in ("RENDER_GIT_COMMIT", "SOURCE_COMMIT", "GIT_COMMIT") if (os.environ.get(k) or "").strip()), None)
    _CAND.update(at=time.time(), val=val)
    return val


def _read_activation():
    p = os.environ.get("OPERATOR_AI_LEDGER_ACTIVATION", "").strip()
    if not p: return None, "no activation record (OPERATOR_AI_LEDGER_ACTIVATION unset)"
    try: rec = json.loads(Path(p).read_text(encoding="utf-8"))
    except FileNotFoundError: return None, "activation file absent"
    except Exception as ex: return None, f"activation file unreadable: {type(ex).__name__}"
    if not isinstance(rec, dict): return None, "activation file is not a JSON object"
    return rec, None


def _approval_problems(rec) -> list:
    aps = rec.get("approvals")
    if not isinstance(aps, list) or not aps:
        return ["activation has no approvals (each paid call must be bound to tenant, member, purpose, model and max cost)"]
    out, seen = [], set()
    for i, a in enumerate(aps):
        if not isinstance(a, dict): out.append(f"approval #{i + 1} is not an object"); continue
        miss = [f for f in APPROVAL_FIELDS if a.get(f) in (None, "")]
        if miss: out.append(f"approval #{i + 1} missing: {', '.join(miss)}"); continue
        if a["id"] in seen: out.append(f"approval id {a['id']!r} repeated")
        seen.add(a["id"])
        if a["model"] == "*" or a["purpose"] == "*" or a["provider"] == "*":
            out.append(f"approval {a['id']!r}: provider, model and purpose must be named, not '*'")
        try:
            mc, mt = _dx(a["max_cost_usd"]), _dx(a["max_total_usd"])
            if not (mc.is_finite() and mt.is_finite()): raise ValueError("not finite")
            if mc <= 0 or mt <= 0 or mc > mt: out.append(f"approval {a['id']!r}: max_cost_usd/max_total_usd must be positive and per-call <= total")
            if mt > _dx(rec.get("cap_usd") or 0): out.append(f"approval {a['id']!r}: max_total_usd exceeds the activation cap")
        except Exception:
            out.append(f"approval {a['id']!r}: max_cost_usd/max_total_usd not numbers")
    return out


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
        cap = _dx(rec.get("cap_usd"))
        ceiling = activation_cap_ceiling()
        # Unset env: ceiling is TOTAL_CAP_USD ($40), so a record above $40 is still refused.
        # A higher OPERATOR_AI_STANDING_LIFETIME_USD raises that bound. unlimited/none or
        # OPERATOR_AI_SPEND_CAP_DISABLED turns the upper bound off; the amount must still be positive.
        too_high = ceiling is not None and cap > ceiling
        if not cap.is_finite() or cap <= 0 or too_high:
            shown = TOTAL_CAP_USD if ceiling is None or ceiling == _dx(TOTAL_CAP_USD) else ceiling
            out.append(f"cap_usd: activation={cap} exceeds TOTAL_CAP_USD={shown} or is not positive")
    except Exception:
        out.append("cap_usd: not a number")
    out += _limit_problems(rec)
    return out


def _parse_ts(v):
    """Aware UTC datetime from an ISO-8601 string (a trailing Z is accepted; a naive value is read as UTC), else None."""
    try:
        t = _dt.datetime.fromisoformat(str(v).strip().replace("Z", "+00:00"))
    except Exception:
        _sw.note("ai_ledger._parse_ts")
        return None
    return t if t.tzinfo else t.replace(tzinfo=_dt.timezone.utc)


def _limit_problems(rec, now=None) -> list:
    """Problems with the optional record-level limits (expires_at, max_total_usd, single_use_run). Empty when absent or valid."""
    out = []
    now = now or _dt.datetime.now(_dt.timezone.utc)
    exp = rec.get("expires_at")
    if exp not in (None, ""):
        t = _parse_ts(exp)
        if t is None: out.append(f"expires_at: {exp!r} is not an ISO-8601 time")
        elif now >= t: out.append(f"activation expired at {t.isoformat(timespec='seconds')}: write a new record to spend again")
    if rec.get("max_total_usd") not in (None, ""):
        try:
            mt = _dx(rec["max_total_usd"])
            if not mt.is_finite() or mt <= 0: out.append("max_total_usd: must be a positive amount")
            elif mt > _dx(rec.get("cap_usd") or 0): out.append("max_total_usd: exceeds the record's cap_usd")
        except Exception:
            out.append("max_total_usd: not a number")
    su = rec.get("single_use_run")
    if su not in (None, False):
        if su is not True: out.append("single_use_run: must be true or absent")
        elif exp in (None, ""): out.append("single_use_run: a single-use record must carry expires_at")
        else:
            t, a = _parse_ts(exp), _parse_ts(rec.get("approved_at"))
            if a is None: out.append("single_use_run: a single-use record must carry approved_at")
            elif t is not None and t - a > _dt.timedelta(hours=SINGLE_USE_MAX_HOURS):
                out.append(f"expires_at: a single-use record may last at most {SINGLE_USE_MAX_HOURS} h from approved_at")
    return out


def _record_limit_check(act, res, run, est) -> tuple:
    """(code, reason) when the record-level limits refuse a call of est (Decimal) for run, else None. res = _state()."""
    lim = act.get("limits") or {}
    ids = {a["id"] for a in act.get("approvals") or []}
    mine = [r for r in res.values() if r.get("approval_id") in ids]
    if lim.get("single_use_run"):
        if not run: return "no_run", "this approval is single-use: the call must carry a run id (ai_ledger.binding(run=...))"
        other = sorted({str(r.get("run")) for r in mine if r["state"] != "released" and r.get("run") != run})
        if other: return "single_use_spent", f"this approval is single-use and was already used by run {other[0]}: write a new record for another run"
    if lim.get("max_total_usd") not in (None, ""):
        used, mt = _dsum(_counted_d(r) for r in mine), _activation_approval_total(lim["max_total_usd"], bool(lim.get("single_use_run")))
        if used + est > mt or (est == 0 and used >= mt):
            return "over_record_total", f"over this approval's ${mt:.2f} total: {used:.4f}+{est:.4f} (reserved+committed+unknown count)"
    return None


def activation() -> dict:
    """ACTIVE only when a human-written activation record binds exactly this process and this ledger: candidate commit, primary
    model (config.LLM_MODEL, which must be priceable), provider, pricing table version + sha256, rubric, ledger id, and carries
    well-formed approvals. Otherwise HELD with the reasons."""
    rec, err = _read_activation()
    if err: return {"state": "HELD", "reasons": [err], "record": None, "cap_usd": 0.0, "approvals": []}
    model = config.LLM_MODEL
    reasons = verify_requirements(current_candidate(), model, PROVIDER, pricing_version(), rec.get("rubric_id"))
    if not any(r.startswith("activation missing field") for r in reasons):
        if str(rec.get("pricing_sha256")) != str(pricing_sha256()):
            reasons.append("pricing_sha256: the pricing table changed since activation (or the record names another table)")
        lid = _ledger_id_on_disk()
        if lid is None: reasons.append("ledger_id: no spend ledger in this data dir")
        elif str(rec.get("ledger_id")) != lid: reasons.append(f"ledger_id: activation={rec.get('ledger_id')!r} ledger={lid!r} (a different or re-created ledger)")
        reasons += _approval_problems(rec)
    if estimate(model, 1, 1) is None: reasons.append(f"model {model!r} not in pricing table {pricing_version()!r}: cannot estimate")
    if current_candidate() is None: reasons.append("candidate commit unknown (set OPERATOR_AI_CANDIDATE_COMMIT or run inside the repo)")
    shown = {k: rec.get(k) for k in ACTIVATION_FIELDS}
    limits = {k: rec.get(k) for k in ACTIVATION_LIMIT_FIELDS if rec.get(k) not in (None, "")}
    shown.update(limits)
    if reasons: return {"state": "HELD", "reasons": reasons, "record": shown, "cap_usd": 0.0, "approvals": [], "limits": limits}
    return {"state": "ACTIVE", "reasons": [], "record": shown,
            "cap_usd": float(effective_activation_cap(rec["cap_usd"], bool(rec.get("single_use_run")))),   # B1: env lifetime, not clamped back to $40
            "approvals": [dict(a) for a in rec["approvals"]], "limits": limits}


# ---------------------------------------------------------------- standing member approval (P6 item 1)
# Normal member usage (chat, stream, vision, probe) runs on a STANDING approval, separate from the per-commit activation record above
# (which stays the path for evals and one-off approvals). It lives at $OPERATOR_DATA_DIR/ai_activation/standing.json, written by
# `scripts/ai_standing.py`, and is NOT bound to the deployed commit, so it survives deploys. OFF until that file exists with
# enabled=true. It IS bound to this ledger's id and to the pricing table's sha256 (a price change needs a fresh approval).
# Caps: per-call, global per UTC day, per tenant per UTC day, and a lifetime total for the standing path. When Junior sets
# OPERATOR_AI_DAILY_CAP_USD / OPERATOR_AI_TENANT_DAILY_CAP_USD to a positive amount (typo-guarded at $2,000), that amount is
# the effective daily cap: it lifts a lower standing record and also lowers a higher one. 0 or an invalid value does not mean
# the cap is off; it is ignored. When the env var is unset, the effective cap stays the lower of the record and the config
# default. The lifetime total is lifted the same way by OPERATOR_AI_STANDING_LIFETIME_USD (see _lifted).
STANDING_PURPOSES = ("chat", "stream", "vision", "probe")
STANDING_MAX_TOTAL_USD = 5.00   # the launch limit: the DEFAULT lifetime ceiling (FINAL B1: only Junior raises it, see standing_max_total)

def standing_max_total():
    """FINAL B1: the lifetime ceiling for the standing member path. $5.00 unless Junior sets OPERATOR_AI_STANDING_LIFETIME_USD on Render
    (his written approval, his env change; code never raises it). Capped at TOTAL_CAP_USD-independent $2,000 as a typo guard."""
    try: v = float(os.environ.get("OPERATOR_AI_STANDING_LIFETIME_USD", "").strip() or STANDING_MAX_TOTAL_USD)
    except ValueError: v = STANDING_MAX_TOTAL_USD
    return v if 0 < v <= 2000 else STANDING_MAX_TOTAL_USD

def env_lifetime():
    """B1 (19 Nov live): Junior's OPERATOR_AI_STANDING_LIFETIME_USD, as a Decimal, when he has set a positive amount (else None).
    It is THE lifetime ceiling: the dashboard cap, the member standing total, the app approvals' totals and ai_activate's limit all
    read it, so a $5 written into an older record no longer overrides his env. Single-use eval records keep their own run total.
    The activation path used to clamp this back down to TOTAL_CAP_USD ($40). It no longer does: a higher value (within the $2,000
    typo guard) is the activation ceiling. "unlimited" / "none" are not amounts; see spend_cap_disabled()."""
    raw = os.environ.get("OPERATOR_AI_STANDING_LIFETIME_USD", "").strip()
    if not raw: return None
    try: ok = 0 < float(raw) <= 2000
    except ValueError: ok = False
    return _dx(standing_max_total()) if ok else None


def _lifted(v, single_use=False):
    """A record's total (Decimal), raised to the env lifetime when Junior set one; single-use eval totals are never lifted."""
    e = env_lifetime()
    return max(_dx(v), e) if (e is not None and not single_use) else _dx(v)


# Finite stand-in used only when the owner turns the activation ceiling off, so summary math (remaining, used percent)
# stays defined. It is not a budget a real deployment can reach. Per-call maximums still apply.
_ACTIVATION_UNCAPPED_USD = Decimal("1000000000")
_CAP_OFF_WORDS = ("unlimited", "none")


def spend_cap_disabled() -> bool:
    """True when the owner turned the activation lifetime ceiling off.
    OPERATOR_AI_SPEND_CAP_DISABLED=1 (also true/yes/on), or OPERATOR_AI_STANDING_LIFETIME_USD set to "unlimited" or "none".
    Unset, and any other value, leaves the ceiling on. Standing-member totals keep their own rule (standing_max_total)."""
    flag = os.environ.get("OPERATOR_AI_SPEND_CAP_DISABLED", "").strip().lower()
    if flag in ("1", "true", "yes", "on"):
        return True
    return os.environ.get("OPERATOR_AI_STANDING_LIFETIME_USD", "").strip().lower() in _CAP_OFF_WORDS


def activation_cap_ceiling():
    """Decimal ceiling for the activation path, or None when the owner turned it off.

    OPERATOR_AI_STANDING_LIFETIME_USD unset: TOTAL_CAP_USD ($40.00). A lower positive value does not lower this
    ceiling (a $14 env still allows a record up to $40; the record's own cap is what binds). A higher positive value
    inside the same $2,000 typo guard as standing_max_total() replaces the $40 ceiling. Invalid values (including
    amounts above $2,000) leave the $40 ceiling in place."""
    if spend_cap_disabled():
        return None
    life = env_lifetime()
    if life is None:
        return _dx(TOTAL_CAP_USD)
    return max(_dx(TOTAL_CAP_USD), life)


def effective_activation_cap(record_cap, single_use=False) -> Decimal:
    """The cap check() and summary() enforce for an activation record.

    Single-use eval records keep the total written on the record (never lifted, never opened by the disable switch).
    Otherwise a set OPERATOR_AI_STANDING_LIFETIME_USD raises a lower stored cap up to that ceiling, and the result is
    not clamped back to $40. When the ceiling is off, the uncapped stand-in is used so a ledger that has already
    passed $40 is not blocked."""
    lifted = _lifted(record_cap, single_use)
    if single_use:
        ceiling = activation_cap_ceiling()
        if ceiling is None:
            return lifted
        return min(ceiling, lifted)
    if spend_cap_disabled():
        return _ACTIVATION_UNCAPPED_USD
    return min(activation_cap_ceiling(), lifted)


def _activation_approval_total(max_total, single_use=False) -> Decimal:
    """An activation approval's (or record-level) total. Same numbers as _lifted unless the ceiling is off,
    in which case a stored $40 approval total does not keep blocking after the owner disabled the ceiling.
    Single-use totals are never opened."""
    if single_use:
        return _lifted(max_total, True)
    if spend_cap_disabled():
        return _ACTIVATION_UNCAPPED_USD
    return _lifted(max_total, False)


PAUSE_TODAY = ("AI answers are paused for today: today's AI allowance is used up. They're back tomorrow (after midnight UTC). "
               "Until then you get the built-in guidance, clearly labelled as such.")
PAUSE_TOTAL = "AI answers are paused for now: the AI allowance is used up. The owner has been told; they'll be back once it's topped up."

def member_pause_message(reason):
    """FINAL B1: the member-facing line for a blocked AI call (never names the provider or the ledger; never pretends to be AI)."""
    r = str(reason or "")
    if "used up" in r and "resets 00:00 UTC" in r: return PAUSE_TODAY
    if "used up" in r: return PAUSE_TOTAL
    return None
STANDING_FIELDS = ("id", "approver", "approved_at", "enabled", "ledger_id", "pricing_sha256", "models", "max_cost_usd",
                   "daily_global_usd", "daily_tenant_usd", "total_cap_usd")


def standing_path() -> Path:
    p = os.environ.get("OPERATOR_AI_STANDING_FILE", "").strip()
    return Path(p) if p else Path(config.DATA_DIR) / "ai_activation" / "standing.json"


def _cfg_usd(name, default):
    try: return _dx(os.environ.get(name, "").strip() or default)
    except Exception: return _dx(default)


def standing() -> dict:
    """OFF (no record / enabled false), HELD (record present but not valid here, with reasons) or ACTIVE with the effective caps."""
    p = standing_path()
    try: rec = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError: return {"state": "OFF", "reasons": ["no standing member approval (scripts/ai_standing.py not run)"], "record": None}
    except Exception as ex: return {"state": "HELD", "reasons": [f"standing approval unreadable: {type(ex).__name__}"], "record": None}
    if not isinstance(rec, dict): return {"state": "HELD", "reasons": ["standing approval is not a JSON object"], "record": None}
    if rec.get("enabled") is not True: return {"state": "OFF", "reasons": ["standing member approval switched off"], "record": rec}
    reasons = [f"standing approval missing: {f}" for f in STANDING_FIELDS if rec.get(f) in (None, "", [])]
    if not reasons:
        lid = _ledger_id_on_disk()
        if lid is None: reasons.append("ledger_id: no spend ledger in this data dir")
        elif str(rec["ledger_id"]) != lid: reasons.append(f"ledger_id: standing={rec['ledger_id']!r} ledger={lid!r}")
        if not _standing_pricing_ok(rec):
            reasons.append(f"pricing: the prices in {_pricing_path()} differ from the ones the standing approval was made with (re-run scripts/ai_standing.py)")
        try:
            caps = {k: _dx(rec[k]) for k in ("max_cost_usd", "daily_global_usd", "daily_tenant_usd", "total_cap_usd")}
            if any((not v.is_finite()) or v <= 0 for v in caps.values()): reasons.append("standing caps must be positive amounts")
            elif caps["total_cap_usd"] > _dx(standing_max_total()):
                reasons.append(f"total_cap_usd {caps['total_cap_usd']} passes the ${standing_max_total():.2f} limit")
        except Exception:
            reasons.append("standing caps are not numbers"); caps = {}
        if not isinstance(rec.get("models"), list) or "*" in rec.get("models", []): reasons.append("standing models must be a named list")
    if reasons: return {"state": "HELD", "reasons": reasons, "record": rec}
    eff = {"max_cost_usd": caps["max_cost_usd"], "total_cap_usd": _lifted(caps["total_cap_usd"]),   # B1: env lifetime cap
           "daily_global_usd": _effective_daily(caps["daily_global_usd"], "OPERATOR_AI_DAILY_CAP_USD", "daily"),
           "daily_tenant_usd": _effective_daily(caps["daily_tenant_usd"], "OPERATOR_AI_TENANT_DAILY_CAP_USD", "tenant")}
    return {"state": "ACTIVE", "reasons": [], "record": rec, "caps": eff}


def config_default(which):
    return str(getattr(config, "AI_DAILY_CAP_USD" if which == "daily" else "AI_TENANT_DAILY_CAP_USD",
                       "1.00" if which == "daily" else "0.25"))


def _effective_daily(v, env_key, which):
    """The standing record's daily cap, adjusted by Junior's env (OPERATOR_AI_DAILY_CAP_USD / OPERATOR_AI_TENANT_DAILY_CAP_USD).
    A positive env value typo-guarded at $2,000 is the effective cap (lifts a lower standing record, lowers a higher one).
    0 or an invalid value does not mean the cap is off: it is ignored and the old rule applies (lower of the record and config).
    When the env var is unset, the effective cap is still the lower of the record and the config default."""
    rec = _dx(v)
    raw = os.environ.get(env_key, "").strip()
    if raw:
        try:
            x = float(raw)
            if 0 < x <= 2000:
                return _dx(x)
        except (TypeError, ValueError):
            _sw.note("ai_ledger.daily_cap_env")
        # 0 or invalid is not "off": ignore the env var. Do not call _cfg_usd, which would still read the 0.
        return min(rec, _dx(config_default(which)))
    return min(rec, _cfg_usd(env_key, config_default(which)))


def _today(): return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%d")


def _standing_problem(st, est, purpose, provider, model, tenant, res, hold=None):
    """None when the standing approval covers this call; else (code, reason). est is the Decimal per-call estimate (compared with the
    per-call max); hold is the Decimal worst case that is held against the totals (defaults to est)."""
    hold = est if hold is None else hold
    rec, caps = st["record"], st["caps"]
    if str(purpose) not in STANDING_PURPOSES: return ("no_approval", f"the standing approval covers member {', '.join(STANDING_PURPOSES)} calls only, not {purpose}")
    if provider != PROVIDER or str(model) not in [str(m) for m in rec["models"]]:
        return ("no_approval", f"the standing approval does not name {provider}/{model}")
    if est > caps["max_cost_usd"]: return ("over_call_max", f"estimate ${est:.4f} exceeds the standing per-call max ${caps['max_cost_usd']:.4f}")
    sid, day = standing_approval_id(rec), _today()
    mine = [r for r in res.values() if r.get("approval_id") == sid]
    if _dsum(_counted_d(r) for r in mine) + hold > caps["total_cap_usd"]:
        return ("over_cap", f"the standing approval's ${caps['total_cap_usd']:.2f} total is used up")
    if _dsum(_counted_d(r) for r in res.values() if str(r.get("ts") or "")[:10] == day) + hold > caps["daily_global_usd"]:
        return ("over_daily_cap", f"today's ${caps['daily_global_usd']:.2f} AI budget is used up (resets 00:00 UTC)")
    if _dsum(_counted_d(r) for r in mine if str(r.get("ts") or "")[:10] == day and str(r.get("tenant")) == str(tenant)) + hold > caps["daily_tenant_usd"]:
        return ("over_tenant_daily_cap", f"this workspace's ${caps['daily_tenant_usd']:.2f} AI budget for today is used up (resets 00:00 UTC)")
    return None


def standing_approval_id(rec): return f"standing-{rec.get('id')}"


# ---------------------------------------------------------------- state derived from the chain
def _state():
    """Replay the chain into reservations. Nothing is ever recomputed from anywhere else."""
    res = {}
    for e in _read_entries():
        op = e.get("op"); rid = e.get("rid")
        if op == "reserve":
            b = e.get("binding") or {}
            res[rid] = {"rid": rid, "purpose": e.get("purpose", ""), "est_usd": float(e.get("est_usd", 0)), "state": "open",
                        "actual_usd": None, "meta": e.get("meta") or {}, "owner": e.get("owner"), "approval_id": b.get("approval_id"),
                        "tenant": b.get("tenant"), "member": b.get("member"), "provider": b.get("provider"), "model": b.get("model"),
                        "unit": b.get("unit"), "run": b.get("run"), "ad": b.get("ad"), "segment": b.get("segment"), "ts": e.get("ts")}
        elif op == "commit" and rid in res:
            res[rid].update(state="committed", actual_usd=float(e.get("actual_usd", 0)))
        elif op == "release" and rid in res:
            res[rid].update(state="released", actual_usd=0.0)
        elif op == "unknown" and rid in res:
            res[rid].update(state="unknown", why=e.get("why"))
        elif op == "reconcile" and rid in res:
            res[rid].update(state="reconciled", actual_usd=float(e.get("actual_usd", 0)))
    return res


def _counted_d(r) -> Decimal:
    """What a reservation costs against the caps right now, exactly."""
    if r["state"] in ("open", "unknown"): return _dx(r["est_usd"])   # unknown stays counted until a human reconciles with evidence
    if r["state"] in ("committed", "reconciled"): return _dx(r["actual_usd"] or 0)
    return Decimal(0)


def _counted(r):
    """Float view of _counted_d for existing callers (presentation only; ledger sums use _counted_d)."""
    return float(_counted_d(r))


def _dsum(xs) -> Decimal:
    t = Decimal(0)
    for x in xs: t += x
    return t


def _is_smoke(purpose): return str(purpose or "").lower().startswith(SMOKE_PURPOSE_PREFIX)


def summary() -> dict:
    with _locked():
        h = health()
        res = _state() if h["ok"] else {}
        act = activation()
    reserved = _dsum(_dx(r["est_usd"]) for r in res.values() if r["state"] == "open")
    committed = _dsum(_dx(r["actual_usd"] or 0) for r in res.values() if r["state"] in ("committed", "reconciled"))
    unknown_ = _dsum(_dx(r["est_usd"]) for r in res.values() if r["state"] == "unknown")
    smoke_used = _dsum(_counted_d(r) for r in res.values() if _is_smoke(r["purpose"]))
    cap = _dx(act["cap_usd"] if act["state"] == "ACTIVE" else TOTAL_CAP_USD)
    used = reserved + committed + unknown_
    by_ap = {}
    for r in res.values():
        if r.get("approval_id"): by_ap[r["approval_id"]] = by_ap.get(r["approval_id"], Decimal(0)) + _counted_d(r)
    ident = None
    if h["ok"]:
        try: ident = identity()
        except LedgerError as ex: ident = {"error": str(ex)}
    return {"identity": ident, "health": h["code"], "health_reason": h["reason"], "activation": act["state"],
            "activation_reasons": act["reasons"], "cap_usd": _usd(cap), "total_cap_usd": TOTAL_CAP_USD, "smoke_cap_usd": SMOKE_CAP_USD,
            "smoke_included_in_total": True, "reserved_usd": _usd(reserved), "committed_usd": _usd(committed), "unknown_usd": _usd(unknown_),
            "smoke_used_usd": _usd(smoke_used), "remaining_usd": _usd(max(Decimal(0), cap - used)),
            "exact": {"used_usd": str(_qd(used)), "remaining_usd": str(_qd(max(Decimal(0), cap - used))), "rounding": "ROUND_HALF_EVEN to 0.000001 USD"},
            "by_approval_usd": {k: _usd(v) for k, v in by_ap.items()},
            "open": [r["rid"] for r in res.values() if r["state"] == "open"],
            "unknown": [r["rid"] for r in res.values() if r["state"] == "unknown"], "chain": verify()}


# ---------------------------------------------------------------- binding (tenant, member, purpose)
@contextlib.contextmanager
def binding(**kw):
    """Bind the chargeable calls made inside this block: tenant=, member=, purpose= (the eval runner uses purpose 'smoke-...' /
    'eval-...'). Values not given here come from the request context (tenancy.current / usage.user)."""
    cur = dict(_BIND.get() or {})
    cur.update({k: v for k, v in kw.items() if v is not None})
    tok = _BIND.set(cur)
    try:
        yield cur
    finally:
        _BIND.reset(tok)


def current_binding(purpose_default="chat", tenant=None, member=None, purpose=None) -> dict:
    b = _BIND.get() or {}
    t = tenant or b.get("tenant")
    if not t:
        try:
            from . import tenancy
            cur = tenancy.current() or {}
            t = cur.get("id") or "owner"
        except Exception:
            t = "owner"
    m = member or b.get("member")
    if not m:
        try:
            from . import usage as _um
            m = _um.user()
        except Exception:
            m = "system"
    p = purpose or (purpose_default if purpose_default == PROBE_PURPOSE else (b.get("purpose") or purpose_default))
    out = {"tenant": str(t), "member": str(m), "purpose": str(p)}
    if b.get("run"): out["run"] = str(b["run"])   # run id for single-use approvals (eval runners set it)
    if b.get("ad"): out["ad"] = str(b["ad"])[:80]   # 26 Nov: the creative job a media render belongs to (member caps count ads, not attempts)
    if b.get("segment") is not None: out["segment"] = str(b["segment"])[:12]
    return out


def _match(pat, val) -> bool:
    pat, val = str(pat), str(val)
    if pat == "*": return True
    if pat.endswith("*"): return val.startswith(pat[:-1])
    return pat == val


def _find_approval(approvals, tenant, member, purpose, provider, model):
    for a in approvals:
        if (_match(a["tenant"], tenant) and _match(a["member"], member) and _match(a["purpose"], purpose)
                and str(a["provider"]) == str(provider) and str(a["model"]) == str(model)):
            return a
    return None


# Owner-workspace Higgsfield renders. Member workspaces stay on media_approval (it returns before this). This allowance
# does NOT mark a price verified. It uses each row's per_unit figure as a hard ceiling, and only when the API key is configured.
# Caps: HIGGSFIELD_DAILY_MAX jobs/UTC day (default 12) and OPERATOR_HIGGSFIELD_PLATFORM_CAP_USD (default $40). Quality
# retries of the same ad id share one slot. A missing key, a member tenant, or an unpriced model falls through to the
# normal gate (which still denies unverified pricing).
OWNER_HF_APPROVAL = "hf-owner-configured"
OWNER_HF_ATTEMPTS = 4   # the image ladder is 1 + max_retries (2) = 3 submits; one spare


def _owner_hf_daily_jobs():
    try: n = int(os.environ.get("HIGGSFIELD_DAILY_MAX", "12") or 12)
    except (TypeError, ValueError): n = 12
    return n if n > 0 else 12


def _owner_hf_daily_usd():
    try: n = float(os.environ.get("OPERATOR_HIGGSFIELD_PLATFORM_CAP_USD", "") or 40)
    except (TypeError, ValueError): n = 40.0
    return n if n > 0 else 40.0


def _owner_higgsfield(est_usd, purpose, model, tenant, member, ad, res):
    """An approval dict for an owner-workspace Higgsfield job, None when this allowance doesn't cover the call, or a raise
    when it does and the call is over a cap. Caller holds the ledger lock."""
    from . import media_approval as _ma
    from . import media_providers as _mp
    if _ma.is_member_tenant(tenant) or not _mp.configured(): return None
    if str(purpose or "") not in ("image", "video", "ugc"): return None
    path = str(model or "")
    if not path.startswith("higgsfield:/"): return None
    video_ep = path.endswith(("/text-to-video", "/image-to-video", "/image-to-video#presenter", "/text-to-video#presenter"))
    quoted = (_BIND.get() or {}).get("quoted_model") == model
    if quoted:
        if not _ma.model_row(model,purpose):
            return None
    elif purpose == "ugc":
        if not path.endswith("#presenter") or not video_ep: return None
    elif "#" in path: return None
    if not quoted and purpose == "image" and "/image/" not in path: return None
    if not quoted and purpose == "video" and not video_ep: return None
    row = _row(path)
    if not row:
        shipped = _shipped_models().get(path)
        row = shipped if _verified_row(shipped) else None
    if not row or row.get("provider") != "higgsfield" or row.get("unit") != "job": return None
    if not isinstance(row.get("per_unit"), (int, float)) or row["per_unit"] <= 0: return None
    if est_usd is None: raise LedgerHeld(f"cannot estimate the cost of this {path!r} job", "no_estimate")
    try: est = _dx(est_usd)
    except Exception: raise LedgerHeld(f"estimate {est_usd!r} is not an amount", "no_estimate") from None
    if not est.is_finite() or est <= 0: raise LedgerHeld("negative, zero or non-finite estimate", "no_estimate")
    ceiling = _dx(row["per_unit"])
    if est > ceiling: raise LedgerOverCap(f"estimate ${est:.4f} exceeds the listed per-job ceiling ${ceiling:.4f} for {path}", "over_call_max")
    day = _today()
    mine = [r for r in res.values() if r.get("approval_id") == OWNER_HF_APPROVAL and str(r.get("ts") or "")[:10] == day and r.get("state") != "released"]
    ads, attempts, usd = set(), {}, Decimal(0)
    for r in mine:
        key = str(r.get("ad") or r.get("rid"))
        ads.add(key)
        segment_key = (key, str(r.get("segment")))
        attempts[segment_key] = attempts.get(segment_key, 0) + 1
        usd += _counted_d(r)
    ad = str(ad or "")
    segment = (_BIND.get() or {}).get("segment")
    if segment is not None and (not str(segment).isdigit() or int(segment) > 64):
        raise LedgerOverCap("Invalid video segment", "over_attempts")
    if ad and attempts.get((ad, str(segment)), 0) >= OWNER_HF_ATTEMPTS:
        raise LedgerOverCap(f"this ad already used its {OWNER_HF_ATTEMPTS} render attempts", "over_attempts")
    if (not ad or ad not in ads) and len(ads) >= _owner_hf_daily_jobs():
        raise LedgerOverCap(f"today's {_owner_hf_daily_jobs()} owner renders are used (resets 00:00 UTC)", "over_global_daily")
    cap = _dx(_owner_hf_daily_usd())
    if usd + est > cap:
        raise LedgerOverCap(f"today's ${float(cap):.2f} owner render budget is used (resets 00:00 UTC)", "over_daily_usd")
    return {"id": OWNER_HF_APPROVAL, "tenant": str(tenant or "owner"), "member": str(member or "owner"), "purpose": str(purpose),
            "provider": "higgsfield", "model": path, "max_cost_usd": float(ceiling), "max_total_usd": float(cap), "standing": True, "owner_hf": True}


# ---------------------------------------------------------------- the gate
def check(est_usd, purpose, provider=PROVIDER, model=None, unit="tokens", tenant=None, member=None, parts=None, run=None, ad=None, hold_usd=None) -> dict:
    """Raise LedgerHeld (with .code / .reason) unless every condition in the module docstring holds for this call. Returns
    the matching approval. parts: extra (model, unit) pairs priced into the same call (e.g. an image-edit input).
    hold_usd (audit 596 item 23): the WORST-CASE cost that will be held against every total (approval, record, cap, smoke, daily);
    never less than est_usd, which stays the figure compared with the per-call max."""
    model = model or config.LLM_MODEL
    with _locked():
        h = health()
        if not h["ok"]: raise LedgerHeld(h["reason"], h["code"])
        hs = hold_state()
        if hs["active"]: raise LedgerHeld(f"spend ledger on hold: {hs['reason']}", "on_hold")
        act = activation()
        if provider == "higgsfield":   # 26 Nov: Junior's member media approval (operator_ai/media_approval.json); None = not covered
            from . import media_approval as _ma
            from . import higgsfield_registry as registry
            spec = registry.ENTRIES.get(str(model).removeprefix("higgsfield:").removesuffix("#presenter"))
            if str(model).startswith("higgsfield:/") and (not spec or (spec["quote_required"]
                    and not spec.get("mode") and (_BIND.get() or {}).get("quoted_model") != model)):
                raise LedgerHeld("The selected workflow lacks approval.", "no_approval")
            res = _state()
            mp = _ma.check(est_usd, purpose, provider, model, tenant, member, ad, res)
            if mp: return mp
            # Owner ceiling: while the ledger is not activated a listed placeholder ceiling is enough. An ACTIVE ledger
            # still requires a verified price row (active file, or the shipped table when the disk copy is stale).
            if act["state"] == "ACTIVE":
                pp = price_problem(model, unit)
                if pp: raise LedgerHeld(pp[1], pp[0])
            op = _owner_higgsfield(est_usd, purpose, model, tenant, member, ad, res)   # owner workspace, key configured; None = not covered
            if op: return op
        st = standing() if str(purpose) in STANDING_PURPOSES else {"state": "OFF", "reasons": []}
        if act["state"] != "ACTIVE" and st["state"] != "ACTIVE":
            raise LedgerHeld("spend ledger HELD (not activated): " + "; ".join(act["reasons"] + st["reasons"]), "not_activated")
        for m_, u_ in [(model, unit)] + list(parts or []):
            pp = price_problem(m_, u_)
            if pp: raise LedgerHeld(pp[1], pp[0])
        if est_usd is None: raise LedgerHeld(f"cannot estimate the cost of this {model!r} call", "no_estimate")
        try: est = _dx(est_usd)
        except Exception: raise LedgerHeld(f"estimate {est_usd!r} is not an amount", "no_estimate") from None
        if not est.is_finite() or est < 0: raise LedgerHeld("negative or non-finite estimate", "no_estimate")
        hold = est
        if hold_usd is not None:
            try: hold = max(est, _dx(hold_usd))
            except Exception: raise LedgerHeld(f"worst-case estimate {hold_usd!r} is not an amount", "no_estimate") from None
            if not hold.is_finite(): raise LedgerHeld("non-finite worst-case estimate", "no_estimate")
        ap = _find_approval(act["approvals"], tenant, member, purpose, provider, model) if act["state"] == "ACTIVE" else None
        if not ap and st["state"] == "ACTIVE":
            sp = _standing_problem(st, est, purpose, provider, model, tenant, _state(), hold)
            if sp: raise (LedgerOverCap if sp[0].startswith("over") else LedgerHeld)(sp[1], sp[0])
            _supplier_gate(provider, purpose)
            c = st["caps"]
            return {"id": standing_approval_id(st["record"]), "tenant": "*", "member": "*", "purpose": purpose, "provider": provider,
                    "model": model, "max_cost_usd": float(c["max_cost_usd"]), "max_total_usd": float(c["total_cap_usd"]), "standing": True}
        if not ap:
            raise LedgerHeld(f"no approval binds this call (tenant={tenant}, member={member}, purpose={purpose}, provider={provider}, model={model})",
                             "no_approval")
        if est > _dx(ap["max_cost_usd"]):
            raise LedgerOverCap(f"estimate ${est:.4f} exceeds approval {ap['id']}'s per-call max ${_dx(ap['max_cost_usd']):.4f}", "over_call_max")
        res = _state()
        used = _dsum(_counted_d(r) for r in res.values())
        ap_used = _dsum(_counted_d(r) for r in res.values() if r.get("approval_id") == ap["id"])
        _single = bool((act.get("limits") or {}).get("single_use_run"))
        ap_mt = _dx(ap["max_total_usd"]) if ap.get("standing") or _single else _activation_approval_total(ap["max_total_usd"])
        if ap_used + hold > ap_mt:
            raise LedgerOverCap(f"over approval {ap['id']} budget: {ap_used:.4f}+{hold:.4f} > {ap_mt:.2f}", "over_approval")
        lp = _record_limit_check(act, res, run, hold)
        if lp: raise (LedgerOverCap if lp[0] == "over_record_total" else LedgerHeld)(lp[1], lp[0])
        cap = _dx(act["cap_usd"])
        if used + hold > cap:
            raise LedgerOverCap(f"over cap: estimate {hold:.4f} > remaining {max(Decimal(0), cap - used):.4f} of {cap:.2f} (reserved+committed+unknown count)", "over_cap")
        if _is_smoke(purpose):
            smoke = _dsum(_counted_d(r) for r in res.values() if _is_smoke(r["purpose"]))
            if smoke + hold > _dx(SMOKE_CAP_USD):
                raise LedgerOverCap(f"over smoke cap: {smoke:.4f}+{hold:.4f} > {SMOKE_CAP_USD:.2f} (smoke is included in the {TOTAL_CAP_USD:.2f} total)", "over_smoke_cap")
        _supplier_gate(provider, purpose)
        return ap


def _supplier_gate(provider, purpose):
    if provider == PROVIDER:
        sup = supplier()
        if sup["source"] == "none": raise LedgerHeld("no xAI key source (supplier missing)", "no_supplier")
        if not sup["verified"] and str(purpose) != PROBE_PURPOSE:
            raise LedgerHeld(f"supplier unverified (source={sup['source']}): no real call has succeeded since the last failure", "supplier_unverified")


def allowed(cost_estimate, purpose="eval", **kw) -> bool:
    b = current_binding(purpose, kw.pop("tenant", None), kw.pop("member", None))
    try:
        kw.setdefault("run", b.get("run"))
        check(cost_estimate, b["purpose"], tenant=b["tenant"], member=b["member"], **kw)
        return True
    except LedgerError:
        _sw.note("ai_ledger.allowed")
        return False


def block_reason(provider=PROVIDER, model=None, unit="tokens", purpose="chat", tenant=None, member=None, run=None):
    """None when a call like this could be reserved right now (ignoring the per-call amount and the xAI supplier probe);
    otherwise the plain reason it is blocked. Read-only: never writes to the ledger."""
    b = current_binding(purpose, tenant, member)
    run = run or b.get("run")
    model = model or config.LLM_MODEL
    try:
        with _locked():
            h = health()
            if not h["ok"]: return h["reason"]
            hs = hold_state()
            if hs["active"]: return f"spend ledger on hold: {hs['reason']}"
            act = activation()
            st = standing() if str(b["purpose"]) in STANDING_PURPOSES else {"state": "OFF", "reasons": []}
            if act["state"] != "ACTIVE" and st["state"] != "ACTIVE":
                return "spend ledger HELD (not activated): " + "; ".join(act["reasons"] + st["reasons"])
            pp = price_problem(model, unit)
            if pp: return pp[1]
            ap = _find_approval(act["approvals"], b["tenant"], b["member"], b["purpose"], provider, model) if act["state"] == "ACTIVE" else None
            if not ap and st["state"] == "ACTIVE":
                # A zero-sized probe fits an exhausted budget. Require room for the smallest ledger unit.
                sp = _standing_problem(st, Decimal(0), b["purpose"], provider, model, b["tenant"], _state(), hold=USD_QUANTUM)
                if sp: return sp[1]
                if provider == PROVIDER and supplier()["source"] == "none": return "no xAI key source (supplier missing)"
                return None
            if not ap: return f"no approval binds {b['purpose']} calls for tenant={b['tenant']}, member={b['member']}, model={model}"
            s = summary()
            if s["remaining_usd"] <= 0: return f"the ${s['cap_usd']:.2f} cap is used up (reserved+committed+unknown)"
            _single = bool((act.get("limits") or {}).get("single_use_run"))
            _ap_cap = _dx(ap["max_total_usd"]) if _single else _activation_approval_total(ap["max_total_usd"])
            if _dx(s["by_approval_usd"].get(ap["id"], 0.0)) >= _ap_cap: return f"approval {ap['id']} budget is used up"
            lp = _record_limit_check(act, _state(), run, Decimal(0))
            if lp: return lp[1]
            if provider == PROVIDER and supplier()["source"] == "none": return "no xAI key source (supplier missing)"
        return None
    except LedgerError as e:
        return getattr(e, "reason", str(e))


def chat_real_ok():
    """(ok, reason) for the readiness scorecard: the live chat path is REAL only when spend could be reserved now AND the supplier
    has been verified by a real (not stubbed, not cached) call. Model availability, mocks or placeholder pricing never count."""
    if os.environ.get("OPERATOR_LLM_STUB") == "1": return False, "load-test stub is on (no real model)"
    if os.environ.get("OPERATOR_LLM_CACHE_ONLY") == "1": return False, "cache-only replay mode (no real model)"
    if os.environ.get("OPERATOR_LLM_CACHE", "").strip(): return False, "reply replay cache configured"
    why = block_reason(purpose="chat", tenant="owner", member="owner")
    if why: return False, why
    if not supplier()["verified"]: return False, "supplier unverified: no real xAI call has succeeded since the last failure"
    return True, None


# ---------------------------------------------------------------- recovery
def recover() -> list:
    """Restart recovery: every OPEN reservation whose owning process is gone becomes UNKNOWN (held against the caps until a
    human reconciles it with evidence). Never frees anything. Returns the rids it moved."""
    moved = []
    with _locked():
        if not health()["ok"]: return moved
        for r in _state().values():
            if r["state"] == "open" and not _owner_alive(r.get("owner")):
                _append({"op": "unknown", "rid": r["rid"], "why": "process ended with this reservation open (restart/crash): outcome unknown, held until reconciled"})
                moved.append(r["rid"])
    return moved


# ---------------------------------------------------------------- entries (the only ways to write)
def reserve(purpose, est_usd, meta=None, *, provider=PROVIDER, model=None, unit="tokens", tenant=None, member=None, parts=None, hold_usd=None) -> str:
    """Hold est_usd against the caps before a chargeable call. Fails closed (LedgerHeld/LedgerOverCap, with .code and .reason)
    unless the full gate passes. Binding (tenant, member, purpose) defaults to the request context.
    hold_usd (audit 596 item 23): the worst-case cost of the call. When given (and larger) THAT is what the reservation holds, so
    reserved + committed + unknown cannot pass a cap however the call settles; est_usd is kept on the entry as expected_usd."""
    model = model or config.LLM_MODEL
    b = current_binding(purpose, tenant, member)
    with _locked():
        h = health()
        if not h["ok"]: raise LedgerHeld(h["reason"], h["code"])
        recover()
        ap = check(est_usd, b["purpose"], provider=provider, model=model, unit=unit, tenant=b["tenant"], member=b["member"], parts=parts,
                   run=b.get("run"), ad=b.get("ad"), hold_usd=hold_usd)
        held = _dx(est_usd) if hold_usd is None else max(_dx(est_usd), _dx(hold_usd))
        film_limit = (_BIND.get() or {}).get("film_limit")
        if film_limit and b.get("ad"):
            used = sum(_counted_d(r) for r in _state().values() if r.get("ad") == b["ad"]
                       and r.get("tenant") == b["tenant"] and r.get("state") != "released")
            if used + held > _dx(film_limit):
                raise LedgerOverCap("The film reached its total cost limit.", "over_film")
        owner = _ensure_owner()
        rid = "r-" + uuid.uuid4().hex[:16]
        act = activation()
        _append({"op": "reserve", "rid": rid, "purpose": b["purpose"], "est_usd": _usd(held), "meta": _public_meta(meta), "owner": owner,
                 **({"expected_usd": _usd(est_usd)} if _qd(held) != _qd(est_usd) else {}),
                 "binding": {"approval_id": ap["id"], "tenant": b["tenant"], "member": b["member"], "provider": provider, "model": model,
                             "unit": unit, "max_cost_usd": float(ap["max_cost_usd"]), "activation": act["record"],
                             **({"run": b["run"]} if b.get("run") else {}), **({"ad": b["ad"]} if b.get("ad") else {}),
                             **({"segment": b["segment"]} if b.get("segment") is not None else {})}})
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
    with _locked():
        _open_or_unknown(rid)
        return _append({"op": "commit", "rid": rid, "actual_usd": _usd(actual_usd), "usage": _public_meta(usage)})


def release(rid, why) -> dict:
    """Only for a reservation whose request was NEVER sent or was rejected unbilled. Never for an unknown outcome."""
    with _locked():
        _open_or_unknown(rid)
        return _append({"op": "release", "rid": rid, "why": str(why)[:300]})


def unknown(rid, why) -> dict:
    """Request sent, outcome unclear: the reservation keeps counting against the caps until reconcile(). No blind retry."""
    with _locked():
        _open_or_unknown(rid)
        return _append({"op": "unknown", "rid": rid, "why": str(why)[:300]})


def reconcile(rid, actual_usd, evidence) -> dict:
    """A human closes an UNKNOWN outcome with evidence (invoice line, provider usage export id). The reconciled amount replaces
    the held estimate. This is the reconciliation API (CLI: python -m operator_ai.ai_ledger reconcile RID USD EVIDENCE)."""
    if not str(evidence or "").strip() or len(str(evidence).strip()) < 8: raise LedgerError("reconcile needs evidence (>= 8 chars describing the source)")
    if _dx(actual_usd) < 0: raise LedgerError("reconcile amount cannot be negative")
    with _locked():
        _open_or_unknown(rid, allow=("unknown",))
        return _append({"op": "reconcile", "rid": rid, "actual_usd": _usd(actual_usd), "evidence": str(evidence)[:600]})


def pending_reconciliation() -> list:
    """UNKNOWN charges waiting for a human, with what is held for each."""
    with _locked():
        if not health()["ok"]: return []
        return [{k: r.get(k) for k in ("rid", "purpose", "est_usd", "provider", "model", "tenant", "member", "approval_id", "why", "ts")}
                for r in _state().values() if r["state"] == "unknown"]


def hold(reason) -> dict:
    """Place a hold: every new chargeable reservation is denied (code 'on_hold') until a named human releases it. Calls already in flight
    still settle, so the history stays true. Appends to the chain; caps, reservations and earlier entries are untouched."""
    with _locked(): identity(); return _append({"op": "hold", "reason": str(reason)[:300]})


def release_hold(reason, by) -> dict:
    """End the current hold. Needs a named person and a reason; recorded in the chain beside the hold. Raises if no hold is active."""
    by = str(by or "").strip(); reason = str(reason or "").strip()
    if not by or not reason: raise LedgerError("releasing a hold needs a named person and a reason")
    with _locked():
        identity()
        if not hold_state()["active"]: raise LedgerError("no hold is active")
        return _append({"op": "hold", "released": True, "by": by[:80], "reason": reason[:300]})


def hold_state() -> dict:
    """The latest hold entry in the chain decides: {'active': bool, 'reason', 'at'}. Replayed from the ledger; nothing else can clear it."""
    last = None
    for e in _read_entries():
        if e.get("op") == "hold": last = e
    if not last or last.get("released"): return {"active": False, "reason": None, "at": None}
    return {"active": True, "reason": last.get("reason"), "at": last.get("at") or last.get("ts")}


def note(text) -> dict:
    with _locked(): identity(); return _append({"op": "note", "text": str(text)[:600]})


# ---------------------------------------------------------------- generic charge (media / voice / eval adapters)
class Charge:
    """One reserved chargeable call. Call .sent() immediately before the request leaves the box; then exactly one of
    .settle(usd, usage) (provider answered and billed), .not_billed(why) (provider refused unbilled, e.g. 4xx) or
    .outcome_unknown(why) (sent, outcome unknown). Leaving the block without settling: exception or not, a sent call is UNKNOWN
    and an unsent one is released."""

    def __init__(self, rid, est_usd, provider, model, unit):
        self.rid, self.est_usd, self.provider, self.model, self.unit = rid, est_usd, provider, model, unit
        self.was_sent, self.state = False, "open"

    def sent(self): self.was_sent = True

    def settle(self, usd=None, usage=None):
        commit(self.rid, self.est_usd if usd is None else usd, usage); self.state = "committed"

    def not_billed(self, why):
        release(self.rid, why); self.state = "released"

    def outcome_unknown(self, why):
        unknown(self.rid, why); self.state = "unknown"


@contextlib.contextmanager
def charge(provider, model, unit, units=1, purpose="media", tenant=None, member=None, parts=None, meta=None):
    """Reserve, run the block, settle. parts: extra (model, unit, units) priced into the same call, all must be verified.
    Raises LedgerHeld BEFORE the block runs when the gate denies."""
    est = estimate_units(model, units)
    if provider == "higgsfield":   # 26 Nov: the member media approval's own worst-case price per job, when it names this model
        from . import media_approval as _ma
        e_ma = _ma.estimate(model, units, seconds=(meta or {}).get("seconds"))
        if e_ma is not None: est = e_ma
        # A standard owner clip can use native sound, unlike the standing silent member preset.
        if (meta or {}).get("sound") == "on" and purpose == "video":
            from . import higgsfield_registry
            contract = higgsfield_registry.ENTRIES.get(str(model).removeprefix("higgsfield:"))
            if contract and contract.get("mode") in ("std", "std_i2v"):
                est = round(contract["rate_usd"] * meta["seconds"] * units, 6)
    extra = []
    for pm, pu, pn in (parts or []):
        e2 = estimate_units(pm, pn)
        extra.append((pm, pu))
        est = None if (est is None or e2 is None) else _usd(_dx(est) + _dx(e2))
    rid = reserve(purpose, est, dict(meta or {}, units=units), provider=provider, model=model, unit=unit, tenant=tenant, member=member, parts=extra)
    ch = Charge(rid, est, provider, model, unit)
    tok = _CHARGE.set(ch)
    try:
        yield ch
    except BaseException as e:
        if ch.state == "open":
            if ch.was_sent: ch.outcome_unknown(f"{type(e).__name__} after the request was sent")
            else: ch.not_billed(f"{type(e).__name__} before the request was sent")
        raise
    else:
        if ch.state == "open":
            if ch.was_sent: ch.outcome_unknown("block ended without a recorded settlement")
            else: ch.not_billed("request never sent")
    finally:
        _CHARGE.reset(tok)


def in_charge(provider, unit=None) -> bool:
    """True inside an open charge() block for this provider (and unit): media_providers.guard_url requires it for paid starts."""
    ch = _CHARGE.get()
    return bool(ch) and ch.state == "open" and ch.provider == provider and (unit is None or ch.unit == unit)


# ---------------------------------------------------------------- llm.py hooks (always on)
def begin(body, purpose="chat", images=0) -> str:
    """Pre-call gate for llm.chat/stream/vision: estimate, full gate, reserve. Raises LedgerHeld before any network I/O."""
    model = body.get("model")
    est = estimate_request(model, body.get("messages"), body.get("max_tokens"), images=images)
    worst = worst_case_request(model, body.get("messages"), body.get("max_tokens"), images=images)   # item 23: hold the worst case, not the guess
    if purpose == PROBE_PURPOSE:
        # bot fix on 0811935b, N-4: the 1-token key check always settled above its byte-bound hold (real xAI: held $0.000075, cost
        # $0.000242, x3.23 in 3/3 runs) because the provider adds its own prompt framing and reasoning tokens that max_tokens=1 does
        # not bound. The probe now holds a realistic floor, and it is never tightened by (nor feeds) the overrun ratio.
        floor = estimate(model, PROBE_FLOOR_PROMPT_TOKENS, PROBE_FLOOR_COMPLETION_TOKENS)
        if worst is not None and floor is not None and _dx(floor) > _dx(worst): worst = floor
    else:
        worst = tightened_hold(worst)   # round on 53d72055, C-9: after an OVERRUN the hold is the worst case times the worst overrun seen
    return reserve(purpose, est, {"model": model, "max_tokens": body.get("max_tokens")}, provider=PROVIDER, model=model, unit="tokens", hold_usd=worst)


def finish(rid, body, usage) -> dict:
    """Post-call: commit with the actual usage; if the usage cannot be priced the request stays UNKNOWN (never released)."""
    cost = cost_from_usage(body.get("model"), usage)
    if cost is None: return unknown(rid, "response usage could not be priced")
    try:   # item 23: a call that settles above its worst-case hold means the bound or the price table is wrong: say so, never hide it
        _r = _state().get(rid) or {}
        held = _r.get("est_usd")
        if held is not None and _dx(cost) > _dx(held) and _r.get("purpose") == PROBE_PURPOSE:
            # N-4: a key check is not a real workload; its overrun is logged but never tightens later holds or alerts the owner
            print(f"[ai_ledger] key check {rid} settled above its hold (held ${_dx(held):.6f}, cost ${_dx(cost):.6f}); not counted as an overrun", flush=True)
        elif held is not None and _dx(cost) > _dx(held):
            print(f"[ai_ledger] OVERRUN: reservation {rid} held ${_dx(held):.6f} but the call cost ${_dx(cost):.6f} (model {body.get('model')}); "
                  "the true cost is committed. Check the pricing table and the worst-case bound.", flush=True)
            note_overrun(rid, held, cost, body.get("model"), _r.get("purpose"))   # C-9: later holds are tightened and the owner is told; a log line alone hid it
    except Exception: _sw.note("ai_ledger.finish")
    return commit(rid, cost, usage)


# ---- round on 53d72055, C-9: a provider that reports more usage than the reservation held ------------------------------------
# The true cost was committed with only a log line, and the next calls were held at the same (too small) bound, so the total could
# pass the cap ($0.3318 used on a $0.30 cap against a fake provider). Now the worst overrun ratio seen is kept beside the ledger and
# every later hold is the worst case times that ratio (never below the worst case), and the owner sees an alert until it is cleared.
OVERRUN_RATIO_MAX = Decimal("20")
# N-4: the key check's hold floor (the provider's own framing plus reasoning tokens a max_tokens=1 call can still bill).
PROBE_FLOOR_PROMPT_TOKENS = 1024
PROBE_FLOOR_COMPLETION_TOKENS = 512
# N-4: overrun.json files written by the old key check (no "purpose", a hold below this) are ignored, so the x3.2 ratio they carry
# stops inflating every hold and the ai_overrun alert stops firing after this fix is deployed.
LEGACY_PROBE_HOLD_USD = 0.0002
def _overrun_path() -> Path: return _dir() / "overrun.json"


def overrun_state() -> dict:
    """{"ratio": float >= 1, "count": int, "last": {...}} from the file beside the ledger; ratio 1.0 when no overrun was ever seen."""
    try:
        d = json.loads(_overrun_path().read_text(encoding="utf-8"))
        _l = d.get("last") or {}
        if "purpose" not in _l and float(_l.get("held_usd") or 1) < LEGACY_PROBE_HOLD_USD and int(d.get("count") or 0) <= 1:
            return {"ratio": 1.0, "count": 0, "last": None}   # N-4: a legacy record from the old key check, not a real overrun
        r = float(d.get("ratio") or 1.0)
        return {"ratio": r if r > 1.0 else 1.0, "count": int(d.get("count") or 0), "last": d.get("last") or None}
    except Exception:
        return {"ratio": 1.0, "count": 0, "last": None}


def note_overrun(rid, held, cost, model=None, purpose=None) -> dict:
    """Records one overrun (cost > hold): keeps the largest ratio seen, counts it, audits it for the owner. Never raises."""
    try:
        h, c = _dx(held), _dx(cost)
        ratio = min(OVERRUN_RATIO_MAX, (c / h) if h > 0 else OVERRUN_RATIO_MAX)
        st = overrun_state()
        new = {"ratio": float(max(Decimal(str(st["ratio"])), ratio)), "count": st["count"] + 1,
               "last": {"rid": rid, "held_usd": float(h), "cost_usd": float(c), "model": model, "at": _now(), "purpose": purpose}}
        p = _overrun_path(); p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(new), encoding="utf-8"); os.replace(tmp, p)
        try:
            from . import db as _db
            _db.audit("system", "ai_overrun", f"reservation:{rid}", f"held ${float(h):.6f}, cost ${float(c):.6f} (x{float(ratio):.2f}); later holds are tightened")
        except Exception: _sw.note("ai_ledger.note_overrun.audit")
        return new
    except Exception:
        _sw.note("ai_ledger.note_overrun"); return overrun_state()


def tightened_hold(worst):
    """The amount to hold for the next call: max(worst case, worst case x the worst overrun ratio seen). None stays None."""
    if worst is None: return None
    try:
        r = Decimal(str(overrun_state()["ratio"]))
        return float(_dx(worst) * r) if r > 1 else worst
    except Exception: return worst


def failed(rid, http_status=None, error=None, sent=True) -> dict:
    """Post-send failure. Never-billed provider rejections (401/402/403/404/429) and requests that never left the box release;
    anything else (5xx, timeouts or connection drops after send, malformed replies) is UNKNOWN and keeps counting."""
    if http_status == 429:   # observability only
        try:
            from . import metrics
            metrics.incr("provider_429s")
        except Exception: _sw.note("ai_ledger.failed")
    if not sent:
        return release(rid, f"request never sent ({str(error)[:120] or 'connect failed'})")
    if http_status in NEVER_BILLED_HTTP:
        return release(rid, f"HTTP {http_status}: rejected before processing, not billed")
    why = f"HTTP {http_status}" if http_status else (str(error)[:200] if error else "unknown failure")
    return unknown(rid, why)


def ledger_status() -> dict:
    """Compact block for llm.status() and the owner UI."""
    try:
        s = summary()
        return {"state": s["activation"], "health": s["health"], "blocked_reason": block_reason(), "remaining_usd": s["remaining_usd"],
                "cap_usd": s["cap_usd"], "unknown_usd": s["unknown_usd"], "chain_ok": s["chain"]["ok"],
                "ledger_id": (s["identity"] or {}).get("ledger_id"), "pending_reconciliation": len(s["unknown"]), "supplier": supplier()}
    except Exception as ex:
        return {"state": "HELD", "error": type(ex).__name__, "blocked_reason": "spend ledger status unavailable"}


BUDGET_THRESHOLDS = (50, 80, 100)


def budget_status() -> dict:
    """In-app status data: spent, reserved and unknown against the ceiling, with threshold flags. Read-only and never initialises
    anything: with no ledger it returns before taking the file lock, so it creates no file. state is HELD unless the ledger is healthy
    AND activated. Amounts and flags are None (not 0) when the ledger is missing or fails its check, because then they are not known.
    A flag is True once spent + reserved + unknown reaches that percentage. This reads the gate's numbers; it does not affect the gate."""
    # round on 53d72055, C-9: with no ledger there is no cap in force. cap_usd used to be TOTAL_CAP_USD (the $40 evaluation ceiling),
    # which read as this deployment's budget. Unknown is None, and the block says "no ledger" in words.
    out = {"state": "HELD", "health": "ledger_missing", "ledger": "none", "reason": "no ledger: the spend ledger is not set up, so no cap is in force and no paid AI call can be made",
           "cap_usd": None, "spent_usd": None, "reserved_usd": None, "unknown_usd": None, "unknown_count": None, "used_usd": None, "used_pct": None,
           "thresholds": {str(t): None for t in BUDGET_THRESHOLDS}, "overrun": None}
    try:
        if not (_id_path().exists() or _ledger_path().exists() or _head_path().exists()):
            return out
        s = summary()
        if s["health"] != "ok":
            out.update(health=s["health"], reason=s["health_reason"])
            return out
        cap, used = _dx(s["cap_usd"]), _dx(s["exact"]["used_usd"])
        held = s["activation"] != "ACTIVE"; hs = hold_state()
        out.update(state="HELD" if hs["active"] else s["activation"], health="ok", hold=hs["active"],
                   reason=f"on hold: {hs['reason']}" if hs["active"] else ("; ".join(s["activation_reasons"]) if held else None), cap_usd=s["cap_usd"],
                   spent_usd=s["committed_usd"], reserved_usd=s["reserved_usd"], unknown_usd=s["unknown_usd"], unknown_count=len(s["unknown"]),
                   used_usd=_usd(used), used_pct=float(round(used * 100 / cap, 2)),
                   thresholds={str(t): used * 100 >= cap * t for t in BUDGET_THRESHOLDS})
        out["ledger"] = "present"
        ov = overrun_state()
        out["overrun"] = ov if ov["count"] else None
        return out
    except Exception as ex:   # status must never raise into a page: unreadable means HELD and unknown, never "fine"
        out.update(health="unavailable", reason=type(ex).__name__)
        return out


def owner_panel() -> dict:
    """E3 (c0c8e26a): the owner's plain AI budget panel. Read-only, never raises, creates no file:
    - state ACTIVE/HELD (budget_status), lifetime cap, spent, reserved + unknown, % used
    - member AI (the standing approval): state, today's spend across all workspaces vs the daily cap, per-workspace and per-call caps
    - activation: whether the per-commit activation still matches THIS deploy; when it doesn't, a plain 're-run activation' line
    Amounts are None when not known (never a made-up 0)."""
    b = budget_status()
    out = {"state": b.get("state"), "health": b.get("health"), "reason": b.get("reason"), "cap_usd": b.get("cap_usd"), "spent_usd": b.get("spent_usd"),
           "reserved_usd": b.get("reserved_usd"), "unknown_usd": b.get("unknown_usd"), "used_usd": b.get("used_usd"), "used_pct": b.get("used_pct"),
           "member": {"state": "OFF", "today_usd": None, "daily_cap_usd": None, "workspace_daily_cap_usd": None, "per_call_max_usd": None, "reasons": [],
                      "standing_file": None, "pricing_file": None, "models": [], "chat": None, "unknown_why": None},
           "activation": {"state": "HELD", "deploy_commit": None, "activated_commit": None, "rerun_needed": False, "message": None}}
    try:
        st = standing()
        m = out["member"]; m["state"] = st.get("state"); m["reasons"] = list(st.get("reasons") or [])[:3]
        m["standing_file"] = str(standing_path()); m["pricing_file"] = str(_pricing_path())
        m["models"] = [str(x) for x in ((st.get("record") or {}).get("models") or [])]
        if st.get("state") == "ACTIVE":
            caps = st["caps"]
            m.update(daily_cap_usd=_usd(caps["daily_global_usd"]), workspace_daily_cap_usd=_usd(caps["daily_tenant_usd"]), per_call_max_usd=_usd(caps["max_cost_usd"]))
        else:
            m["unknown_why"] = "member AI is not ACTIVE, so its caps don't apply: " + ("; ".join(m["reasons"]) or "no standing approval")
        # A1: what member chat would get right now, from the SAME gate the chat path uses (llm.ai_state)
        why = block_reason(purpose="chat", tenant="probe-tenant", member="probe-member")
        m["chat"] = "allowed" if why is None else why
        if b.get("health") == "ok":
            with _locked():
                day = _today()
                m["today_usd"] = _usd(_dsum(_counted_d(r) for r in _state().values() if str(r.get("ts") or "")[:10] == day))
    except Exception as ex:
        out["member"]["reasons"] = [f"member AI status unreadable: {type(ex).__name__}"]
    try:
        act = activation(); rec = act.get("record") or {}
        dep, was = current_candidate(), rec.get("candidate_commit")
        a = out["activation"]; a.update(state=act.get("state"), deploy_commit=(dep or "")[:8] or None, activated_commit=(str(was)[:8] if was else None))
        if act.get("state") == "ACTIVE":
            a["message"] = f"Activation: commit {str(was)[:8] if was else 'not known'}, this deploy {(dep or '')[:8] or 'not known'}: OK"
        else:
            moved = bool(was and dep and str(was) != str(dep))
            a["rerun_needed"] = moved or not was
            a["message"] = (f"AI is on hold for owner and eval calls: activation was for commit {str(was)[:8]}, this deploy is {dep[:8]}. "
                            "Re-run scripts/ai_activate.py on the server after every deploy." if moved else
                            "AI is on hold for owner and eval calls until activation is run: scripts/ai_activate.py on the server."
                            if not was else "AI is on hold: " + "; ".join((act.get("reasons") or [])[:2]))
    except Exception as ex:
        out["activation"]["message"] = f"activation status unreadable: {type(ex).__name__}"
    return out


# ---------------------------------------------------------------- CLI (human operations; never resets anything)
def _cli(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="python -m operator_ai.ai_ledger", description="Authoritative AI spend ledger (no reset/top-up exists).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status"); sub.add_parser("verify"); sub.add_parser("init"); sub.add_parser("recover"); sub.add_parser("pending")
    r = sub.add_parser("reconcile"); r.add_argument("rid"); r.add_argument("usd", type=float); r.add_argument("evidence")
    h = sub.add_parser("hold", help="deny every new chargeable call until a named person releases the hold"); h.add_argument("reason")
    u = sub.add_parser("release-hold", help="end the current hold; recorded in the chain"); u.add_argument("reason"); u.add_argument("--by", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "status": out = summary()
    elif a.cmd == "verify": out = {"health": health(), "chain": verify()}
    elif a.cmd == "init": out = init_ledger()
    elif a.cmd == "recover": out = {"moved_to_unknown": recover()}
    elif a.cmd == "pending": out = pending_reconciliation()
    elif a.cmd == "hold": out = {"entry": hold(a.reason), "stops_spend": True, "note": "New chargeable calls are denied until release-hold. Calls already in flight still settle."}
    elif a.cmd == "release-hold": out = {"entry": release_hold(a.reason, a.by), "stops_spend": False}
    else: out = reconcile(a.rid, a.usd, a.evidence)
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    _cli()
