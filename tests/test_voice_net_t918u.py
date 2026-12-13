"""t918u (Junior t915u): member-facing text speaks in one voice: no person, lesson or product-model credit. Member copy in quotes,
URLs and third-party mentions the member made are left alone."""
import json

from operator_ai import voice_net as v


def test_person_and_lesson_credit_removed():
    assert v.clean("I'm Joël, and here's what I'd do.") == "I'm MBang AI. And here's what I'd do."
    assert v.clean("Jeremy says test three hooks.") == "Test three hooks."
    assert v.clean("According to Haynes, scale slowly.") == "Scale slowly."
    assert v.clean("From lesson 12: write a strong hook.") == "Write a strong hook."
    assert v.clean("Test hooks. This comes from lesson 4.") == "Test hooks. "
    assert v.clean("the method says test hooks") == "Test hooks"


def test_product_model_self_reference_removed():
    assert "Claude" not in v.clean("I'm powered by Claude.")
    assert "GPT" not in v.clean("I run on GPT-4o under the hood.")
    assert "Sora" not in v.clean("This ad was rendered with Sora 2.")
    assert "Kling" not in v.clean("Rendered on Kling 3.0.")
    assert "OpenAI" not in v.clean("I'm powered by OpenAI.")
    assert "OpenAI announced a partnership" in v.clean("OpenAI announced a partnership with AWS.")


def test_member_copy_urls_and_third_parties_kept():
    q = 'Your headline says "the method says hi" so keep it.'
    assert v.clean(q) == q
    u = "See https://example.com/joel-lesson-3 for more."
    assert v.clean(u) == u
    t = "My client Jeremy at the gym says his ads flopped."
    assert v.clean(t) == t
    c = "Use Claude to write your ads."
    assert v.clean(c) == c


def test_json_escaped_joel_and_user_role():
    o = {"messages": [{"role": "assistant", "text": "Jo\u00ebl says test hooks."}, {"role": "user", "text": "Jeremy says what?"}]}
    s = json.dumps(o)   # ensure_ascii escapes the e-diaeresis
    c = v.clean_obj(json.loads(s))
    assert "Jo\u00ebl" not in c["messages"][0]["text"]
    assert c["messages"][1]["text"] == "Jeremy says what?"
