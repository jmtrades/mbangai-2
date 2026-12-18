"""Commas registration, authenticated synthetic delivery and restart safety."""

import hashlib
import hmac
import json
import secrets
from types import SimpleNamespace

import pytest
import requests
from fastapi.testclient import TestClient

from operator_ai import commas_billing as C, commas_setup as S, shutdown, tenancy
from tests.test_api_exec import app  # noqa: F401

SHA = "b" * 40


@pytest.fixture
def platform(monkeypatch, tmp_path):
    path = tmp_path / "secrets" / "commas-production.bin"
    path.parent.mkdir()
    path.with_name("vault.key").write_bytes(secrets.token_bytes(32))
    monkeypatch.setattr(S, "_path", lambda: path)
    monkeypatch.setattr(shutdown, "requested", lambda: False)
    for name in (
        "COMMAS_WEBHOOK_SECRET",
        "OPERATOR_COMMAS_WEBHOOK_SECRET",
        "OPERATOR_BACKUP_INCLUDE_VAULT_KEYS",
    ):
        monkeypatch.delenv(name, raising=False)
    for name, val in {
        "OPERATOR_COMMAS_MODE": "production",
        "OPERATOR_PUBLIC_URL": S.ORIGIN,
        "OPERATOR_COMMAS_API_KEY": secrets.token_hex(24),
        "OPERATOR_COMMAS_SETUP_SHA": SHA,
        "RENDER_GIT_COMMIT": SHA,
    }.items():
        monkeypatch.setenv(name, val)
    assert S._approved(SHA)
    return path


def test_register_and_deliver(app, platform, monkeypatch, capsys):
    from scripts.state_backup import collect

    client = TestClient(app)
    secret = secrets.token_hex(32)
    calls, hooks = [], []

    def provider(method, url, **kw):
        assert kw["allow_redirects"] is False
        assert kw["headers"]["x-api-key"] == C._env("COMMAS_API_KEY")
        base = C.BASES["production"] + "/public-api/webhook-subscriptions"
        calls.append((method, url))
        if (method, url) == ("GET", base):
            data = hooks
        elif (method, url) == ("POST", base):
            assert not hooks
            assert kw["json"] == {
                "webhook_url": S.ENDPOINT,
                "event_types": sorted(C.REQUIRED_EVENTS),
            }
            hooks.append(dict(kw["json"], id="123", is_active=True))
            data = dict(hooks[0], secret_key=secret)
        else:
            assert (method, url) == ("POST", base + "/123/test")
            assert kw["json"] == {"event_type": "payment.succeeded"}
            raw = json.dumps(
                {"payment_id": "fixture", "status": "succeeded", "amount": 297}
            ).encode()
            sig = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()

            def send(payload):
                return client.post(
                    "/api/webhooks/commas",
                    content=payload,
                    headers={"x-webhook-signature": sig},
                )

            assert send(raw + b" ").status_code == 401
            reply = send(raw)
            assert reply.status_code == 200
            assert reply.json() == {"ok": True, "result": "ignored"}
            data = {
                "event_sent": True,
                "response_status": reply.status_code,
                "response_body": reply.text,
            }
        return SimpleNamespace(
            status_code=200, json=lambda: {"status": "success", "data": data}
        )

    monkeypatch.setattr(
        C, "handle", lambda *_: pytest.fail("Synthetic payment reached ledger")
    )
    monkeypatch.setattr(requests, "request", provider)
    monkeypatch.setattr(
        requests,
        "get",
        lambda *a, **kw: SimpleNamespace(status_code=200, json=lambda: {"sha": SHA}),
    )
    S._run(SHA)
    output = capsys.readouterr().out
    assert "state=signed_test_verified" in output and secret not in output
    assert S.stored() == {"id": "123", "secret": secret}
    assert secret.encode() not in platform.read_bytes()
    assert platform.stat().st_mode & 0o077 == 0
    assert not platform.with_suffix(".pending").exists()
    assert [name for name, _, _ in collect(platform.parent.parent)] == [
        "secrets/commas-production.bin"
    ]
    assert S._register(SHA) == "already_registered"
    assert sum(method == "POST" for method, _ in calls) == 2
    hooks[0]["id"] = "456"
    assert not C.connection_check()["ok"]
    assert S._register(SHA) == "existing_subscription"
    monkeypatch.delenv("OPERATOR_COMMAS_SETUP_SHA")
    assert C.configured()
    signed = platform.read_bytes()
    platform.write_bytes(signed[:-1] + bytes([signed[-1] ^ 1]))
    assert S.stored() is None and not C.configured()
    platform.write_bytes(signed)
    monkeypatch.setenv("OPERATOR_COMMAS_MODE", "sandbox")
    assert not C._signer()
    manual = secrets.token_hex(24)
    monkeypatch.setenv("OPERATOR_COMMAS_WEBHOOK_SECRET", manual)
    assert C._signer() == {"secret": manual}


