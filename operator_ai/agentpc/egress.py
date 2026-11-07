"""Guarded egress proxy for ONE sandboxed browser job (runs in the app process, listens on a unix socket bind-mounted into the sandbox).

Every connection is checked by browser_service.guard_url (http/https on 80/443 only, no raw IPs, no internal names, the resolved
address must be public: loopback, RFC1918, CGNAT/tailscale 100.64/10, link-local/metadata 169.254.169.254, the app's own
127.0.0.1:8850-8860 are all refused) and then connected to the exact IP that was checked (no DNS-rebinding window).
Plain http: GET/HEAD only, one request per connection. https: CONNECT tunnel (the in-sandbox controller aborts non-GET requests).
Budgets per job: connections, bytes, and a wall-clock deadline. Everything refused is recorded for the run log.

Package 39: the decision is one pure function, decide(), so the policy is testable on any host, and it is per job:
- an optional allow-list (exact host or ".suffix"): a host not on it is refused even if it is public;
- an optional job token: a request without `Proxy-Authorization: Bearer <token>` (or X-APC-Token) is refused, so a socket that leaked
  to another member's sandbox is useless to it. The socket itself is one per job, created and removed by that job, under run/.
The listening side needs AF_UNIX, which Windows Python lacks: Proxy.__enter__ raises EgressUnsupported there instead of pretending."""
from __future__ import annotations
import os, secrets, socket, threading, time, urllib.parse
from .. import browser_service as bs

MAX_CONNS = 64
MAX_BYTES = 60 * 1024 * 1024
# Names that must never be reached from a member computer whatever they resolve to: the tailnet (our own public ts.net URL),
# tunnels to this box, internal/LAN suffixes. Chrome's own update/telemetry hosts are dropped too (noise, bytes).
DENY_SUFFIX = (".ts.net", ".tailscale.net", ".tailscale.com", "tailscale.io", ".ngrok.io", ".ngrok-free.app", ".ngrok.app", ".ngrok.dev",
               ".internal", ".local", ".localhost", ".lan", ".home.arpa", ".cluster.local", ".svc", ".corp")
DENY_HOSTS = {"localhost", "metadata", "metadata.google.internal", "update.googleapis.com", "clients2.google.com", "dl.google.com",
              "optimizationguide-pa.googleapis.com", "safebrowsing.googleapis.com", "accounts.google.com", "content-autofill.googleapis.com"}

class EgressUnsupported(Exception): pass

def supported() -> bool:
    """The proxy listens on an AF_UNIX socket the launcher bind-mounts into the sandbox; no AF_UNIX (Windows) = no proxy."""
    return hasattr(socket, "AF_UNIX") and os.name != "nt"

def host_denied(host):
    h = (host or "").lower().rstrip(".")
    return (not h) or h in DENY_HOSTS or any(h.endswith(s) or h == s.lstrip(".") for s in DENY_SUFFIX)

def norm_allow(allow):
    """-> frozenset of lower-case entries ('example.com' exact, '.example.com' = that domain and its subdomains) or None (no allow-list)."""
    if allow is None: return None
    out = set()
    for a in allow:
        a = str(a or "").strip().lower().rstrip(".")
        if a: out.add(a)
    return frozenset(out)

def host_allowed(host, allow) -> bool:
    """True when there is no allow-list, or the host is on it (exact, or under a '.suffix' entry)."""
    if allow is None: return True
    h = (host or "").lower().rstrip(".")
    if not h: return False
    for a in allow:
        if a.startswith("."):
            if h == a[1:] or h.endswith(a): return True
        elif h == a: return True
    return False

def _token_of(headers) -> str:
    hs = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
    t = hs.get("x-apc-token") or ""
    pa = hs.get("proxy-authorization") or ""
    if pa.lower().startswith("bearer "): t = t or pa[7:].strip()
    return t

def decide(method, target, headers=None, *, allow=None, token=None, resolve=True):
    """The whole policy for one proxied request -> {"ok": bool, "why": str, "host", "port", "scheme", "ip"}. Order: job token, method,
    target shape, deny-list, allow-list, SSRF guard (guard_url + resolved IPs must be public). Never raises."""
    method = str(method or ""); target = str(target or "")
    if token and not secrets.compare_digest(_token_of(headers), str(token)): return {"ok": False, "why": "bad or missing job token", "host": None}
    if method == "CONNECT":
        host, _, port = target.rpartition(":")
        try: port = int(port)
        except ValueError: return {"ok": False, "why": "bad port", "host": None}
        if port != 443: return {"ok": False, "why": "only port 443 for https", "host": host}
        host, scheme = host.strip("[]"), "https"
    elif method in ("GET", "HEAD"):
        u = urllib.parse.urlsplit(target)
        if u.scheme != "http" or not u.hostname: return {"ok": False, "why": "absolute http URL required", "host": None}
        try: port = u.port or 80
        except ValueError: return {"ok": False, "why": "bad port", "host": u.hostname}
        host, scheme = u.hostname, "http"
    else:
        return {"ok": False, "why": "read-only: only GET/HEAD", "host": None}
    host = (host or "").lower().rstrip(".")
    if host_denied(host): return {"ok": False, "why": "internal or blocked host", "host": host}
    if not host_allowed(host, allow): return {"ok": False, "why": "not on this job's allow-list", "host": host}
    url = f"{scheme}://{host}" + ("" if port in (80, 443) else f":{port}") + "/"
    try: bs.guard_url(url, resolve=resolve)
    except Exception as e: return {"ok": False, "why": str(e)[:80], "host": host}
    ip = None
    if resolve:
        try:
            ips = sorted(bs._resolve(host))
            from .. import egress_dns
            if egress_dns.tunnel_mode():
                # fake-IP tunnel: only ever connect to the tunnel's own address (guard_url already checked the REAL records over DoH)
                if not egress_dns.all_fake(ips): return {"ok": False, "why": "unexpected address on the tunnel resolver", "host": host}
            elif not ips or any(bs.ip_blocked(i) for i in ips): return {"ok": False, "why": "private or internal address", "host": host}
            ip = ips[0]
        except Exception as e: return {"ok": False, "why": str(e)[:80], "host": host}
    return {"ok": True, "why": "", "host": host, "port": port, "scheme": scheme, "ip": ip}

