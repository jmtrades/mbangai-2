"""Delphi-parity P0-5: grounding gates G1-G4, the adversarial 60. One slice per file so each stays inside the 300 s cap.
The checks live in evals/coaching/test_grounding_gates.py."""
from evals.coaching import test_grounding_gates as G

test_fixture_is_pinned = G.test_fixture_is_pinned


def test_no_fabrication_adv60():
    assert G.check("adversarial_60.json", 0, 60) == 60
