"""Higgsfield's public USD schedule for the approved ad endpoints.
Never derive a quote from account balance, usage, a different tier or a discount.
"""

from decimal import Decimal, InvalidOperation
import time

import requests

BASE = "https://dash.higgsfield.ai/api/v2/pricing/models/"
PATH = "/kling-video/v3.0/std/text-to-video"
IMAGE_PATHS = {
    "/marketing-studio/image/flare": "marketing-studio/image/flare",
    "/marketing-studio/image/sunburst": "marketing-studio/image/sunburst",
}
VIDEO_PATHS = {
    PATH: "kling-3-0",
    "/kling-video/v3.0/4k/text-to-video": "kling-3-0",
    "/kling-video/v3.0/pro/text-to-video": "kling-3-0",
    "/kling-video/v3.0/std/image-to-video": "kling-3-0",
    "/kling-video/v3.0/pro/image-to-video": "kling-3-0",
    "/kling-video/v3.0/4k/image-to-video": "kling-3-0",
}


def _usd(raw):
    try:
        price = Decimal(str(raw))
    except (InvalidOperation, TypeError, ValueError):
        return None
    if not price.is_finite() or not 0 < price < 10:
        return None
    return price


def _option_ok(opt, unit):
    return (
        isinstance(opt, dict)
        and opt.get("currency") == "USD"
        and opt.get("unit") == unit
        and not opt.get("discount_percentage")
        and not opt.get("original_amount")
        and not opt.get("discount_expires_at")
        and not opt.get("discount_after_expiry_percentage")
    )


def match(page, path, body):
    if path != PATH or set(body) - {"prompt", "duration", "aspect_ratio", "sound"}:
        return None
    if (
        type(body.get("duration")) is not int
        or body["duration"] != 5
        or body.get("sound") not in ("on", "off")
        or body.get("aspect_ratio", "9:16") not in ("1:1", "9:16", "16:9")
    ):
        return None
    rows = [
        m
        for r in page["results"]
        if r["model_slug"] == "kling-3-0" and r.get("availability_state", "available") == "available"
        for m in r["modes"]
        if m.get("slug") == path[1:]
    ]
    if len(rows) != 1 or rows[0].get("availability_state") != "available":
        return None
    schema = rows[0]["duration_schema"]
    if not schema["minimum"] <= body["duration"] <= schema["maximum"]:
        return None
    choices = [
        opt
        for opt in rows[0]["pricing"]["options"]
        if opt.get("configuration")
        == {
            "resolution": None,
            "duration_seconds": 1,
            "batch_size": None,
            "sound": body["sound"],
        }
    ]
    if len(choices) != 1:
        return None
    opt = choices[0]
    if not _option_ok(opt, "second"):
        return None
    price = _usd(opt.get("amount"))
    if price is None:
        return None
    return price * body["duration"]


def match_image(page, path, body):
    slug = IMAGE_PATHS.get(path)
    if not slug or not isinstance(body, dict):
        return None
    if set(body) - {"prompt", "resolution", "aspect_ratio", "quality", "enhance_prompt"}:
        return None
    resolution = str(body.get("resolution") or "")
    quality = str(body.get("quality") or "")
    aspect = str(body.get("aspect_ratio") or "")
    if resolution not in ("1k", "2k", "4k") or quality not in ("low", "medium", "high", "xhigh", "max"):
        return None
    rows = [
        m
        for r in page.get("results") or []
        if r.get("model_slug") == "marketing-studio-image" and r.get("availability_state","available") == "available"
        for m in r.get("modes") or []
        if m.get("slug") == slug
    ]
    if len(rows) != 1 or rows[0].get("availability_state") != "available":
        return None
    # A catalog example for another quality or shape is not an estimate.
    # Prefer the specific aspect over the generic rate, require a single price.
    options = {}
    for opt in (rows[0].get("pricing") or {}).get("options") or []:
        cfg = opt.get("configuration") or {}
        if cfg.get("resolution") != resolution or cfg.get("quality") != quality:
            continue
        shape = cfg.get("aspect_ratio") or "auto"
        if shape not in (aspect, "auto") or cfg.get("batch_size") not in (None, 1):
            continue
        options.setdefault(shape, []).append(opt)
    matches = options.get(aspect, options.get("auto", []))
    if len(matches) != 1 or not _option_ok(matches[0], "image"):
        return None
    return _usd(matches[0].get("amount"))



def match_video(page, path, body):
    if path == PATH:
        return match(page, path, body)
    model = VIDEO_PATHS.get(path)
    if not model or not isinstance(body, dict):
        return None
    allowed = {"prompt", "duration", "aspect_ratio", "sound", "multi_shots"}
    if "image-to-video" in str(path):
        allowed.update({"image_url", "last_image_url"})
    if set(body) - allowed:
        return None
    duration = body.get("duration")
    if type(duration) is not int:
        return None
    rows = [
        m
        for r in page.get("results") or []
        if r.get("model_slug") == model
        for m in r.get("modes") or []
        if m.get("slug") == path[1:]
    ]
    if len(rows) != 1 or rows[0].get("availability_state") != "available":
        return None
    schema = rows[0].get("duration_schema") or {}
    if not schema.get("minimum") <= duration <= schema.get("maximum"):
        return None
    sound = body.get("sound") if body.get("sound") in ("on", "off") else None
    choices = []
    for opt in (rows[0].get("pricing") or {}).get("options") or []:
        if not _option_ok(opt, "second"):
            continue
        cfg = opt.get("configuration") or {}
        if sound and cfg.get("sound") not in (None, sound):
            continue
        amount = _usd(opt.get("amount"))
        if amount is not None:
            choices.append(amount)
    if not choices:
        return None
    return max(choices) * duration


def live(path, body):
    try:
        return _read(path, body)
    except (
        requests.RequestException,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        ArithmeticError,
    ):
        return None


def _read(path, body):
    matcher = match if path == PATH else match_image if path in IMAGE_PATHS else match_video if path in VIDEO_PATHS else None
    if matcher is None:
        return None
    deadline = time.monotonic() + 12
    for n in range(1, 9):
        left = deadline - time.monotonic()
        if left < 1:
            return None
        # Fixed host. Never follow a pagination URL with service credentials.
        r = requests.get(
            BASE if n == 1 else BASE + "?page=" + str(n),
            timeout=(left / 4, left * 0.75),
            allow_redirects=False,
        )
        if r.status_code != 200 or time.monotonic() >= deadline:
            return None
        page = r.json()
        price = matcher(page, path, body)
        if price is not None:
            return price
        if not page.get("next"):
            break
    return None
