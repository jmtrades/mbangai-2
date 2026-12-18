"""Single-use release verification. No member data, contact, card or customer transaction.
Only an explicitly selected production revision can run the fixed checks.
"""

import hashlib
import hmac
import json
import os
import re
import secrets
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit
from decimal import Decimal
import requests

from . import commas_billing as billing, config, shutdown, tenancy

ORIGIN = "https://mbangai.com"


def authorized(sha):
    return bool(
        tenancy.current() is None
        and re.fullmatch("[0-9a-f]{40}", sha)
        and sha
        == os.getenv("RENDER_GIT_COMMIT")
        == os.getenv("OPERATOR_LAUNCH_CHECK_SHA")
        and billing.origin() == ORIGIN
        and not shutdown.requested()
    )


def emit(sha, name, value):
    if not re.fullmatch("[a-z0-9_.-]{1,110}", str(value)):
        value = "unknown"
    print(f"launch-proof release={sha[:12]} {name}={value}", flush=True)


def once(sha, name):
    d = Path(config.DATA_DIR) / "release-checks"
    d.mkdir(exist_ok=True, mode=0o700)
    try:
        with (d / (sha + "-" + name)).open("x") as f:
            f.write("reserved\n")
            f.flush()
            os.fsync(f.fileno())
    except FileExistsError:
        return False
    return True


def checkout(sku):
    """Use a random, unpublished session. Remove only our exact, freshly issued link."""
    if (
        not billing.ready()
        or billing.mode() != "production"
        or not billing.connection_check()["ok"]
    ):
        return "not_ready"
    ref = secrets.token_hex(16)
    item = billing.catalog()[sku]
    body = billing.session_body(item, ref)
    body["product"]["title"] = "DEMO MBang AI checkout verification " + ref[:8]
    body["expiration_date"] = time.strftime(
        "%Y-%m-%d", time.gmtime(time.time() + 2 * 86400)
    )
    result = billing._api("POST", "checkout-sessions", json=body)
    code = billing.session_code(result)
    if not code:
        return "invalid_item"
    path = "checkout-sessions/" + code
    sale = billing._api("GET", path)
    if ((sale.get("metadata") or {}).get("mbang_order") != ref
            or ("id" in sale and billing.session_code(sale) != code)):
        return "reference_unconfirmed"
    verdict = "price_mismatch"
    try:
        if billing.session_issue(result):
            result = billing.confirm_session(result, ref, body)
            if billing.session_issue(result):
                return billing.session_issue(result)
        if (
            sale.get("type") == "subscription"
            and str(sale.get("amount_cents")) == str(item["cents"])
            and str((sale.get("subscription") or {}).get("frequency_days"))
            == str(item["units"])
        ):
            tx = billing._api("GET", path + "/transactions", params={"per_page": 100})
            subs = billing._api("GET", path + "/subscriptions")
            verdict = (
                "verified"
                if tx.get("transactions") == [] and subs.get("subscriptions") == []
                else "lists_unconfirmed"
            )
    finally:
        billing._api("DELETE", path)
    return verdict


def ingress():
    """Verify our public route and signer, separately from the merchant's delivery.
    A flat diagnostic payload has no payment, account, item or event identity.
    """
    if not billing.ready() or billing.mode() != "production":
        return "not_ready"
    secret = billing._signer().get("secret")
    if not secret:
        return "no_signer"
    raw = json.dumps({"mbang_diagnostic": secrets.token_hex(16)}).encode()
    sig = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    r = requests.post(
        ORIGIN + "/api/webhooks/commas",
        headers={"Content-Type": "application/json", "X-Webhook-Signature": sig},
        data=raw,
        allow_redirects=False,
        timeout=(4, 10),
    )
    if r.status_code != 200:
        return "http_" + str(r.status_code)
    return (
        "self_signed_ignored"
        if r.json() == {"ok": True, "result": "ignored"}
        else "unconfirmed"
    )


