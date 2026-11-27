"""CLAUDE_JUNIOR_ITEMS_d108d5db JI-10 (NJ-2): readiness item platform_mail_domain. Platform sending (send@mail.mbangai.com) is BLOCKED,
with plain reasons, unless the key is present (name only), the sender domain has SendGrid DKIM CNAMEs (s1/s2._domainkey -> *.sendgrid.net)
and SPF / return-path, the event-webhook public key is present and the owner approved platform sending. Never "ready" on missing data or a
DNS timeout; member_sender refuses to send while it is BLOCKED (fail-closed). No real DNS in tests (readiness.DNS is mocked)."""
import json
import pytest
from operator_ai import readiness, member_sender as MS, launch_readiness, db, settings

KEY = "SG.super-secret-value-123456"
GOOD = {("s1._domainkey.mail.mbangai.com", "CNAME"): ["s1.domainkey.u123.wl.sendgrid.net."],
        ("s2._domainkey.mail.mbangai.com", "CNAME"): ["s2.domainkey.u123.wl.sendgrid.net."],
        ("mail.mbangai.com", "CNAME"): ["u123.wl.sendgrid.net."]}


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.delenv("OPERATOR_PLATFORM_SENDER", raising=False)
    monkeypatch.setenv("OPERATOR_PLATFORM_SENDGRID_KEY", KEY)
    monkeypatch.setenv("SENDGRID_EVENT_PUBLIC_KEY", "pubkey")
    readiness._MAIL_CACHE.clear()
    with db.use(db.DB):
        db.init(); settings.put(MS.OWNER_FLAG, True, "test"); settings.put(MS.BOX_FLAG, True, "test")
    yield
    with db.use(db.DB):
        settings.put(MS.OWNER_FLAG, False, "test"); settings.put(MS.BOX_FLAG, False, "test")
    readiness._MAIL_CACHE.clear()


def _dns(table):
    def look(name, rtype, timeout=3.0):
        if table == "timeout": raise TimeoutError("dns timeout")
        return list(table.get((name, rtype), []))
    return look


def test_no_records_is_blocked_names_the_domain_and_sending_is_refused(monkeypatch):
    monkeypatch.setattr(readiness, "DNS", _dns({}))
    r = readiness.platform_mail_domain()
    assert r["status"] == "BLOCKED" and "mail.mbangai.com" in " ".join(r["reasons"])
    assert "Needs the owner: add SendGrid domain authentication for mail.mbangai.com in Cloudflare DNS (NJ-2)" in r["needs"]
    assert MS.off_reason()[0] == "domain_not_ready"
    assert MS.choose({"reply_to": "a@b.co", "reply_to_verified_at": 1, "postal_address": "1 Road"})["route"] is None


def test_records_but_no_key_is_blocked(monkeypatch):
    monkeypatch.setattr(readiness, "DNS", _dns(GOOD))
    monkeypatch.delenv("OPERATOR_PLATFORM_SENDGRID_KEY")
    r = readiness.platform_mail_domain()
    assert r["status"] == "BLOCKED" and any("OPERATOR_PLATFORM_SENDGRID_KEY" in x for x in r["reasons"])


def test_everything_present_is_ready(monkeypatch):
    monkeypatch.setattr(readiness, "DNS", _dns(GOOD))
    r = readiness.platform_mail_domain()
    assert r["status"] == "ready", r
    assert MS.off_reason() is None


def test_missing_event_key_or_owner_approval_is_blocked(monkeypatch):
    monkeypatch.setattr(readiness, "DNS", _dns(GOOD))
    monkeypatch.delenv("SENDGRID_EVENT_PUBLIC_KEY")
    assert readiness.platform_mail_domain(refresh=True)["status"] == "BLOCKED"
    monkeypatch.setenv("SENDGRID_EVENT_PUBLIC_KEY", "pubkey")
    with db.use(db.DB): settings.put(MS.OWNER_FLAG, False, "test")
    assert readiness.platform_mail_domain(refresh=True)["status"] == "BLOCKED"


def test_dns_timeout_is_blocked_not_ready(monkeypatch):
    monkeypatch.setattr(readiness, "DNS", _dns("timeout"))
    r = readiness.platform_mail_domain()
    assert r["status"] == "BLOCKED" and any("couldn't" in x.lower() or "timed out" in x.lower() for x in r["reasons"])


def test_secret_value_never_appears(monkeypatch):
    monkeypatch.setattr(readiness, "DNS", _dns({}))
    assert KEY not in json.dumps(readiness.platform_mail_domain())
    rep = launch_readiness.report()
    item = [i for i in rep["items"] if i["key"] == "platform_mail_domain"][0]
    assert item["ok"] is False and KEY not in json.dumps(rep)


def test_result_is_cached_for_an_hour(monkeypatch):
    calls = []
    def look(name, rtype, timeout=3.0): calls.append(name); return []
    monkeypatch.setattr(readiness, "DNS", look)
    readiness.platform_mail_domain(); n = len(calls); readiness.platform_mail_domain()
    assert len(calls) == n


def test_owner_approval_and_key_take_effect_without_waiting_for_the_dns_cache(monkeypatch):
    # Only DNS answers are cached for an hour; switching the owner approval or the key changes the status straight away.
    monkeypatch.setattr(readiness, "DNS", _dns(GOOD))
    assert readiness.platform_mail_domain()["status"] == "ready"
    with db.use(db.DB): settings.put(MS.OWNER_FLAG, False, "test")
    assert readiness.platform_mail_domain()["status"] == "BLOCKED"
    with db.use(db.DB): settings.put(MS.OWNER_FLAG, True, "test")
    assert readiness.platform_mail_domain()["status"] == "ready"
    monkeypatch.delenv("OPERATOR_PLATFORM_SENDGRID_KEY")
    assert readiness.platform_mail_domain()["status"] == "BLOCKED"
    calls = []
    monkeypatch.setattr(readiness, "DNS", lambda n, t, timeout=3.0: calls.append(n) or [])
    readiness.platform_mail_domain()
    assert calls == []   # DNS answered from the cache
