"""An explicit 15 s, landscape, sound-on option. All spending stays in the creative worker."""

from . import (
    ai_ledger,
    credits,
    creatives,
    higgsfield_registry,
    media_approval,
    price_book,
)

PATH = "/bytedance/seedance-2.0/text-to-video"


def available():
    """No downgrade and no order if any part of the quote, entitlement or payload is missing."""
    try:
        if not price_book.flag("video_4k_enabled"):
            return False
        if credits._charged():
            # Public membership sits outside the legacy tiers. Honour explicit restrictions.
            plan = credits._wallet()["plan"]
            if plan != "membership" or plan in (
                price_book.current().get("plan_features") or {}
            ):
                if creatives.pick_video_profile("4k") != "4k":
                    return False
        model = "higgsfield:" + PATH
        quote = higgsfield_registry.quote(PATH, 15)
        if (
            quote["units"] != 15
            or quote["usd"] != 13.3605
            or quote["credits"] < 12500
            or (
                credits._charged()
                and credits.cost(quote["action"], quote["qty"]) != quote["credits"]
            )
        ):
            return False
        opts = {
            "duration": 15,
            "aspect_ratio": "16:9",
            "resolution": "4k",
            "sound": "on",
        }
        body = higgsfield_registry.adapt(PATH, "film", opts)
        if body != dict(
            prompt="film",
            duration=15,
            aspect_ratio="16:9",
            resolution="4k",
            generate_audio=True,
        ):
            return False
        with ai_ledger.binding(
            ad="price-check",
            quoted_model=model,
            quoted_usd=quote["usd"],
            quoted_credits=quote["credits"],
        ):
            row = media_approval.model_row(model, "video")
        return bool(row and quote["usd"] <= row["max_cost_usd"])
    except (KeyError, TypeError, ValueError, RuntimeError, OSError):
        return False


def review(quote, confirmed):
    """Only suggest packs for a real shortfall. A purchase never confirms a job."""
    from . import commas_billing

    cost = quote["credits"]
    result = {
        "kind": "video",
        "status": "needs_confirmation",
        "charged": 0,
        "credit_estimate": cost,
    }
    summary = "15 seconds · 4K widescreen · sound included. "
    if credits._charged():
        available = credits.balance()["available"]
        result["available_credits"] = available
        if available < cost:
            short = cost - available
            offers = [p for p in commas_billing.packs() if p["credits"] >= short]
            pack = min(offers, key=lambda p: (p["price"], p["credits"]), default=None)
            message = f"This film uses {cost:,.0f} credits. You need {short:,.2f} more. "
            if pack:
                message += f'A one-time pack of {pack["credits"]:,} credits costs ${pack["price"]:.2f}. '
                result["choice"] = {
                    "buy_url": "#/credits",
                    "label": "Review credit packs",
                }
            result.update(
                status="needs_credits",
                need_credits=short,
                message=summary + message + "No purchase or render has started.",
            )
            return result
        summary += f"Uses {cost:,.0f} credits. You’ll have {available - cost:,.2f} left. No extra payment. "
    else:
        summary += "This uses the studio budget. "
    if confirmed != cost:
        return {**result, "message": summary + "Only a delivered film uses credits."}
    return None
