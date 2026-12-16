"""Round on 53d72055, C-7 (audit item 27, extended): DNS rebinding in the page reader (browse.py) and the video downloader (yt-dlp).

Both checked a host name and then let another program look the name up AGAIN to connect: Chrome under Playwright, and yt-dlp. A name
that answers with a public address for the check and with 127.0.0.1 / 169.254.169.254 for the connect got through to this box's own
ports. workspace.fetch already closes this for plain reads by connecting to the address it checked.

This is the same pin for programs we do not control. A small forward proxy on loopback, used as Chrome's --proxy-server and yt-dlp's
--proxy. With a proxy set, neither program resolves a host itself: it hands the proxy the NAME. For every request and every
CONNECT the proxy

  1. refuses anything but http on port 80 and https on port 443, raw IP addresses and internal names (workspace's syntax rules);
  2. resolves the name ONCE and refuses unless every answer is a public address (workspace.check_pinned);
  3. connects to exactly that checked address. The name is never looked up a second time, so there is nothing to rebind.

Read-only: plain-http requests are limited to GET / HEAD / OPTIONS. TLS is end to end between the client and the site (CONNECT), so
certificates are still checked against the host name by the client. Nothing is cached or logged except the last verdicts (host,
checked address, allowed or why not) kept in memory for the tests and the owner's diagnostics."""
import collections
import ipaddress
import os
import selectors
import socket
import socketserver
import threading

from . import workspace

FAKE_IP = ipaddress.ip_network("198.18.0.0/15")   # the sandbox egress tunnel's fake-IP DNS range (see browse.check / egress_dns)
PORTS = {80: "http", 443: "https"}
READ_ONLY = ("GET", "HEAD", "OPTIONS")
MAX_HEAD = 64 * 1024
IDLE_S = 60
LOG = collections.deque(maxlen=200)               # (host, port, ip or None, "ok" | reason)
_SRV = {"srv": None, "addr": None}
_LK = threading.Lock()


# Chrome's own updater / field-trial endpoints. Since N-3 these reach this proxy like page requests do; they are never page
# content, so they are refused rather than sent out from the server.
CHROME_SERVICE = ("update.googleapis.com", "clients2.google.com", "optimizationguide-pa.googleapis.com", "safebrowsing.googleapis.com")
# In OPERATOR_ENV=test, headless Chrome's start-up probes (sign-in, connectivity) are refused too, so a browser test never reaches
# the internet through this proxy. In the app these names are left alone: real pages load from them.
CHROME_TEST_PROBES = ("accounts.google.com", "www.gstatic.com", "www.google.com")


def _chrome_service(host):
    h = (host or "").lower().rstrip(".")
    if h in CHROME_SERVICE or h.endswith(".gvt1.com"): return True
    return os.environ.get("OPERATOR_ENV") == "test" and h in CHROME_TEST_PROBES


def _suite_probe(host):
    """Offline pytest installs a socket guard. Chrome's sign-in and connectivity probes are not a page the member asked
    for, so they are refused before any socket. A production process has no guard, and a real page on these names still loads."""
    if not getattr(socket, "_opai_net_guard", False): return False
    h = (host or "").lower().rstrip(".")
    return h in CHROME_TEST_PROBES


def resolve_pinned_ips(host, port):
    """-> every checked public address for host:port, IPv4 first. Raises ValueError when the name must be refused."""
    if port not in PORTS: raise ValueError("only ports 80/443")
    if _chrome_service(host) or _suite_probe(host): raise ValueError("browser background service, not page content")
    url = f"{PORTS[port]}://{host}:{port}/"
    try:
        _u, ips = workspace.pinned_ips(url)
        return ips
    except ValueError as e:
        from . import egress_dns
        if "non-public" not in str(e) or not egress_dns.tunnel_mode(): raise
        # sandbox egress tunnel: local DNS answers every name with a fake address the tunnel routes; the name's REAL records are
        # checked over DNS-over-HTTPS (egress_dns.public_name), and the connection still goes to an address looked up here.
        workspace.check_url(url, resolve=False)
        ips = []
        for i in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM):
            ip = ipaddress.ip_address(i[4][0].split("%")[0])
            if ip not in FAKE_IP: raise
            if str(ip) not in ips: ips.append(str(ip))
        if ips and egress_dns.public_name(host)[0]: return ips
        raise


def resolve_pinned(host, port):
    """-> the first checked address (IPv4 before IPv6). Raises ValueError (plain reason) when it must be refused."""
    return resolve_pinned_ips(host, port)[0]


