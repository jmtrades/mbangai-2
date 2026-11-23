"""F-1 (MASTER_FINAL, launch blocker): nothing in the sign-up email could be tapped. link_for() fell back to a relative "/?token=..." when
the request base was not https (Render terminates TLS, so the app sees http), and the fallback line was a <span>, not a link.
Every platform mail link is now absolute https on the canonical host, or the send is refused with the honest MAIL_OFF answer."""
import random
from html.parser import HTMLParser
from urllib.parse import urlsplit

import pytest
from starlette.requests import Request

from operator_ai import config, signup_mail as SM

CANON = "https://mbangai.com"


def _req(scheme="http", host="mbangai.com", xfp=None, xfh=None):
    h = [(b"host", host.encode())]
    if xfp: h.append((b"x-forwarded-proto", xfp.encode()))
    if xfh: h.append((b"x-forwarded-host", xfh.encode()))
    return Request({"type": "http", "method": "POST", "path": "/api/signup/start", "scheme": scheme, "server": (host, 443 if scheme == "https" else 80),
                    "headers": h, "query_string": b""})


@pytest.fixture
def prod(monkeypatch):
    SM.set_provider(None)
    monkeypatch.setenv("OPERATOR_ENV", "production")
    for k in ("OPERATOR_PUBLIC_URL", "OPERATOR_TRUST_PROXY", "OPERATOR_ALLOWED_HOSTS"): monkeypatch.delenv(k, raising=False)
    return monkeypatch


def _sent(monkeypatch):
    """Configure the real (default) provider path and capture what would go on the wire, without any network."""
    monkeypatch.setenv("OPERATOR_SIGNUP_MAIL", "provider"); monkeypatch.setenv("OPERATOR_SIGNUP_MAIL_PROVIDER", "sendgrid")
    monkeypatch.setenv("OPERATOR_SIGNUP_MAIL_SENDGRID_KEY", "SG.DEMO-KEY"); monkeypatch.setenv("OPERATOR_SIGNUP_MAIL_FROM", "accounts@example.invalid")
    monkeypatch.setattr(SM, "suppressed", lambda email: None)
    got = []
    monkeypatch.setattr(SM, "_send_sendgrid", lambda to, msg: got.append(msg) or {"provider": "sendgrid", "accepted": True, "delivered": False, "message_id": "m1"})
    return got


class _A(HTMLParser):
    def __init__(self):
        super().__init__(); self.hrefs, self.tags, self.attrs = [], [], []
    def handle_starttag(self, tag, attrs):
        self.tags.append(tag); self.attrs += [(k or "", v or "") for k, v in attrs]
        if tag == "a": self.hrefs.append(dict(attrs).get("href"))


def test_F1_signup_link_absolute_https(prod):
    link = SM.link_for("signup", "SU-tok123", _req("http"))
    assert link.startswith(CANON + "/?token=SU-tok123"), link
    assert urlsplit(link).hostname == "mbangai.com"
    assert SM.signin_link(_req("http")) == CANON + "/#/signin"


def test_F1_html_has_real_anchor(prod):
    link = SM.link_for("signup", "SU-tok123", _req("http"))
    for kind in ("signup", "reset", "exists"):
        p = _A(); p.feed(SM.compose(kind, link)["html"])
        assert len(p.hrefs) == 2 and p.hrefs[0] == p.hrefs[1] == link, (kind, p.hrefs)
        assert not {"script", "form", "button"} & set(p.tags)
        assert not any(k.startswith("on") for k, _ in p.attrs) and not any("javascript:" in v.lower() for _, v in p.attrs)
        assert "&amp;amp;" not in SM.compose(kind, link)["html"]


def test_F1_text_part_has_bare_url(prod):
    link = SM.link_for("reset", "SU-tok999", _req("http"))
    for kind in ("signup", "reset", "exists"):
        lines = SM.compose(kind, link)["text"].split("\n")
        assert link in lines and len(link) < 998


