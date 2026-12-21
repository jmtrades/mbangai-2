"""Higgsfield's public USD schedule for the approved ad endpoints.
Never derive a quote from account balance, usage, a different tier or a discount.
"""

from decimal import Decimal, InvalidOperation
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
    )


def match(page, path, body):
    """An integer count of seconds at one unambiguous published USD rate."""
    if not isinstance(page, dict) or not isinstance(body, dict) or path != PATH:
        return None
    if set(body) - {"prompt", "duration", "aspect_ratio", "sound", "multi_shots"}:
        return None
    duration = body.get("duration")
    if (type(duration) is not int or not 3 <= duration <= 15
            or body.get("multi_shots", False) is not False
            or body.get("aspect_ratio", "16:9") not in ("16:9", "9:16", "1:1")
            or body.get("sound") not in ("on", "off")):
        return None
    try:
        return _standard_rate(page, path, body["sound"], duration)
    except (AttributeError, TypeError, KeyError, ArithmeticError):
        return None


def _standard_rate(page, path, sound, duration):
    rows = [
        m
        for r in page["results"]
        if r["model_slug"] == "kling-3-0"
        for m in r["modes"]
        if m.get("slug") == path[1:]
    ]
    if len(rows) != 1 or rows[0].get("availability_state") != "available":
        return None
    schema = rows[0]["duration_schema"]
    low, high = schema["minimum"], schema["maximum"]
    if type(low) is not int or type(high) is not int or not low <= duration <= high:
        return None
    rates = {}
    for opt in rows[0]["pricing"]["options"]:
        cfg = opt["configuration"]
        flag = cfg.get("sound")
        if (flag not in ("on", "off") or flag in rates
                or type(cfg.get("duration_seconds")) is not int
                or cfg != {"resolution": None, "duration_seconds": 1, "batch_size": None, "sound": flag}
                or not _option_ok(opt, "second")):
            return None
        rate = _usd(opt.get("amount"))
        if rate is None:
            return None
        rates[flag] = rate
    # The release smoke historically accepts a single five-second price. Require
    # the complete sound-on/off schedule before extrapolating beyond that sample.
    if sound not in rates or (duration != 5 and len(rates) != 2):
        return None
    return rates[sound] * duration


def match_image(page, path, body, *, exact=False):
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
        if r.get("model_slug") == "marketing-studio-image"
        for m in r.get("modes") or []
        if m.get("slug") == slug
    ]
    if len(rows) != 1 or rows[0].get("availability_state") != "available":
        return None
    priced = []
    for opt in (rows[0].get("pricing") or {}).get("options") or []:
        if not _option_ok(opt, "image"):
            continue
        cfg = opt.get("configuration") or {}
        if str(cfg.get("resolution") or "") != resolution:
            continue
        if exact and {k: v for k, v in cfg.items() if v is not None} != {
                "resolution": resolution, "quality": quality, "aspect_ratio": aspect}:
            continue
        amount = _usd(opt.get("amount"))
        if amount is None:
            continue
        priced.append((str(cfg.get("quality") or ""), str(cfg.get("aspect_ratio") or ""), amount))
    if not priced:
        return None
    if exact:
        choices = [price for q, a, price in priced if q == quality and a == aspect and aspect]
        return choices[0] if len(choices) == 1 else None
    quality_hits = [row for row in priced if row[0] == quality]
    pool = quality_hits or priced
    if aspect:
        aspect_hits = [row for row in pool if row[1] in (aspect, "auto", "")]
        if aspect_hits:
            pool = aspect_hits
    return max(row[2] for row in pool)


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


def live(path, body, *, exact_image=False):
    try:
        return _read(path, body, exact_image=exact_image)
    except (
        requests.RequestException,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        ArithmeticError,
    ):
        return None


def _read(path, body, *, exact_image=False):
    matcher = match if path == PATH else match_image if path in IMAGE_PATHS else match_video if path in VIDEO_PATHS else None
    if matcher is None:
        return None
    for n in range(1, 9):
        # Fixed host. Never follow a pagination URL with service credentials.
        r = requests.get(
            BASE if n == 1 else BASE + "?page=" + str(n),
            timeout=(3, 9),
            allow_redirects=False,
        )
        if r.status_code != 200:
            return None
        page = r.json()
        price = (match_image(page, path, body, exact=True) if exact_image and path in IMAGE_PATHS
                 else matcher(page, path, body))
        if price is not None:
            return price
        if not page.get("next"):
            break
    return None
