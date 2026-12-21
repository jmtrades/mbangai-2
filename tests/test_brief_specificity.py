"""A locally rendered outline must use the member's own facts in the final export."""

import json

from operator_ai import creative_jobs, outline_angles


def test_print_workshop_without_writer_gets_actual_composition_exercises():
    ads = outline_angles.package(
        "Generate 3 Meta ad images and a short motion ad for DEMO Tideway Studio.",
        {"business_name": "Tideway Studio", "offer": "Coastal printmaking workshop"},
    )
    text = json.dumps(ads).lower()
    assert len({a["headline"] for a in ads}) == 3
    assert all(k in text for k in ("horizon", "coastline", "inks", "sketch"))
    assert not any(k in text for k in ("name the decision", "constraints", "compare your options"))
    for ad in ads:
        ready = creative_jobs._copy_for({"copy": ad["outline"]})
        assert ready["hook_lines"][-1] == ready["cta"] == "View the workshop"
        assert ready["outline_brand"] == "Tideway Studio"
        assert "DEMO" not in str(ready)


def test_chat_brief_changes_copy_without_pulling_other_product_facts():
    campaign = (
        "Make a new ad for DEMO Myrtle Studio.\n"
        "Offer: Coastal printmaking workshop\n"
        "Steps: Sketch the bay → Ink the block → Pull the print\n"
        "Headline: Where does the sea meet the sky?\nCTA: Choose a workshop"
    )
    for saved in ["Myrtle Studio", "Another Studio"]:
        ads = outline_angles.package(campaign, {
            "business_name": saved, "offer": "Other product", "niche": "fitness",
            "deliverables": "Old diary;Old poster;Old recipe", "pain": "Another offer?",
        })
        assert ads[0]["headline"] == "Where does the sea meet the sky?"
        assert ads[0]["outline"]["hook_lines"][0] == ads[0]["headline"]
        assert ads[1]["outline"]["bullets"] == ["Sketch the bay", "Ink the block", "Pull the print"]
        assert all(a["outline"]["hook_lines"][-1] == "Choose a workshop" for a in ads)
        assert all(k not in str(ads) for k in ["Another", "Old", "Other product", "fitness"])


def test_specific_brief_replaces_exercises_only_where_supported():
    profile = {
        "business_name": "North Row", "offer": "Choir rehearsal",
        "objections": "How do I find my harmony?",
        "mechanism": "Hear the chord;Hum your note;Join the choir",
        "deliverables": "Sheet music;A listening track;Rehearsal notes",
    }
    ads = outline_angles.package("Make me three ads", profile)
    assert ads[0]["headline"] == profile["objections"]
    assert ads[1]["outline"]["bullets"] == profile["mechanism"].split(";")
    assert ads[2]["outline"]["bullets"] == profile["deliverables"].split(";")
    assert len({ad["headline"] for ad in ads}) == 3
    assert "name the decision" not in str(ads).lower()


def test_bad_copy_cannot_override_a_known_brand_or_become_the_button():
    for bad in ("https://example.invalid", "Earn 400% more", "OpenAI", "S" * 100, "first\nCTA: second"):
        ads = outline_angles.package("Create ads for DEMO Elm Fitness.\nCTA: " + bad, {})
        assert len(ads) == 3
        assert all(ad["cta"] == "Learn more" for ad in ads)
        assert bad not in str(ads)
