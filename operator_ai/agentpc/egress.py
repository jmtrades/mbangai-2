"""Guarded egress proxy for ONE sandboxed browser job (runs in the app process, listens on a unix socket bind-mounted into the sandbox).

Every connection is checked by browser_service.guard_url (http/https on 80/443 only, no raw IPs, no internal names, the resolved
address must be public: loopback, RFC1918, CGNAT/tailscale 100.64/10, link-local/metadata 169.254.169.254, the app's own
127.0.0.1:8850-8860 are all refused) and then connected to the exact IP that was checked (no DNS-rebinding window).
Plain http: GET/HEAD only, one request per connection. https: CONNECT tunnel (the in-sandbox controller aborts non-GET requests).
Budgets per job: connections, bytes, and a wall-clock deadline. Everything refused is recorded for the run log."""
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

def host_denied(host):
    h = (host or "").lower().rstrip(".")
    return (not h) or h in DENY_HOSTS or any(h.endswith(s) or h == s.lstrip(".") for s in DENY_SUFFIX)

class Proxy:
    def __init__(self, run_dir, deadline_s=300):
        self.id = secrets.token_hex(8)
        self.path = os.path.join(run_dir, f"px-{self.id}.sock")
        self.deadline = time.time() + deadline_s
        self.conns = 0; self.bytes = 0; self.blocked: list[str] = []; self.hosts: set[str] = set()
        self._lk = threading.Lock(); self._stop = False

    def __enter__(self):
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

    def _target(self, host, port, scheme):
        if host_denied(host): raise ValueError("internal or blocked host")
        url = f"{scheme}://{host}" + ("" if port in (80, 443) else f":{port}") + "/"
        bs.guard_url(url)   # raises BrowseError when refused
        ips = sorted(bs._resolve(host))
        from .. import egress_dns
        if egress_dns.tunnel_mode():
            # fake-IP tunnel: only ever connect to the tunnel's own address (guard_url already checked the REAL records over DoH)
            if not egress_dns.all_fake(ips): raise ValueError("unexpected address on the tunnel resolver")
        elif not ips or any(bs.ip_blocked(i) for i in ips): raise ValueError("private or internal address")
        return ips[0], port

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
            with self._lk:
                self.conns += 1
                over = self.conns > MAX_CONNS or time.time() > self.deadline or self.bytes > MAX_BYTES
            if over: return self._deny(c, "job budget used up", target)
            if method == "CONNECT":
                host, _, port = target.rpartition(":")
                try: port = int(port)
                except ValueError: return self._deny(c, "bad port", target)
                if port != 443: return self._deny(c, "only port 443 for https", target)
                try: ip, port = self._target(host.strip("[]"), port, "https")
                except Exception as e: return self._deny(c, str(e)[:80], target)
                up = socket.create_connection((ip, port), timeout=15)
                c.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
                if rest: up.sendall(rest)
            else:
                if method not in ("GET", "HEAD"): return self._deny(c, "read-only: only GET/HEAD", f"{method} {target}")
                u = urllib.parse.urlsplit(target)
                if u.scheme != "http" or not u.hostname: return self._deny(c, "absolute http URL required", target)
                try: ip, port = self._target(u.hostname, u.port or 80, "http")
                except Exception as e: return self._deny(c, str(e)[:80], target)
                hdrs = [l for l in lines[1:] if l and not l.lower().startswith(("proxy-", "connection:", "keep-alive:"))]
                path = (u.path or "/") + (f"?{u.query}" if u.query else "")
                req = f"{method} {path} {ver}\r\n" + "\r\n".join(hdrs) + "\r\nConnection: close\r\n\r\n"
                up = socket.create_connection((ip, port), timeout=15); up.sendall(req.encode("latin-1"))
            with self._lk: self.hosts.add((u.hostname if method != "CONNECT" else host)[:100])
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
