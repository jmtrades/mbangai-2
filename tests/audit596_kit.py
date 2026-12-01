"""Shared helpers for the regression tests of Junior's exhaustive audit of windows-local-setup 596beae5 (tests/test_audit_596_*.py).

Everything goes over HTTP through /api/mbang/agent/threads, as the audit asks. The model is either off (the deterministic net) or
stubbed with the exact transcript the audit quoted (`model`), so no test makes a model call or touches the network."""
import json, time
from fastapi.testclient import TestClient
from operator_ai import db, llm

class lazy:
    """A module that did not exist at 596beae5, imported on first use: the test file still collects on that commit and each test
    fails on its own item (ModuleNotFoundError inside the test) instead of the whole file failing to import."""
    def __init__(self, name): self._name = name
    def __getattr__(self, attr):
        import importlib
        return getattr(importlib.import_module("operator_ai." + self._name), attr)


A = "/api/mbang/agent"
EX = "/api/mbang/exec"


def client(role="owner"):
    from operator_ai.app import app
    c = TestClient(app); c.__enter__()
    if role: assert c.post("/api/auth/demo", json={"role": role}).status_code == 200
    return c


def me(c):
    j = c.get("/api/me").json(); u = j.get("user", j)
    return {"username": u["username"], "role": u["role"]}


def turn(c, text, tid=None, t=120, attachments=None):
    body = {"text": text, **({"attachments": attachments} if attachments else {})}
    r = c.post(f"{A}/threads/{tid}/messages" if tid else f"{A}/threads", json=body); assert r.status_code == 200, r.text
    j = r.json(); tid = tid or j["id"]; mid = j["message_id"]
    for _ in range(t * 10):
        m = c.get(f"{A}/threads/{tid}/messages/{mid}").json()
        if m["meta"].get("status") != "running": return tid, m
        time.sleep(0.1)
    raise AssertionError("turn did not finish: " + text)


def kinds(m): return [e["t"] if e["t"] != "card" else "card:" + e["kind"] for e in m["meta"].get("events") or []]
def cards(m, kind=None): return [e for e in m["meta"].get("events") or [] if e.get("t") == "card" and (kind is None or e.get("kind") == kind)]
def tools_run(m):
    """Tools that ran successfully in this turn (meta.tools written by the agent loop), as a list of names."""
    return [t.get("tool") for t in (m["meta"].get("tools") or []) if isinstance(t, dict)]


def model(monkeypatch, reply=None, plan=None, chat=None):
    """Model ON, answering from a script. `reply`: the text every free-text call returns (the transcript the audit quoted).
    `plan`: the planner's JSON (default: a plain reply carrying `reply`). `chat(system, user, json_mode)` overrides both."""
    calls = []
    def _chat(system, user, json_mode=False, **kw):
        calls.append({"system": system, "user": user, "json": json_mode})
        if chat:
            out = chat(system, user, json_mode)
            if out is not None: return out, {}
        if json_mode: return (plan if plan is not None else {"action": "reply", "reply": reply or ""}), {}
        return reply or "", {}
    def _stream(system, user, **kw):
        calls.append({"system": system, "user": user, "stream": True})
        text = (chat(system, user, False) if chat else None) or reply or ""
        return iter([text[i:i + 9] for i in range(0, len(text), 9)])
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "budget_zero", lambda: False)
    monkeypatch.setattr(llm, "chat", _chat)
    monkeypatch.setattr(llm, "stream", _stream)
    return calls


def model_off(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: False)


def pending(kind_like="%"):
    with db.use(db.DB):
        rows = db.q("SELECT id, agent, kind, channel, recipient, subject, status, meta FROM queue WHERE status IN ('pending','blocked_guardrail') AND kind LIKE ? ORDER BY id", (kind_like,))
    for r in rows: r["meta"] = json.loads(r["meta"] or "{}")
    return rows


def anon():
    from operator_ai.app import app
    c = TestClient(app); c.__enter__(); return c
