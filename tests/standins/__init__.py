"""S15: recorded HTTP-level stand-ins for the outside APIs the sandbox wiring run exercised (GoHighLevel and Google Ads).

`install(monkeypatch)` points BOTH of the app's HTTP layers at them: `requests` (exec_hub.Http, connections, oauth_connect) and httpx
through operator_ai/live/net.py (LiveGHL, connectors). Any other host raises before a socket is opened, so a test that uses the
stand-ins cannot reach the internet. Every request is recorded (method, path, params, JSON body) so a test can assert exact bodies;
a request that names a location or customer outside the allowlist is recorded as a violation and FAILS the test at teardown
(tests/conftest.py `standins` fixture) unless the test itself asserted on `violations` and cleared them.

All ids, names and tokens here are obviously fake (R3). Nothing in this package talks to a real service."""
import json as _json
from urllib.parse import urlsplit, parse_qsl
import httpx, requests

from .ghl import GHLStandin, SANDBOX_LOC, ALDERSTONE, TOKEN, TOKEN_NO_NOTES   # noqa: F401
from .google_ads import GoogleAdsStandin, MANAGER, CLIENT   # noqa: F401


class Resp:
    """The slice of requests.Response the app reads."""
    def __init__(self, status, body, headers=None):
        self.status_code = status; self._b = body
        self.headers = {"content-type": "application/json", **(headers or {})}
        self.text = "" if body is None else _json.dumps(body); self.content = self.text.encode()
        self.ok = status < 400
    def json(self):
        if self._b is None: raise ValueError("no body")
        return self._b
    def raise_for_status(self):
        if self.status_code >= 400: raise requests.HTTPError(f"HTTP {self.status_code}", response=self)


class Standins:
    def __init__(self):
        self.ghl, self.gads = GHLStandin(), GoogleAdsStandin()
        self.other = []   # hosts that are neither: refused, recorded
    # ---- one router for both transports
    def route(self, method, url, params=None, json=None, data=None, headers=None):
        sp = urlsplit(url); host = (sp.hostname or "").lower()
        q = dict(parse_qsl(sp.query)); q.update({k: v for k, v in (params or {}).items() if v is not None})
        if host.endswith("leadconnectorhq.com"): return self.ghl.handle(method.upper(), sp.path, q, json, data, headers or {})
        if host in ("googleads.googleapis.com", "oauth2.googleapis.com"): return self.gads.handle(method.upper(), host, sp.path, q, json, data, headers or {})
        self.other.append(f"{method} {host}{sp.path}")
        raise RuntimeError(f"stand-ins: {method} {host} is not a stood-in host, and tests never reach the internet")
    @property
    def violations(self): return self.ghl.violations + self.gads.violations
    def clear_violations(self): self.ghl.violations.clear(); self.gads.violations.clear()
    # ---- transports
    def _requests(self, session, method, url, params=None, data=None, headers=None, json=None, **kw):
        if isinstance(data, (bytes, str)) and json is None:
            try: json = _json.loads(data)
            except ValueError: pass
        status, body = self.route(method, url, params, json, data if isinstance(data, dict) else None, headers)
        return Resp(status, body)
    def _httpx(self, request):
        body = None
        if request.content:
            try: body = _json.loads(request.content)
            except ValueError: body = None
        status, out = self.route(request.method, str(request.url), None, body, None, dict(request.headers))
        return httpx.Response(status, json=out if out is not None else {})
    def install(self, monkeypatch):
        from operator_ai.live import net
        from operator_ai import exec_hub as hub
        me = self
        monkeypatch.setattr(requests.sessions.Session, "request", lambda s, method, url, **kw: me._requests(s, method, url, **kw))
        monkeypatch.setattr(requests, "request", lambda method, url, **kw: me._requests(None, method, url, **kw))
        monkeypatch.setattr(requests, "get", lambda url, **kw: me._requests(None, "GET", url, **kw))
        monkeypatch.setattr(requests, "post", lambda url, **kw: me._requests(None, "POST", url, **kw))
        monkeypatch.setattr(net, "_TRANSPORT", httpx.MockTransport(self._httpx))
        monkeypatch.setattr(net, "_SLEEP", lambda s: None)
        monkeypatch.setattr(hub, "SLEEP", lambda s: None)
        return self
