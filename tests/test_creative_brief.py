import json
from operator_ai import outline_angles as brief, creative_jobs
from tests.test_enterprise_operator import AD_SET


def test_render_inputs_keep_brand_across_normalisation():
    package = brief.package(
        AD_SET, {"business_name": "DEMO Unrelated Fitness", "offer": "Other programme"}
    )
    assert len({item["angle"] for item in package}) == 3
    assert len({item["headline"] for item in package}) == 3
    for item in package:
        copy = creative_jobs._copy_for({"copy": item["outline"]})
        assert copy["offer"] == "Peak Ledger Coaching"
        assert copy["eyebrow"] == copy["offer"]
        assert len(copy["bullets"]) == 3
        assert copy["headline"] == item["headline"]
        assert copy["hook_lines"][-1] == copy["cta"] == "Learn more"
        text = json.dumps(copy).lower()
        for fragment in (
            "other programme",
            "unrelated",
            "training",
            "demo",
            "one clear plan",
            "business owners",
            "support when you get stuck",
            "guessing what",
        ):
            assert fragment not in text
    assert "invoice" in package[0]["outline"]["sub"]


def test_outline_uses_workspace_method_or_product_context():
    other = brief.package(
        "Write ads",
        dict(
            business_name="DEMO Chorus Studio",
            offer="Learn harmony",
            mechanism="Hum the root;Sing a third;Record the chord",
        ),
    )
    assert other[1]["outline"]["bullets"] == [
        "Hum the root",
        "Sing a third",
        "Record the chord",
    ]
    sets = [
        brief.package("Create ads for DEMO " + title + ".", {})
        for title in ("Stride Fitness", "Briar Skincare", "Cedar Ceramics")
    ]
    assert len({i[0]["headline"] for i in sets}) == 3
    assert brief.package("Create ads for DEMO OpenAI Coaching.", {}) == []
    assert brief.package("Create ads", {}) == []


def test_chat_and_delayed_confirmation_use_same_named_campaign(monkeypatch):
    from operator_ai import agent

    profile = {
        "business_name": "DEMO Unrelated Fitness",
        "mechanism": "an old offer detail",
        "avatar": "Unrelated Persona",
    }
    monkeypatch.setattr(agent.member_context, "profile", lambda u: profile)
    monkeypatch.setattr(
        agent.mbang, "deliverable", lambda did: {"request": AD_SET, "meta": {}}
    )
    monkeypatch.setattr(agent, "_hf_route", lambda u: (False, False, "needs_key"))
    monkeypatch.setattr(agent, "_render_credits", lambda: 0)
    captured = []

    def capture(user, kind, aspect, prompt, cp, ask):
        captured.append((kind, cp, prompt))
        return {"kind": kind, "source": "inhouse", "status": "done"}

    monkeypatch.setattr(agent, "_start_ad_creative", capture)
    for source in ("", AD_SET):
        turn = agent._Headless()
        turn.user_text = source
        assert (
            agent._render_ad_set(
                turn, "s1", "DEMO", {"username": "demo"}, confirmed=True
            )
            == 4
        )
        assert (
            "3 images" in turn.render_summary and "1 motion ad" in turn.render_summary
        )
    assert captured[:4] == captured[4:]
    assert "Unrelated" not in str(captured) and "an old offer detail" not in str(
        captured
    )
    assert all("Peak Ledger Coaching" in prompt for _, _, prompt in captured)