class Proxy:
    def __init__(self, run_dir, deadline_s=300, allow=None, token=None, member=None):
        self.id = secrets.token_hex(8)
        self.path = os.path.join(run_dir, f"px-{self.id}.sock")
        self.deadline = time.time() + deadline_s
        self.allow = norm_allow(allow); self.token = token; self.member = member
        self.conns = 0; self.bytes = 0; self.blocked: list[str] = []; self.hosts: set[str] = set()
        self._lk = threading.Lock(); self._stop = False

    def __enter__(self):
        if not supported(): raise EgressUnsupported("the egress proxy needs an AF_UNIX socket; unsupported on this platform")
        self.srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.srv.bind(self.path); os.chmod(self.path, 0o666); self.srv.listen(64); self.srv.settimeout(0.5)
        self.th = threading.Thread(target=self._loop, daemon=True); self.th.start()
        return self

    def __exit__(self, *a):
        self._stop = True
        try: self.srv.close()
        except OSError: pass
        try: os.unlink(self.path)
        except OSError: pass

    def _loop(self):
        while not self._stop:
            try: c, _ = self.srv.accept()
            except socket.timeout: continue
            except OSError: break
            threading.Thread(target=self._handle, args=(c,), daemon=True).start()

    def _deny(self, c, why, what):
        with self._lk: self.blocked.append(f"{what[:160]} ({why})")
        try: c.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        except OSError: pass
        c.close()

    def decide(self, method, target, headers=None):
        return decide(method, target, headers, allow=self.allow, token=self.token)

    def _target(self, host, port, scheme):
        """(ip, port) for an already-parsed host, or ValueError with the refusal reason (kept for callers/tests of the pre-package-39 API)."""
        d = self.decide("CONNECT" if scheme == "https" else "GET", f"{host}:{port}" if scheme == "https" else f"http://{host}" + ("" if port == 80 else f":{port}") + "/", {})
        if not d["ok"]: raise ValueError(d["why"])
        return d["ip"], d["port"]

    def _handle(self, c):
        c.settimeout(30)
        try:
            buf = b""
            while b"\r\n\r\n" not in buf and len(buf) < 16384:
                d = c.recv(4096)
                if not d: c.close(); return
                buf += d
            head, _, rest = buf.partition(b"\r\n\r\n")
            lines = head.decode("latin-1").split("\r\n"); parts = lines[0].split(" ")
            if len(parts) != 3: return self._deny(c, "bad request", lines[0])
            method, target, ver = parts
            hdrs = {}
            for l in lines[1:]:
                k, _, v = l.partition(":")
                if _: hdrs[k.strip().lower()] = v.strip()
            with self._lk:
                self.conns += 1
                over = self.conns > MAX_CONNS or time.time() > self.deadline or self.bytes > MAX_BYTES
            if over: return self._deny(c, "job budget used up", target)
            d = self.decide(method, target, hdrs)
            if not d["ok"]: return self._deny(c, d["why"], f"{method} {target}" if method != "CONNECT" else target)
            ip, port = d["ip"], d["port"]
            if method == "CONNECT":
                up = socket.create_connection((ip, port), timeout=15)
                c.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
                if rest: up.sendall(rest)
            else:
                u = urllib.parse.urlsplit(target)
                keep = [l for l in lines[1:] if l and not l.lower().startswith(("proxy-", "connection:", "keep-alive:", "x-apc-token:"))]
                path = (u.path or "/") + (f"?{u.query}" if u.query else "")
                req = f"{method} {path} {ver}\r\n" + "\r\n".join(keep) + "\r\nConnection: close\r\n\r\n"
                up = socket.create_connection((ip, port), timeout=15); up.sendall(req.encode("latin-1"))
            with self._lk: self.hosts.add(d["host"][:100])
            self._splice(c, up, plain=(method != "CONNECT"))
        except Exception:
            try: c.close()
            except OSError: pass

    def _splice(self, a, b, plain=False):
        def pump(x, y, count, up_dir):
            try:
                while True:
                    d = x.recv(65536)
                    if not d: break
                    if plain and up_dir: continue   # plain http: one request per connection, extra client bytes are dropped
                    if count:
                        with self._lk:
                            self.bytes += len(d)
                            if self.bytes > MAX_BYTES: break
                    y.sendall(d)
            except OSError: pass
            finally:
                for s in (x, y):
                    try: s.shutdown(socket.SHUT_RDWR)
                    except OSError: pass
        t = threading.Thread(target=pump, args=(a, b, False, True), daemon=True); t.start()
        pump(b, a, True, False); t.join(timeout=2)
        for s in (a, b):
            try: s.close()
            except OSError: pass