def webhook():
    if (
        not billing.ready()
        or billing.mode() != "production"
        or not billing.connection_check()["ok"]
    ):
        return "not_ready"
    ident = billing._signer().get("id", "")
    if not re.fullmatch(r"[0-9]{1,40}", ident):
        return "no_subscription"
    test = billing._api(
        "POST",
        "webhook-subscriptions/" + ident + "/test",
        json={"event_type": "payment.succeeded"},
    )
    reply = test.get("response_body")
    if isinstance(reply, str):
        try:
            reply = json.loads(reply)
        except ValueError:
            return "body_unverified"
    if (
        test.get("event_sent") is True
        and str(test.get("response_status")) == "200"
        and reply == {"ok": True, "result": "ignored"}
    ):
        return "signed_test_verified"
    return "unconfirmed"


def quote(sha, kind, path, body):
    from . import higgsfield as hf, media_providers as mp

    r = hf._http(
        "POST",
        mp.API + "/estimate" + path,
        headers=mp._hdr({"Accept": "application/json"}),
        json=body,
        timeout=16,
        allow_redirects=False,
    )
    if r.status_code != 200:
        return "http_" + str(r.status_code), None
    data = r.json()
    try:
        usd = hf._price_usd(data)
        return "account", usd
    except ValueError as exc:
        # Emit only conventional field names/types. Never print provider content.
        known = (
            "data",
            "amount",
            "value",
            "price",
            "usd",
            "cost",
            "currency",
            "credits",
            "estimate",
            "estimated_cost",
            "total",
            "total_usd",
            "cost_in_usd",
            "estimated_price",
            "result",
            "USD",
        )
        fields = "_".join(
            k.lower() for k in known if isinstance(data, dict) and k in data
        )
        emit(
            sha,
            kind + "_format",
            type(data).__name__.lower() + "_" + (fields or "unrecognised"),
        )
        if str(exc) != "missing_price" or not isinstance(data, dict) or not data:
            return "invalid", None
        return "missing_price", None


def video_price(sha, path, body):
    from . import higgsfield_tariff as tariff

    who, usd = quote(sha, "video", path, body)
    if who == "missing_price" and path == tariff.PATH:
        usd = tariff.live(path, body)
        if usd is not None:
            who = "catalog"
    emit(sha, "video_price", who if usd is None else f"{who}_usd_{usd:.6f}")
    return usd


def check_file(url):
    """Check the actual bytes. Never forward the API credential to a media CDN."""
    from ipaddress import ip_address
    import socket

    target = urlsplit(url)
    if (
        target.scheme != "https"
        or not target.hostname
        or target.username
        or target.password
        or target.port not in (None, 443)
    ):
        return "unsafe_url"
    if any(
        not ip_address(x[4][0]).is_global
        for x in socket.getaddrinfo(target.hostname, 443)
    ):
        return "unsafe_host"
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "check.mp4"
        with (
            requests.get(
                url, stream=True, timeout=(6, 35), allow_redirects=False
            ) as resp,
            path.open("wb") as f,
        ):
            if resp.status_code != 200:
                return "download_" + str(resp.status_code)
            for chunk in resp.iter_content(65536):
                if f.tell() + len(chunk) > 50 * 1024 * 1024:
                    return "too_large"
                f.write(chunk)
        out = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-f",
                "mov",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=width,height,duration",
                "-of",
                "json",
                str(path),
            ],
            capture_output=True,
            timeout=12,
            check=True,
        )
        track = json.loads(out.stdout)["streams"][0]
        w, h = track["width"], track["height"]
        if not (0 < w < h and 4.5 <= float(track["duration"]) <= 5.6):
            return "unexpected_format"
        frames = subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-xerror",
                "-protocol_whitelist",
                "file",
                "-f",
                "mov",
                "-i",
                str(path),
                "-an",
                "-vf",
                "fps=2,scale=36:64,format=gray",
                "-f",
                "rawvideo",
                "-",
            ],
            capture_output=True,
            timeout=35,
            check=True,
        ).stdout
        if (
            len(frames) < 8 * 2304
            or len(set(frames[i : i + 2304] for i in range(0, len(frames), 2304))) < 4
        ):
            return "insufficient_motion"
        return f"decoded_{w}x{h}_{len(frames)//2304}_samples"


