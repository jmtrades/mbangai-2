"""Delphi-parity P0-5: grounding gates G1-G4, rows 201-300 of the 300. One slice per file so each stays inside the 300 s cap.
The checks live in evals/coaching/test_grounding_gates.py."""
from evals.coaching import test_grounding_gates as G


def test_no_fabrication_h300_201_300():
    assert G.check("haynes_300.json", 200, 300) == 100