def _test_host(host, port):
    """tests/test_browser_service.py's local fixture server (browser_service.ALLOW_TEST_HOSTS, a tests-only set that is empty in the app):
    the same exemption guard_url gives it, so the browser tests still reach their fixture now that Chrome always uses this proxy (N-3)."""
    try:
        from . import browser_service as _bs
        return f"{host}:{port}" in _bs.ALLOW_TEST_HOSTS
    except Exception:
        return False


def connect_upstream(ip, port, timeout=20):
    """The only place the proxy opens an outside connection: to the checked ADDRESS, never to a name.
    The offline suite's socket guard fails the test if any public address is dialled. Chrome's own leftover
    probes are not the page under test, so they stop here, before a socket, and the proxy answers unreachable."""
    if getattr(socket, "_opai_net_guard", False):
        try:
            public = not ipaddress.ip_address(str(ip)).is_loopback
        except ValueError:
            public = True
        if public:
            raise OSError("offline suite: not dialling a public address")
    return socket.create_connection((ip, port), timeout)


def _relay(a, b):
    """selectors, not a bare select(): on Linux the default selector is epoll (poll as the fallback), so a socket whose fd is
    >= 1024 (a long run of Chrome sessions hits that) still works; on Windows, which has no poll(), it is select(), where the
    fd number does not matter. A closed or failed socket shows as readable and the recv below ends the relay."""
    try:
        sel = selectors.DefaultSelector()
    except OSError:
        return
    try:
        sel.register(a, selectors.EVENT_READ)
        sel.register(b, selectors.EVENT_READ)
        while True:
            events = sel.select(IDLE_S)
            if not events: return
            for key, _ev in events:
                s = key.fileobj
                data = s.recv(65536)
                if not data: return
                (b if s is a else a).sendall(data)
    except (OSError, ValueError):
        return
    finally:
        sel.close()


def _refuse(sock, why, pin="refused"):
    """403 stays the refusal status (SSRF and a dial the stand-in rejects). X-MBang-Pin tells a caller this is the proxy,
    not the target site's own HTTP 403 login wall. pin=unreachable is a connect failure; pin=refused is a policy block."""
    body = f"Refused by the page reader: {why}\n".encode("utf-8", "replace")
    try:
        sock.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Type: text/plain; charset=utf-8\r\nConnection: close\r\n"
                     + f"X-MBang-Pin: {pin}\r\n".encode()
                     + b"Content-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body)
    except OSError:
        pass


def _dial(ips, port):
    """Try each checked address. The first that connects wins; a dead first address is not the whole answer."""
    last = None
    for ip in ips:
        try:
            return connect_upstream(ip, port), ip
        except OSError as e:
            last = e
    raise OSError("the site could not be reached") from last


def _split_host(hp, default_port):
    hp = hp.strip()
    if hp.startswith("["): raise ValueError("raw IPs and internal hostnames are refused")
    host, _, port = hp.partition(":")
    try: return host.lower().rstrip("."), int(port) if port else default_port
    except ValueError: raise ValueError("bad port") from None


