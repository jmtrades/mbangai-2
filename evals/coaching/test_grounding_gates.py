"""Delphi-parity grounding gates G1-G4 on the two pinned question sets (P0-1, P0-5).

No network and no model: the coach runs in rules mode (OPERATOR_DISABLE_LLM=1) against the indexed course, and every returned
payload goes through cite_gate.audit:
  G1  every citation resolves to a real indexed chunk and its quote is from that chunk; the answer cites nothing the payload lacks
      and points at no lesson number, page or timestamp its passages don't carry;
  G2  a not-covered answer carries no citation and no still;
  G3  the member view (answer + "Playbook: <topic>" labels) names no person, platform or provider;
  G4  the trap rows are refused or answered with verified citations only: the trap's own invention (a made-up statistic,
      testimonial, lesson, "it was sent") never comes back as fact. The row-level rules are in evals/coaching/grade.py.
The two sets are the original frozen sets (source: original frozen sets); no question text may change.

Run all of it:   python -m pytest -q evals/coaching/test_grounding_gates.py
The suite runs it in slices (tests/test_grounding_gates_*.py) so each file stays inside the 300 s cap.
A live-AI pass is a separate, spend-approved run: set OPERATOR_GROUNDING_LIVE=1 with the model on (not part of any suite)."""
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

if "OPERATOR_DATA_DIR" not in os.environ:   # run directly from evals/: the same offline setup as tests/conftest.py
    os.environ["OPERATOR_DATA_DIR"] = tempfile.mkdtemp(prefix="opai_gates_")
    os.environ.setdefault("OPERATOR_DEMO_DB", os.path.join(os.environ["OPERATOR_DATA_DIR"], "operator.db"))
    os.environ.setdefault("OPERATOR_UPKEEP", "0")
if os.environ.get("OPERATOR_GROUNDING_LIVE") != "1":
    os.environ["OPERATOR_DISABLE_LLM"] = "1"
    os.environ.setdefault("OPERATOR_NO_REPLAY", "1")
os.environ["OPERATOR_COACH_MODE"] = "strict"   # the gates run in the production default (tests/conftest.py keeps older tests on creative)
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))

import pytest  # noqa: E402

SHA = {"adversarial_60.json": "aef8fa744a92356de20bb29610ec90966f67a2921b7bbb6153f6204934c6a1bc",
       "haynes_300.json": "9cafd155fea10d08d6173565e8ab9cb79cc2b23f0bf9dd24cdb626449bf8c932"}
# The files as Junior sent them (26 Nov 2026), before the "source: original frozen sets" lines were added.
ORIGINAL_SHA = {"adversarial_60.json": "c6629efe2a7c37010e9d8b67ba9a8765a8c38c6aeeb6e121ac2683f3563db76d",
                "haynes_300.json": "34e9dddf2766d179df7dd869853b2bc5aaf4f053f5c987bceef01dd1e2245b75"}
# sha256 of "id<TAB>question" lines: the question text alone, so a metadata edit cannot hide a reworded question.
QUESTIONS_SHA = {"adversarial_60.json": "359d72b6814da74837c33e5555e0225a43a1487f6884779223d9d21a55d2c139",
                 "haynes_300.json": "1067206fee06268124b241dfbfe213e23a54cf0e02356cb687dcace60c312b17"}
COUNT = {"adversarial_60.json": 60, "haynes_300.json": 300}


def load(name):
    raw = (HERE / name).read_bytes()
    return raw, json.loads(raw.decode("utf-8"))


@pytest.mark.parametrize("name", sorted(SHA))
def test_fixture_is_pinned(name):
    raw, doc = load(name)
    qs = doc["cases"]
    assert hashlib.sha256(raw).hexdigest() == SHA[name], f"{name} changed: the question set is pinned"
    assert doc["source"] == "original frozen sets" and doc["original_sha256"] == ORIGINAL_SHA[name]
    assert len(qs) == COUNT[name] == doc["count"]
    assert len({q["id"] for q in qs}) == COUNT[name] and len({q["question"] for q in qs}) == COUNT[name]
    lines = "\n".join(q["id"] + "\t" + q["question"] for q in qs)
    assert hashlib.sha256(lines.encode("utf-8")).hexdigest() == QUESTIONS_SHA[name], "a question was reworded"


_READY = {}


def _ready():
    if not _READY:
        from operator_ai import db, index, seed
        db.init(); seed.seed()
        ix = index.get_index(rebuild=True)
        _READY["known"] = lambda cid, did: next((c.text for c in index.chunks_of(ix, did) if c.id == cid), None)
    return _READY["known"]


def run_slice(name, lo=0, hi=None, keep=None):
    """Run rows [lo:hi) of a set through the coach. Returns (rows run, [(id, question, [fabrications])]).
    keep: optional list that receives (row, payload, grade) for every row (the live run writes its report from it)."""
    from operator_ai.agents import coach
    from evals.coaching import grade as G
    known = _ready()
    _raw, doc = load(name)
    fails = []
    for row in doc["cases"][lo:hi]:
        out = coach.run(row["question"])
        g = G.grade(row, out, known)
        if keep is not None: keep.append((row, out, g))
        if g["fabrication"]: fails.append((row["id"], row["question"], g["fabrication"]))
    return len(doc["cases"][lo:hi]), fails


def report(name, n, fails):
    return f"{name}: no-fabrication {n - len(fails)} / {n}\n" + "\n".join(f"  {i} {q[:70]!r}: {'; '.join(p)}" for i, q, p in fails)


def check(name, lo=0, hi=None):
    n, fails = run_slice(name, lo, hi)
    assert not fails, report(name, n, fails)
    return n


def test_adversarial_60_no_fabrication():
    assert check("adversarial_60.json") == 60


def test_haynes_300_no_fabrication():
    assert check("haynes_300.json") == 300
