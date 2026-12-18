"""Higgsfield's public USD schedule for the one approved Kling Standard profile.
Never derive a quote from account balance, usage, a different tier or a discount.
"""

from decimal import Decimal, InvalidOperation
import requests

BASE = "https://dash.higgsfield.ai/api/v2/pricing/models/"
PATH = "/kling-video/v3.0/std/text-to-video"


def match(page, path, body):
    if path != PATH or set(body) - {"prompt", "duration", "aspect_ratio", "sound"}:
        return None
    if (
        type(body.get("duration")) is not int
        or body["duration"] != 5
        or body.get("sound") not in ("on", "off")
    ):
        return None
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
    if (
        opt.get("currency") != "USD"
        or opt.get("unit") != "second"
        or opt.get("discount_percentage")
        or opt.get("original_amount")
    ):
        return None
    try:
        price = Decimal(str(opt["amount"]))
    except (InvalidOperation, KeyError):
        return None
    if not price.is_finite() or not 0 < price < 10:
        return None
    return price * body["duration"]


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
    if path != PATH:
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
        price = match(page, path, body)
        if price is not None:
            return price
        if not page.get("next"):
            break
    return None