class _Handler(socketserver.BaseRequestHandler):
    def handle(self):
        c = self.request; c.settimeout(IDLE_S)
        head = b""
        try:
            while b"\r\n\r\n" not in head and len(head) < MAX_HEAD:
                chunk = c.recv(8192)
                if not chunk: return
                head += chunk
        except OSError:
            return
        if b"\r\n\r\n" not in head: return _refuse(c, "request too large")
        raw_head, rest = head.split(b"\r\n\r\n", 1)
        lines = raw_head.decode("latin-1").split("\r\n")
        try: method, target, _ver = lines[0].split(" ", 2)
        except ValueError: return _refuse(c, "bad request")
        host = port = None; up = None
        try:
            if method.upper() == "CONNECT":
                host, port = _split_host(target, 443)
                test = _test_host(host, port)
                if port not in (443, 80) and not test: raise ValueError("only https on port 443 (or http on 80) may be tunnelled")
                ip = host if test else resolve_pinned(host, port)
                if port == 80 or (test and port != 443):
                    # N-3: Playwright's own fetch tunnels plain http too. The tunnel is plaintext, so the read-only rule still applies:
                    # the request inside is read BEFORE anything outside is dialled, and only GET / HEAD / OPTIONS go on.
                    c.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
                    inner = rest
                    while b"\r\n\r\n" not in inner and len(inner) < MAX_HEAD:
                        chunk = c.recv(8192)
                        if not chunk: return
                        inner += chunk
                    # (the tests' loopback fixture is exempt: it stands in for an https site, where a form POST is tunnelled unread)
                    if inner.split(b" ", 1)[0].decode("latin-1").upper() not in READ_ONLY and not test:
                        LOG.append((host, port, None, "read-only: that request method is refused"))
                        return _refuse(c, "read-only: that request method is refused")
                    rest = inner
                if test:
                    up = connect_upstream(ip, port)
                else:
                    try:
                        ips = resolve_pinned_ips(host, port)
                    except Exception:
                        ips = [ip]
                    if ip not in ips:
                        ips = [ip] + [x for x in ips if x != ip]
                    up, ip = _dial(ips, port)
                LOG.append((host, port, ip, "ok"))
                if port != 80 and not (test and port != 443): c.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
                if rest: up.sendall(rest)
            else:
                import urllib.parse
                u = urllib.parse.urlsplit(target)
                if method.upper() not in READ_ONLY and not _test_host((u.hostname or "").lower(), u.port or 80):
                    raise ValueError("read-only: that request method is refused")
                if u.scheme != "http" or not u.hostname: raise ValueError("only http(s) URLs")
                if u.username or u.password: raise ValueError("URLs with credentials are refused")
                host, port = u.hostname.lower().rstrip("."), u.port or 80
                if _test_host(host, port):
                    ip = host
                    up = connect_upstream(ip, port)
                else:
                    if port != 80: raise ValueError("only http on port 80")
                    ips = resolve_pinned_ips(host, port)
                    up, ip = _dial(ips, port)
                LOG.append((host, port, ip, "ok"))
                path = (u.path or "/") + (("?" + u.query) if u.query else "")
                keep = [l for l in lines[1:] if l and not l.lower().startswith(("proxy-", "connection:"))]
                up.sendall((f"{method} {path} HTTP/1.1\r\n" + "\r\n".join(keep) + "\r\nConnection: close\r\n\r\n").encode("latin-1") + rest)
        except ValueError as e:
            LOG.append((host, port, None, str(e))); return _refuse(c, str(e))
        except OSError as e:
            LOG.append((host, port, None, f"connect failed: {type(e).__name__}"))
            try:
                if up: up.close()
            except OSError: pass
            return _refuse(c, "the site could not be reached", pin="unreachable")
        try: _relay(c, up)
        finally:
            try: up.close()
            except OSError: pass


class _Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def address():
    """'127.0.0.1:<port>' of the pin proxy, started on first use (one per process, loopback only, daemon threads)."""
    with _LK:
        if _SRV["srv"] is None:
            srv = _Server(("127.0.0.1", 0), _Handler)
            threading.Thread(target=srv.serve_forever, name="pin-proxy", daemon=True).start()
            _SRV.update(srv=srv, addr=f"127.0.0.1:{srv.server_address[1]}")
        return _SRV["addr"]


def url(): return "http://" + address()


def chrome_args():
    """Chrome flags that send EVERY request through the pin proxy: loopback is not exempt (<-loopback>), nothing is pre-resolved,
    and WebRTC cannot open a UDP path around it."""
    return [f"--proxy-server={url()}", "--proxy-bypass-list=<-loopback>", "--dns-prefetch-disable",
            "--force-webrtc-ip-handling-policy=disable_non_proxied_udp", "--disable-quic",
            # Chrome's own background traffic (component updates, safe-browsing / optimisation lookups) now goes through this proxy too;
            # it is not part of the page, so it is switched off rather than sent out from the server.
            "--disable-background-networking", "--disable-component-update", "--disable-domain-reliability",
            "--disable-sync", "--metrics-recording-only", "--no-first-run", "--disable-client-side-phishing-detection", "--no-pings"]


def playwright_proxy():
    """N-3 (round on 0811935b): Playwright's own fetch (route.fetch in browser_service and agentpc/browser_session) runs in the
    driver, not in Chrome, so Chrome's --proxy-server flag never reached it and the driver looked the name up again. Playwright
    gives the launch / context `proxy` option to BOTH Chrome and that fetch, so this one setting pins every request."""
    return {"server": url()}


def hardening_args():
    """The chrome_args() flags other than --proxy-server (Playwright sets that from playwright_proxy(), with loopback not exempt)."""
    return [a for a in chrome_args() if not a.startswith("--proxy-server=")]


def ytdlp_args():
    """yt-dlp options: every request (page, API, media) goes through the pin proxy."""
    return ["--proxy", url()]
