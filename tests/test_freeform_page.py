from operator_ai import freeform_page as ff, sites, tenancy, design_system as ds
from tests.test_api_exec import app, owner  # noqa: F401


def test_distinct_compositions_with_fixed_offer_and_reproducible_seeds():
    structures = set()
    for n in range(2000):
        c = {"experience": "learning", "faq": [{"q": "A", "a": "B"}]}
        ff.initial(c, "", {}, seed=f"{n:024x}")
        plan = ff.compile_plan(c)
        assert ff.compile_plan(c) == plan
        structures.add(
            (
                plan["opening"],
                plan["tie"],
                tuple(plan["order"]),
                tuple(plan["modes"].items()),
            )
        )
    assert len(structures) > 1800


def test_only_supported_ai_instructions_and_human_pins():
    c = dict(
        composition_plan={
            "opening": "<script>",
            "order": ["offer"] * 4,
            "offer": "check",
            "method": {},
            "audience": "stairs",
        }
    )
    ff.initial(c, "I want process first and a reading column", {})
    plan = ff.compile_plan(c)
    assert plan["opening"] == "column" and plan["order"][0] == "method"
    assert plan["modes"]["audience"] == "stairs"
    assert "<script>" not in str(c)


def test_live_editor_contract(app, monkeypatch):
    monkeypatch.setenv("OPERATOR_TEMPLATE_FALLBACK", "1")
    c, tid = owner(app)
    with tenancy.use(tid):
        slug = sites.build(
            "vsl",
            {"role": "owner", "username": "builder"},
            "# Elm\n\nA dance studio in Yorkshire",
            "Elm",
            ask="Create a landing page for a dance studio",
        )["slug"]
    url = f"/api/assistant/sites/{slug}/visual"
    ui = c.get(url).json()
    model = ui["model"]
    assert model["layout"] == "freeform"
    a, b = sorted(ui["faces"])[:2]
    model.update(headingFace=a, bodyFace=b)
    model["structure"].update(opening="rail", audience="stairs", seed="9" * 24)

    def preview():
        return c.post(url + "/preview", json=model)

    result = preview()
    assert result.status_code == 200, result.text[:100]
    page = result.json()
    assert "ff-rail" in page["html"]
    assert preview().json()["revision"] == page["revision"]
    model["structure"]["opening"] = "<script>"
    assert preview().status_code == 400
    model["structure"]["opening"] = "rail"
    model["bodyFace"] = "javascript:"
    assert preview().status_code == 400
    model["bodyFace"] = b
    assert (
        c.post(url, json={"model": model, "preview": page["revision"]}).status_code
        == 200
    )
    after = c.get(url).json()["model"]
    assert after["structure"] == model["structure"]
    assert (after["headingFace"] or ds.PAIR[after["font"]][1]) == a