@pytest.mark.parametrize(
    "url",
    [
        S.ENDPOINT,
        S.ENDPOINT + "/",
        S.ENDPOINT + "?old=1",
        "http://www.mbangai.com/api/webhooks/commas",
    ],
)
def test_existing_webhook_is_preserved(platform, monkeypatch, url):
    def provider(method, path):
        assert method == "GET" and path == "webhook-subscriptions"
        return [{"webhook_url": url, "is_active": False}]

    monkeypatch.setattr(C, "_api", provider)
    assert S._register(SHA) == "existing_subscription"
    assert not platform.exists() and not platform.with_suffix(".pending").exists()


def test_missing_or_malformed_list_is_not_permission_to_duplicate(
    platform, monkeypatch
):
    for reply in [None, {}, [None], [{}]]:
        monkeypatch.setattr(C, "_api", lambda method, path, reply=reply: reply)
        assert S._register(SHA) == "list_unverified"
    assert not platform.with_suffix(".pending").exists()


def test_only_approved_production_can_write(platform, monkeypatch):
    monkeypatch.setattr(
        C, "_api", lambda *a, **kw: pytest.fail("Unexpected merchant call")
    )
    assert S._register("a" * 40) == "disabled"
    for key, value in (
        ("OPERATOR_COMMAS_SETUP_SHA", ""),
        ("OPERATOR_PUBLIC_URL", "https://qa.example.com"),
        ("OPERATOR_COMMAS_MODE", "sandbox"),
        ("OPERATOR_COMMAS_WEBHOOK_SECRET", secrets.token_hex(32)),
        ("RENDER_GIT_COMMIT", "123"),
    ):
        with monkeypatch.context() as m:
            m.setenv(key, value)
            assert S._register(SHA) == "disabled"
    monkeypatch.setattr(tenancy, "current", lambda: {"id": "client"})
    assert S._register(SHA) == "disabled"


def test_ambiguous_creation_never_retried(platform, monkeypatch):
    attempts = []

    def provider(method, url, **kw):
        if method == "GET":
            return SimpleNamespace(
                status_code=200, json=lambda: {"status": "success", "data": []}
            )
        attempts.append(method)
        raise requests.Timeout()

    monkeypatch.setattr(requests, "request", provider)
    assert S._register(SHA) == "create_provider_timeout"
    assert S._register(SHA) == "storage_review_required"
    assert attempts == ["POST"] and platform.with_suffix(".pending").exists()
    assert S.stored() is None


def test_missing_key_preserves_existing_vault(platform, monkeypatch):
    from operator_ai import connections

    platform.with_name("vault.key").unlink()
    platform.with_name("vault.bin").write_bytes(b"existing")
    monkeypatch.setattr(connections, "_dir", lambda: platform.parent)
    monkeypatch.setattr(C, "_api", lambda method, path: [])
    assert S._register(SHA) == "storage_review_required"
    assert not platform.with_name("vault.key").exists()
    platform.with_name("vault.bin").unlink()
    assert S._reserve()
    assert not S._reserve()
