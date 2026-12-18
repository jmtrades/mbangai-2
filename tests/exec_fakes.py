"""A fake `requests.request` for the executor hub: records every live call and answers from a route table. No network."""
import json, uuid
import pytest, requests
from operator_ai import tenancy, connections, exec_hub as hub

class Resp:
    def __init__(self, code, body, headers=None):
        self.status_code, self._b, self.headers = code, body, headers or {}
        self.content = b"x" if body is not None else b""; self.text = json.dumps(body)
    def json(self):
        if self._b is None: raise ValueError
        return self._b

class FakeNet:
    def __init__(self): self.calls, self.routes = [], []
    def on(self, method, contains, *responses):
        self.routes.append([method, contains, list(responses)]); return self
    def __call__(self, method, url, headers=None, json=None, data=None, params=None, auth=None, timeout=None, allow_redirects=True):
        self.calls.append({"method": method, "url": url, "headers": headers or {}, "json": json, "data": data, "params": params, "auth": auth, "allow_redirects": allow_redirects})
        for r in self.routes:
            if r[0] == method and r[1] in url:
                resp = r[2].pop(0) if len(r[2]) > 1 else r[2][0]
                return resp if isinstance(resp, Resp) else Resp(200, resp)
        return Resp(404, {"error": {"message": "no fake route"}})
    def urls(self, method=None): return [c["url"] for c in self.calls if not method or c["method"] == method]

@pytest.fixture
def net(monkeypatch):
    n = FakeNet(); monkeypatch.setattr(requests, "request", n); monkeypatch.setattr(hub, "SLEEP", lambda s: None); monkeypatch.setattr(hub, "SYNC", True)
    yield n

OWNER = {"role": "owner", "username": "boss"}
COACH = {"role": "coach", "username": "coach"}

def _mark_tested(cid):
    import time
    v = connections._load(); cid = connections.canon(cid)
    v.setdefault("_tests", {})[cid] = {"ok": True, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "ts": time.time(), "message": "test fixture: passed",
                                       "gen": int((v.get(connections.GEN_KEY) or {}).get(cid) or 0)}
    connections._save(v)

def tenant(conn=None, values=None, live=False, area=None, practice=True, fund=False):
    """A real client workspace. Real workspaces never simulate unless the owner opts an area into practice, so these
    executor tests opt every area in (practice=True); pass practice=False to see the honest 'setup' default."""
    t = f"x{uuid.uuid4().hex[:8]}"; tenancy.provision(t, "Exec Co", "client", owner_username="boss", owner_password="correct-horse-battery-1")
    hub.load_areas()
    with tenancy.use(t):
        if practice:
            for aid in hub.AREAS: hub.set_practice(aid, True, OWNER)
        if conn:
            connections.save(conn, values, "test")
            if live and hub.AREAS.get(area or conn, {}).get("live_needs_test"):   # N-5: such areas go live only after a passing test;
                _mark_tested(conn)                                                 # stand in for the owner's earlier Test press
            hub.set_live(area or conn, bool(live), OWNER)
        if fund:   # a paying member (Growth, 40,000 credits): funnel/webinar builds are billed at their fixed price since Phase 2
            from operator_ai import credits
            credits.set_plan("growth"); credits._wallet()
    return t
