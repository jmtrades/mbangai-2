"""The amount on Confirm comes from the same scene calculation as a directed render."""
import pytest
from fastapi import HTTPException

from operator_ai import ad_styles, api_mbang, creative_jobs, media_credits, tenancy


@pytest.mark.parametrize("style", list(ad_styles.STYLES))
@pytest.mark.parametrize("duration", [15, 31, 180])
def test_scene_quote_is_local_and_matches_job(style, duration, monkeypatch):
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    monkeypatch.setattr(creative_jobs, "start", lambda *a, **k: pytest.fail("estimate dispatched a render"))
    monkeypatch.setattr(media_credits, "gate", lambda *a: pytest.fail("estimate accessed the wallet balance"))
    monkeypatch.setattr(media_credits, "video_credits", lambda seconds, *a: 10 * seconds)
    monkeypatch.setattr(media_credits, "image_credits", lambda: 25)
    custom = "Cut from a ceramic bowl to a macro shot of the rim" if style == "custom" else ""
    body = dict(kind="video", style=style, seconds=duration, aspect="16:9", custom_style=custom)
    quote = api_mbang.creative_estimate(body, {"role": "owner"})
    board = ad_styles.storyboard(style, "DEMO Kiln Studio", duration, "16:9", custom)
    total = sum(max(5, int(round(s["seconds"]))) * 10 for s in board["scenes"])
    assert quote["credits"] == total + (25 if board["character"] else 0)
    assert quote["rerender_credits"] == 0


def test_price_rejects_wrong_role_or_invalid_settings(monkeypatch):
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    owner = {"role": "owner"}
    for seconds in (1, 301, 45.75, "15", None):
        with pytest.raises(HTTPException) as err:
            api_mbang.creative_estimate(dict(kind="video", style="custom", seconds=seconds), owner)
        assert err.value.status_code == 400
    with pytest.raises(HTTPException) as err:
        api_mbang.creative_estimate({}, {"role": "coach"})
    assert err.value.status_code == 403


def test_text_free_images_and_overlong_copy_are_checked_before_render(monkeypatch):
    from operator_ai import credits
    monkeypatch.setattr(credits, "require", lambda *a: None)
    monkeypatch.setattr(tenancy, "is_client", lambda: False)
    monkeypatch.setattr(creative_jobs.M, "configured", lambda: True)
    calls = []

    def capture(*args, **kwargs):
        calls.append(kwargs["direction"])
        return {"status": "captured"}

    monkeypatch.setattr(creative_jobs, "start", capture)
    owner = {"role": "owner", "username": "demo"}
    body = dict(kind="image", prompt="Watercolour of a kiln", direction={"text": False, "cta": "Book today", "hook": "Glaze lab"})
    assert api_mbang.creatives_generate(body, owner)["status"] == "captured"
    assert calls[0]["text"] is False and not calls[0]["cta"] and not calls[0]["hook"]
    for key, size in [("hook", 91), ("cta", 49)]:
        with pytest.raises(HTTPException) as err:
            api_mbang.creatives_generate({**body, "direction": {key: "x" * size}}, owner)
        assert err.value.status_code == 400
    assert len(calls) == 1
