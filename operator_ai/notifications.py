"""In-app notification bell, per workspace and per user (agent_memory.scope_dir). In-app only: nothing here leaves the app."""
import json, re, time, uuid
from . import agent_memory

def _f(user): return agent_memory.scope_dir("notifications") / (re.sub(r"[^a-zA-Z0-9_.-]", "_", user)[:60] + ".json")
def items(user):
    try: return json.loads(_f(user).read_text())
    except Exception: return []
def add(user, title, href="", kind="info", body=""):
    xs = items(user); n = {"id": uuid.uuid4().hex[:10], "title": str(title)[:140], "body": str(body)[:300], "href": href, "kind": kind, "at": time.time(), "read": False}
    xs.append(n); _f(user).write_text(json.dumps(xs[-60:], default=str)); return n
def mark_read(user, ids=None):
    xs = items(user)
    for x in xs:
        if ids is None or x["id"] in ids: x["read"] = True
    _f(user).write_text(json.dumps(xs, default=str)); return sum(not x["read"] for x in xs)
def resolve_handoff(user, session):
    href = f"#/agent?browser={session}"
    rows = items(user)
    keep = [x for x in rows if x.get("kind") != "browser_handoff" or x.get("href") != href]
    if len(rows) != len(keep): _f(user).write_text(json.dumps(keep))


def listing(user):
    cutoff = time.time() - 2*3600
    xs = [x for x in reversed(items(user)) if x.get("kind") != "browser_handoff" or x.get("at",0) > cutoff]
    return {"items": xs[:30], "unread": sum(not x["read"] for x in xs)}