def test_F1_tracking_off(prod, monkeypatch):
    import httpx, smtplib
    from operator_ai.live import net
    monkeypatch.setenv("OPERATOR_SIGNUP_MAIL", "provider"); monkeypatch.setenv("OPERATOR_SIGNUP_MAIL_FROM", "accounts@example.invalid")
    monkeypatch.setattr(SM, "suppressed", lambda email: None)
    monkeypatch.setenv("OPERATOR_SIGNUP_MAIL_PROVIDER", "sendgrid"); monkeypatch.setenv("OPERATOR_SIGNUP_MAIL_SENDGRID_KEY", "SG.DEMO-KEY")
    seen = []
    net.set_transport(httpx.MockTransport(lambda r: seen.append(r) or httpx.Response(202, headers={"x-message-id": "m"})))
    try:
        link = SM.link_for("signup", "SU-tok1", _req("http"))
        SM.send("signup", "qa.test@example.invalid", link)
    finally: net.set_transport(None)
    import json
    body = json.loads(seen[0].content)
    t = body["tracking_settings"]
    assert t["click_tracking"]["enable"] is False and t["click_tracking"]["enable_text"] is False and t["open_tracking"]["enable"] is False
    assert [c["type"] for c in body["content"]] == ["text/plain", "text/html"]
    assert link in body["content"][0]["value"] and f'href="{link}"' in body["content"][1]["value"]
    # SMTP: multipart/alternative, text first, no tracking pixels or rewritten links
    monkeypatch.setenv("OPERATOR_SIGNUP_MAIL_PROVIDER", "smtp"); monkeypatch.setenv("OPERATOR_SIGNUP_MAIL_SMTP_HOST", "smtp.example.invalid")
    msgs = []
    class FakeSMTP:
        def __init__(self, *a, **k): pass
        def starttls(self, **k): pass
        def login(self, *a): pass
        def send_message(self, m): msgs.append(m); return {}
        def quit(self): pass
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    SM.send("signup", "qa.test@example.invalid", link)
    m = msgs[0]
    assert m.get_content_type() == "multipart/alternative"
    parts = [p.get_content_type() for p in m.iter_parts()]
    assert parts == ["text/plain", "text/html"]
    html = [p for p in m.iter_parts()][1].get_content()
    assert "<img" not in html and html.count(f'href="{link}"') == 2


def test_F1_no_relative_link_ever(monkeypatch):
    """10,000 seeded combinations of production flag, request scheme, proxy headers, trust-proxy, env base and mail kind: every link that
    reaches the provider is absolute https on the canonical host, or the send is refused (NotConfigured -> MAIL_OFF)."""
    SM.set_provider(None)
    got = _sent(monkeypatch)
    rnd = random.Random(20261123)
    envs = [None, "http://mbangai.com", "https://mbangai.com", "https://evil.example", "https://mbangai.com/", ""]
    sent = refused = 0
    for i in range(10_000):
        prod_ = rnd.random() < 0.6
        monkeypatch.setenv("OPERATOR_ENV", "production" if prod_ else "development")
        monkeypatch.setenv("OPERATOR_COOKIE_SECURE", "0")
        e = rnd.choice(envs)
        if e is None: monkeypatch.delenv("OPERATOR_PUBLIC_URL", raising=False)
        else: monkeypatch.setenv("OPERATOR_PUBLIC_URL", e)
        monkeypatch.setenv("OPERATOR_TRUST_PROXY", rnd.choice(["0", "1"]))
        req = rnd.choice([None, _req(rnd.choice(["http", "https"]), rnd.choice(["mbangai.com", "127.0.0.1", "evil.example", "mbang-ai.onrender.com"]),
                                     rnd.choice([None, "https", "http"]), rnd.choice([None, "evil.example", "mbangai.com"]))])
        kind = rnd.choice(["signup", "reset", "exists"])
        link = SM.signin_link(req) if kind == "exists" else SM.link_for(kind, f"SU-t{i}", req)
        n = len(got)
        try:
            SM.send(kind, "qa.test@example.invalid", link)
        except SM.NotConfigured:
            refused += 1; assert len(got) == n; continue
        sent += 1
        m = got[-1]
        p = _A(); p.feed(m["html"])
        for href in p.hrefs + [ln for ln in m["text"].split("\n") if "://" in ln or ln.startswith("/")]:
            u = urlsplit(href)
            assert u.scheme == "https" and u.hostname, (i, href)
            if prod_: assert u.hostname == "mbangai.com", (i, href, e)
    assert sent > 3000 and refused > 0, (sent, refused)


def test_F1_all_mail_kinds(prod):
    """signup, reset and exists (sign-in link) all carry absolute https links; the member-sender unsubscribe link too. (No team-invite or
    join-code email exists in code: invites and join codes are shown in-app, never mailed.)"""
    req = _req("http")
    for kind in ("signup", "reset"):
        assert SM.link_for(kind, "SU-x", req).startswith(CANON + "/?token=")
    assert SM.signin_link(req).startswith(CANON + "/")
    from operator_ai import member_sender
    prod.setattr(member_sender, "unsub_token", lambda email: "T" * 24)
    assert member_sender.unsub_url("qa.test@example.invalid").startswith(CANON + "/api/public/unsubscribe?t=")


def test_F1_refused_not_claimed(prod, monkeypatch):
    """Outside production with no https base, a real provider send is refused (NotConfigured), never sent with a relative link."""
    got = _sent(monkeypatch)
    monkeypatch.setenv("OPERATOR_ENV", "development")
    link = SM.link_for("signup", "SU-x", _req("http", "127.0.0.1"))
    assert not link.startswith("http")
    with pytest.raises(SM.NotConfigured): SM.send("signup", "qa.test@example.invalid", link)
    assert got == []


def test_F1_owner_health_line_names_host_only(prod):
    from operator_ai import launch_readiness
    st = SM.link_base_status()
    assert st == {"absolute_https": True, "host": "mbangai.com"}
    i = {x["key"]: x for x in launch_readiness.report()["items"]}["signup_link_base"]
    assert i["ok"] is True and "mbangai.com" in i["detail"] and "token" not in i["detail"].lower()
    assert config.CANONICAL_PUBLIC_URL == CANON