def video(sha):
    from . import (
        higgsfield as hf,
        media_providers as mp,
        media_approval as ma,
        higgsfield_tariff as tariff,
    )

    if not hf.enabled():
        return "disabled"
    sample = hf._sample_request("video")
    if not sample:
        return "unconfigured"
    path, body = sample
    if (
        path != tariff.PATH
        or body.get("duration") != 5
        or body.get("sound") != "off"
        or body.get("aspect_ratio") != "9:16"
    ):
        return "profile_changed"
    price = video_price(sha, path, body)
    if price is None or not 0 < price <= Decimal("0.357"):
        return "price_held"
    locked = {**ma.params("video"), "aspect_ratio": "9:16"}
    if mp.body_for("video", locked, body["prompt"]) != (path, body) or not authorized(
        sha
    ):
        return "stopped"
    # Existing owner ledger, approval and daily spend limits apply. One job for this SHA.
    key = hashlib.sha256(("release-proof-" + sha).encode()).hexdigest()
    job = mp.submit(
        "video", locked, body["prompt"], key, member="owner", purpose="video"
    )
    ok = False
    try:
        for _ in range(65):
            if shutdown.wait(6):
                return "interrupted"
            status = mp.status(job["request_id"])
            if status.get("request_id") != job["request_id"]:
                return "wrong_job"
            if status.get("status") not in mp.TERMINAL:
                continue
            if status["status"] != "completed":
                return status["status"]
            url = mp.output_url(status, "video")
            if not url:
                return "missing_output"
            verdict = check_file(url)
            ok = verdict.startswith("decoded_")
            return verdict
        return "pending"
    finally:
        mp.finish_job(job, ok)


def image_price(sha):
    from . import higgsfield as hf

    if not hf.enabled():
        return "disabled"
    sample = hf._sample_request("image")
    if not sample:
        return "unconfigured"
    who, price = quote(sha, "image", *sample)
    return who if price is None else f"{who}_usd_{price:.6f}"


def voice_roundtrip():
    from . import voice

    audio, mime = voice.tts(
        "Welcome back. We saved your place in the webinar. Would you like to rejoin?"
    )
    result = voice.stt(audio, mime)
    words = result["text"].lower()
    return (
        "roundtrip_verified"
        if "webinar" in words and "place" in words
        else "words_unverified"
    )


def run(sha):
    from . import db, voice, ai_ledger, media_providers

    for _ in range(72):
        if not authorized(sha):
            return
        try:
            r = requests.get(ORIGIN + "/health", timeout=5, allow_redirects=False)
            if r.status_code == 200 and r.json().get("sha") == sha:
                break
        except Exception:
            pass
        if shutdown.wait(5):
            return
    else:
        return
    with db.use(db.DB):
        for name, fn in (
            ("ingress", ingress),
            ("webhook", webhook),
            ("monthly", lambda: checkout("monthly")),
            ("yearly", lambda: checkout("yearly")),
            ("image_price", lambda: image_price(sha)),
            ("speech", voice_roundtrip),
            ("video", lambda: video(sha)),
        ):
            if not authorized(sha):
                return
            try:
                if not once(sha, name):
                    continue
                state = fn()
            except billing._MerchantError as exc:
                state = exc.reason
            except voice.VoiceError as exc:
                state = (
                    "pricing_held"
                    if "pricing" in str(exc).lower()
                    else "voice_unavailable"
                )
            except (media_providers.SpendBlocked, ai_ledger.LedgerHeld) as exc:
                state = "held_" + str(getattr(exc, "code", "spend"))
            except Exception as exc:
                state = type(exc).__name__.lower()
            emit(sha, name, state)
        emit(sha, "finished", "yes")


def start():
    sha = os.getenv("RENDER_GIT_COMMIT", "")
    if not authorized(sha):
        return False
    threading.Thread(
        target=run, args=(sha,), name="launch-verification", daemon=True
    ).start()
    return True
