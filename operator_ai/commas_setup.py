"""Opt-in setup for MBang's own Commas webhook. No customer or checkout operations.

Only the deployment leader can register the fixed production endpoint. A durable
reservation precedes the one remote write, including when the reply is lost.
The local record is authenticated separately from the platform connection vault.
"""

import json
import os
from pathlib import Path
import re
import threading
import time
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import config, tenancy

ORIGIN = "https://mbangai.com"
ENDPOINT = ORIGIN + "/api/webhooks/commas"
_AAD = ("commas-webhook-v1|" + ENDPOINT).encode()
_LOCK = threading.Lock()
_started = False


def _path():
    # Platform only. Never select a tenant-controlled key or file here.
    return Path(config.DATA_DIR) / "secrets" / "commas-production.bin"


def _seal(value):
    nonce = os.urandom(12)
    key = _path().with_name("vault.key").read_bytes()
    return nonce + AESGCM(key).encrypt(nonce, json.dumps(value).encode(), _AAD)


def _open(blob):
    key = _path().with_name("vault.key").read_bytes()
    return json.loads(AESGCM(key).decrypt(blob[:12], blob[12:], _AAD))


def stored():
    """Do not accept a corrupt, partial or moved registration."""
    try:
        item = _open(_path().read_bytes())
        if (
            re.fullmatch(r"[0-9]{1,40}", item["id"])
            and isinstance(item["secret"], str)
            and len(item["secret"]) >= 16
        ):
            return item
    except Exception:
        pass
    return None


def _reserve():
    # Refuse to create anything unless the platform key and private
    # persistent directory are usable. An interrupted attempt needs review.
    path = _path()
    if path.exists() or path.with_suffix(".pending").exists():
        return False
    if not path.with_name("vault.key").is_file():
        from . import connections

        # Initialize only a brand new platform vault. Never regenerate a lost key.
        if (
            tenancy.current() is not None
            or path.parent != connections._dir()
            or connections.key_blocked()
        ):
            return False
        connections._key()
    if _open(_seal({"probe": True})) != {"probe": True}:
        return False
    try:
        fd = os.open(
            path.with_suffix(".pending"), os.O_WRONLY | os.O_EXCL | os.O_CREAT, 0o600
        )
    except FileExistsError:
        return False
    with os.fdopen(fd, "wb") as f:
        f.write(b"Registration attempted. Reconcile with Commas before retrying.\n")
        f.flush()
        os.fsync(f.fileno())
    return True


def _save(item):
    path = _path()
    blob = _seal(item)
    with os.fdopen(
        os.open(path, os.O_WRONLY | os.O_EXCL | os.O_CREAT, 0o600), "wb"
    ) as f:
        f.write(blob)
        f.flush()
        os.fsync(f.fileno())
    if stored() != item:
        raise ValueError("registration_unreadable")
    _path().with_suffix(".pending").unlink(missing_ok=True)


def _matches(hook):
    # Hold for review even if a previous URL has a query, trailing slash,
    # alternate scheme or a disabled subscription.
    url = urlsplit(hook["webhook_url"])
    return (
        url.hostname in ("mbangai.com", "www.mbangai.com")
        and url.path.rstrip("/").lower() == "/api/webhooks/commas"
    )


def _approved(sha):
    from . import commas_billing as billing

    return bool(
        tenancy.current() is None
        and re.fullmatch(r"[a-f0-9]{40}", sha)
        and sha
        == os.environ.get("RENDER_GIT_COMMIT")
        == os.environ.get("OPERATOR_COMMAS_SETUP_SHA")
        and billing.mode() == "production"
        and billing.origin() == ORIGIN
        and billing._env("COMMAS_API_KEY")
        and not billing._env("COMMAS_WEBHOOK_SECRET")
    )


def _register(sha):
    from . import commas_billing as billing, shutdown

    if not _approved(sha) or shutdown.requested():
        return "disabled"
    try:
        hooks = billing._api("GET", "webhook-subscriptions")
    except billing._MerchantError as exc:
        return "list_" + exc.reason
    if not isinstance(hooks, list) or any(
        not isinstance(h, dict) or not h.get("webhook_url") for h in hooks
    ):
        return "list_unverified"
    matches = [h for h in hooks if _matches(h)]
    if matches:
        if len(matches) == 1 and stored() and billing.connection_check()["ok"]:
            return "already_registered"
        return "existing_subscription"
    if shutdown.requested() or not _approved(sha):
        return "disabled"
    if not _reserve():
        return "storage_review_required"
    try:
        created = billing._api(
            "POST",
            "webhook-subscriptions",
            json={
                "webhook_url": ENDPOINT,
                "event_types": sorted(billing.REQUIRED_EVENTS),
            },
        )
    except billing._MerchantError as exc:
        # The reservation stays in place even if the provider timed out.
        return "create_" + exc.reason
    ident, secret = str(created.get("id", "")), created.get("secret_key")
    if (
        created.get("webhook_url") != ENDPOINT
        or not re.fullmatch(r"[0-9]{1,40}", ident)
        or not isinstance(secret, str)
        or len(secret) < 16
    ):
        return "creation_unconfirmed"
    _save({"id": ident, "secret": secret})
    if not billing.connection_check()["ok"]:
        return "registration_unverified"
    if shutdown.requested():
        return "registered"
    # Commas signs and delivers a flat, synthetic payment. It has no order
    # envelope. Verify our exact acknowledgement as well as its HTTP status.
    try:
        test = billing._api(
            "POST",
            "webhook-subscriptions/" + ident + "/test",
            json={"event_type": "payment.succeeded"},
        )
    except billing._MerchantError as exc:
        return "test_" + exc.reason
    response = test.get("response_body")
    if isinstance(response, str):
        try:
            response = json.loads(response)
        except ValueError:
            response = None
    if test.get("event_sent") is True and str(test.get("response_status")) == "200":
        if (
            isinstance(response, dict)
            and response.get("ok") is True
            and response.get("result") == "ignored"
        ):
            return "signed_test_verified"
        return "test_http_ok"
    return "test_unconfirmed"


def _run(sha):
    import requests
    from . import shutdown

    state = "not_live"
    try:
        # On a disk-backed rollout the app can start before public traffic moves.
        for _ in range(36):
            if shutdown.requested() or not _approved(sha):
                return
            try:
                reply = requests.get(
                    ORIGIN + "/health",
                    headers={"Cache-Control": "no-cache"},
                    timeout=5,
                    allow_redirects=False,
                )
                live = reply.status_code == 200 and reply.json().get("sha") == sha
            except Exception:
                live = False
            if live:
                state = _register(sha)
                break
            time.sleep(5)
    except Exception:
        # Neither provider payloads nor exception strings are safe diagnostics.
        state = "review_required" if not stored() else "test_unconfirmed"
    print(f"commas-setup release={sha[:12]} state={state}", flush=True)


def start():
    global _started
    sha = os.environ.get("OPERATOR_COMMAS_SETUP_SHA", "")
    if not sha or not _approved(sha):
        return
    with _LOCK:
        if not _started:
            _started = True
            threading.Thread(
                target=_run, args=(sha,), name="commas-setup", daemon=True
            ).start()
