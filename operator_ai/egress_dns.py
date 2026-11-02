"""Public-web reads on a box whose resolver is a fake-IP egress tunnel (every name answers 198.18.0.0/15 and the tunnel
resolves for real outside the box).

Before this, the guard only trusted the fake answer when the SAND_EGRESS_TUNNEL_PROXY_ADDR shell variable was set, so the live
workers (started with a clean env) refused every page. Now:
  * tunnel_mode(): the DATA_DIR/egress_mode file ("tunnel" | "direct" | "auto", default auto) decides; in auto the box is
    probed: a random name under the reserved .invalid TLD (RFC 6761: never resolves on real DNS) answering inside 198.18/15
    means a fake-IP resolver. The env variable still counts. The answer is cached for 5 minutes.
  * public_name(host): a fake answer says nothing about where the name really points, so the real A/AAAA records are read
    over DNS-over-HTTPS (dns.google, then cloudflare-dns.com) and EVERY address must be public (browser_service.ip_blocked:
    loopback, RFC1918, CGNAT/Tailscale 100.64/10, link-local/metadata, reserved...). No answer = refused (fail closed).
    Rebinding-style records (TTL under MIN_TTL seconds) are refused, and the verdict is cached for at most 60 s.
The box itself only ever connects to the tunnel's fake address, never to an address taken from a page or DNS answer, and
ports stay 80/443, so 127.0.0.1:8850-8860, the tailnet and metadata are not reachable from a member's computer this way."""
from __future__ import annotations
import ipaddress, os, secrets, socket, threading, time

FAKE_IP = ipaddress.ip_network("198.18.0.0/15")
MIN_TTL = 5
DOH = ("https://dns.google/resolve", "https://cloudflare-dns.com/dns-query")
_LK = threading.Lock()
_MODE: list = [0.0, None]
_CACHE: dict[str, tuple[float, bool, str]] = {}

def _mode_file():
    from . import config
    p = config.DATA_DIR / "egress_mode"
    try: return p.read_text().strip().lower() if p.exists() else "auto"
    except OSError: return "auto"

def _probe() -> bool:
    try: ips = {i[4][0] for i in socket.getaddrinfo(f"apc-probe-{secrets.token_hex(6)}.invalid", 443)}
    except OSError: return False
    try: return bool(ips) and all(ipaddress.ip_address(i.split("%")[0]) in FAKE_IP for i in ips)
    except ValueError: return False

def tunnel_mode() -> bool:
    m = _mode_file()
    if m == "direct": return False
    if m == "tunnel" or os.environ.get("SAND_EGRESS_TUNNEL_PROXY_ADDR"): return True
    with _LK:
        if _MODE[1] is not None and time.time() - _MODE[0] < 300: return _MODE[1]
    v = _probe()
    with _LK: _MODE[0], _MODE[1] = time.time(), v
    return v

def all_fake(ips) -> bool:
    try: return bool(ips) and all(ipaddress.ip_address(str(i).split("%")[0]) in FAKE_IP for i in ips)
    except ValueError: return False

def _doh(host):
    """-> (ips, min_ttl) from a public DoH resolver, or raise."""
    import httpx
    last = None
    for base in DOH:
        try:
            ips, ttls = [], []
            with httpx.Client(timeout=6, headers={"accept": "application/dns-json"}) as c:
                for typ in ("A", "AAAA"):
                    r = c.get(base, params={"name": host, "type": typ}); r.raise_for_status(); j = r.json()
                    if j.get("Status") not in (0, 3): raise RuntimeError(f"dns status {j.get('Status')}")
                    for a in j.get("Answer") or []:
                        if a.get("type") in (1, 28): ips.append(str(a.get("data") or "")); ttls.append(int(a.get("TTL") or 0))
            return ips, (min(ttls) if ttls else 0)
        except Exception as e: last = e
    raise RuntimeError(f"no DNS-over-HTTPS answer ({type(last).__name__})")

def public_name(host) -> tuple[bool, str]:
    """(ok, why). True only when the name's REAL addresses are all public."""
    from .browser_service import ip_blocked
    h = (host or "").lower().rstrip(".")
    hit = _CACHE.get(h)
    if hit and time.time() < hit[0]: return hit[1], hit[2]
    try:
        ips, ttl = _doh(h)
        if not ips: ok, why, keep = False, "doesn't resolve", 30
        elif any(ip_blocked(i) for i in ips): ok, why, keep = False, "resolves to a private or internal address", 60
        elif ttl < MIN_TTL: ok, why, keep = False, "uses rebinding-style DNS (TTL under 5 s)", 30
        else: ok, why, keep = True, "", min(60, max(ttl, 5))
    except Exception: ok, why, keep = False, "couldn't be checked (DNS-over-HTTPS didn't answer)", 10
    if len(_CACHE) > 2000: _CACHE.clear()
    _CACHE[h] = (time.time() + keep, ok, why)
    return ok, why
