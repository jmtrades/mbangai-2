"""Client audit (Dec 2026), security 4: a connection test dials a server the member typed, so it must not reach private addresses."""
import socket
import pytest


def _dns(monkeypatch, table):
    def gai(host, *a, **k):
        if host not in table: raise socket.gaierror("no such host")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (table[host], 0))]
    monkeypatch.setattr(socket, "getaddrinfo", gai)


def test_guard_host_refuses_private_targets_and_odd_ports(monkeypatch):
    from operator_ai import connections as C
    _dns(monkeypatch, {"smtp.good-mail.com": "93.184.216.34", "db.evil-rebind.com": "10.0.0.5", "meta.evil.com": "169.254.169.254", "lo.evil.com": "127.0.0.1"})
    assert C.guard_host("SMTP.good-mail.com.", 587, C.SMTP_PORTS) == "smtp.good-mail.com"
    assert C.guard_host("unresolved.acme.example", "465", C.SMTP_PORTS) == "unresolved.acme.example"   # fails at the connect instead
    for host in ("127.0.0.1", "10.0.0.5", "[::1]", "localhost", "redis", "db.internal", "db.evil-rebind.com", "meta.evil.com", "lo.evil.com", "a/b.com", "u@h.com", ""):
        with pytest.raises(ValueError): C.guard_host(host, 587, C.SMTP_PORTS)
    for port in (22, 5432, 6379, 80, "x"):
        with pytest.raises(ValueError): C.guard_host("smtp.good-mail.com", port, C.SMTP_PORTS)
    with pytest.raises(ValueError): C.guard_host("smtp.good-mail.com", 587, C.IMAP_PORTS)


def test_smtp_and_mailbox_tests_never_dial_a_private_host(monkeypatch):
    from operator_ai import connections as C, exec_hub as hub
    from operator_ai.areas import email_send as E
    _dns(monkeypatch, {"db.evil-rebind.com": "10.0.0.5"})
    dialled = []
    monkeypatch.setattr(E, "SMTP", lambda *a, **k: dialled.append(a) or (_ for _ in ()).throw(AssertionError("dialled")))
    monkeypatch.setattr(E, "SMTP_SSL", lambda *a, **k: dialled.append(a) or (_ for _ in ()).throw(AssertionError("dialled")))
    with pytest.raises(hub.ExError) as e: E._smtp({"smtp_host": "db.evil-rebind.com", "smtp_port": "587"})
    assert "private address" in str(e.value)
    with pytest.raises(hub.ExError): E._smtp({"smtp_host": "smtp.good-mail.com", "smtp_port": "6379"})
    import imaplib
    monkeypatch.setattr(imaplib, "IMAP4_SSL", lambda *a, **k: dialled.append(a) or (_ for _ in ()).throw(AssertionError("dialled")))
    ok, why = C._t_mailbox({"imap_host": "127.0.0.1", "username": "u", "password": "p"})
    assert ok is False and "server name" in why
    assert dialled == []


def test_hosting_test_refuses_private_urls_and_does_not_follow_redirects(monkeypatch):
    from operator_ai import connections as C
    seen = {}
    def fake_http(method, url, **k): seen.update(url=url, **k); return 302, {}
    monkeypatch.setattr(C, "_http", fake_http)
    for url in ("https://127.0.0.1", "https://localhost", "https://app.internal", "https://10.1.2.3:8443"):
        ok, _ = C._t_hosting({"public_base_url": url}); assert ok is False
    assert seen == {}
    from operator_ai import browser_service as B
    monkeypatch.setattr(B, "guard_url", lambda u, resolve=True: u)
    ok, _ = C._t_hosting({"public_base_url": "https://pages.good-host.com"})
    assert ok is False and seen["url"] == "https://pages.good-host.com/api/health" and seen["redirects"] is False
