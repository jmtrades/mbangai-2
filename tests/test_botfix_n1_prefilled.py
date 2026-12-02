"""N-1: only the app's pre-filled template is navigation help; real requests starting "I tried to open" are acted on (C-8 still holds)."""
from operator_ai import nav_intent as N

REAL = ["I tried to open Canva but it's down, so write me three Instagram captions about desk posture",
        "I tried to open the old funnel page and it 404'd, please build me a new opt-in page for my back pain workshop",
        "I tried to open my landing page link and got an error. Can you build me a fresh landing page for my back pain assessment?"]

def test_real_requests_are_not_nav_help():
    for t in REAL: assert not N.is_prefilled(t), t

def test_prefilled_template_still_nav_help():
    assert N.is_prefilled(N.do_instead("growth-calendar"))
    assert N.is_prefilled("I tried to open 'growth-calendar', which has no screen of its own. Where do I find it?")
    assert N.is_prefilled("I tried to open growth-calendar")
def test_old_link_form(): assert N.is_prefilled("I tried to open content calendar… do it here")
