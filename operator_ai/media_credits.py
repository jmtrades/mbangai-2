"""Unified workspace-credit prices for image ads, video ads, and scene edits.

Generation charges the member's existing credit balance. A caption, trim, or
music re-render costs no generation credits. Copy never names a renderer.
"""
from __future__ import annotations
import math

VIDEO_1080 = 100
VIDEO_4K = 450
IMAGE = 140
GENERATED = ("generated_video", "generated_image_to_video", "presenter_avatar")
FREE_SOURCES = ("member_real_face", "uploaded_clip", "uploaded_image")


def _cost(action, qty, fallback):
    try:
        from . import credits
        n = float(credits.cost(action, qty))
        if n > 0:
            return n
    except Exception:
        pass
    return float(fallback) * float(qty)


def image_credits():
    return _cost("image", 1, IMAGE)


def video_credits(seconds, resolution="1080p"):
    secs = max(1, int(round(float(seconds or 1))))
    if str(resolution) == "4k":
        return _cost("video_4k", secs, VIDEO_4K)
    return _cost("video_1080p", secs, VIDEO_1080)


def scene_credits(scene, resolution="1080p"):
    scene = scene or {}
    source = str(scene.get("source_type") or "generated_video")
    if source in FREE_SOURCES:
        return 0.0
    seconds = scene.get("duration_s") or scene.get("seconds") or 5
    # Generated clips are ordered at the quality-gate minimum.
    billed = max(5, int(round(float(seconds))))
    return video_credits(billed, resolution)


def estimate(kind="video", seconds=15, scenes=None, resolution="1080p", character=False):
    if kind == "image":
        total = image_credits()
    elif scenes:
        total = sum(scene_credits(scene, resolution) for scene in scenes)
        if character:
            total += image_credits()
    else:
        total = video_credits(seconds, resolution)
        if character:
            total += image_credits()
    return {
        "credits": round(float(total), 2),
        "unit": "credits",
        "rerender_credits": 0,
        "kind": kind,
    }


def balance_available():
    """Only an explicitly unmetered workspace can bypass the balance check."""
    from . import credits
    if not credits._charged():
        return None
    bal = credits.balance()
    return float(bal.get("available", bal.get("balance")))


def gate(need):
    """None when the workspace can pay. Otherwise a member-facing refusal."""
    try:
        need = float(need)
        if not math.isfinite(need) or need < 0:
            raise ValueError("Invalid price")
        if need == 0:
            return None
        have = balance_available()
        if have is not None and not math.isfinite(have):
            raise ValueError("Invalid balance")
    except Exception:
        return {"status": "failed", "reason": "wallet_unavailable", "charged": 0,
                "message": "We couldn't check the price and your MBang AI balance. Try again shortly. Nothing was charged."}
    if have is None or have + 1e-6 >= need:
        return None
    return {
        "status": "needs_credits",
        "charged": 0,
        "need_credits": need,
        "message": (
            f"This needs about {need:g} credits and you have {max(0.0, have):g}. "
            "Buy more credits to continue. Nothing was charged."
        ),
        "choice": {"buy_url": "#/credits", "preview": False, "label": "Buy more credits"},
    }


def member_charge(kind, params):
    """Credit hold for one member generation: image x 1, or video seconds."""
    from . import media_providers as M
    return M.job_action(kind, params or {})
