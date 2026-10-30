"""Business memory for the chat agent: short facts the user asks it to remember ("remember my close rate is 22%"), shared across all
their chats and fed into every build through the profile context. Private to the user; plain JSON under the data dir; the user can
list and forget them. Never stores secrets (anything key/password-like is refused)."""
import json, re, threading, time
from pathlib import Path
from . import config

_L = threading.Lock()
MAX = 40
SECRETY = re.compile(r"\b(?:password|passcode|api[ _-]?key|secret|token|card number|cvv|pin)\b|\b(?:xai|sk|hf|pk|ghp)[-_][A-Za-z0-9_\-]{8,}|\b\d{12,19}\b", re.I)

def scope_dir(name):
    """Per-workspace folder: a client tenant's files live beside its own database, never in the owner's; the DEMO db gets its own too."""
    from . import db
    p = Path(db.path()); root = Path(config.DATA_DIR)
    base = p.parent if p.parent.resolve() != root.resolve() else root
    d = base / (name + ("_demo" if db.is_demo_db() else "")); d.mkdir(parents=True, exist_ok=True); return d
def _p(user): return scope_dir("agent_memory") / (re.sub(r"[^a-zA-Z0-9_.-]", "_", user)[:60] + ".json")
def items(user):
    try: return json.loads(_p(user).read_text())
    except Exception: return []
def add(user, fact):
    fact = re.sub(r"\s+", " ", fact or "").strip().rstrip(".")[:240]
    if len(fact) < 3: raise ValueError("Nothing to remember.")
    if SECRETY.search(fact): raise ValueError("I don't store passwords, keys, card numbers or codes. Keep those in your password manager.")
    with _L:
        cur = [x for x in items(user) if x["fact"].lower() != fact.lower()]
        cur.append({"fact": fact, "at": time.time()}); cur = cur[-MAX:]
        _p(user).write_text(json.dumps(cur))
    return fact
def forget(user, what=None):
    with _L:
        cur = items(user)
        keep = [] if not what else [x for x in cur if what.lower() not in x["fact"].lower()]
        _p(user).write_text(json.dumps(keep))
    return len(cur) - len(keep)
def context(user, limit=600):
    out, n = [], 0
    for x in reversed(items(user)):
        if n + len(x["fact"]) > limit: break
        out.append(x["fact"]); n += len(x["fact"]) + 2
    return "; ".join(reversed(out))
