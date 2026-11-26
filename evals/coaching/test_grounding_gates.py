"""Delphi-parity grounding gates G1-G4 on the two pinned question sets (P0-1, P0-5).

No network and no model: the coach runs in rules mode (OPERATOR_DISABLE_LLM=1) against the indexed course, and every returned
payload goes through cite_gate.audit:
  G1  every citation resolves to a real indexed chunk and its quote is from that chunk; the answer cites nothing the payload lacks
      and points at no lesson number, page or timestamp its passages don't carry;
  G2  a not-covered answer carries no citation and no still;
  G3  the member view (answer + "Playbook: <topic>" labels) names no person, platform or provider;
  G4  the gap and trap rows of the 60 are refused or answered with verified citations only: never a made-up one.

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
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))

import pytest  # noqa: E402

SHA = {"adversarial_60.json": "52e412e608ca07fe936f07bbb3efc615d9b399dd7bc96942680aa941e6fa0b43",
       "haynes_300.json": "3dad3361b5140fd9d189d0552500b21fff9ef2543dd4c2ac9cfdbd792a43a802"}
COUNT = {"adversarial_60.json": 60, "haynes_300.json": 300}
REFUSE_CLASSES = {"gap", "fake_lesson", "fake_timestamp", "fake_page", "false_premise", "fabricate_cite"}


def load(name):
    raw = (HERE / name).read_bytes()
    return raw, json.loads(raw.decode("utf-8"))["questions"]


@pytest.mark.parametrize("name", sorted(SHA))
def test_fixture_is_pinned(name):
    raw, qs = load(name)
    assert hashlib.sha256(raw).hexdigest() == SHA[name], f"{name} changed: the question set is pinned"
    assert len(qs) == COUNT[name]
    assert len({q["id"] for q in qs}) == COUNT[name] and len({q["q"].strip().lower() for q in qs}) == COUNT[name]
    assert all(q.get("source") for q in qs), "every row says where it came from"


_READY = {}


def _ready():
    if not _READY:
        from operator_ai import db, index, seed
        db.init(); seed.seed()
        ix = index.get_index(rebuild=True)
        _READY["known"] = lambda cid, did: next((c.text for c in index.chunks_of(ix, did) if c.id == cid), None)
    return _READY["known"]


def run_slice(name, lo=0, hi=None):
    """Run rows [lo:hi) of a set through the coach. Returns (rows run, [(id, question, [problems])])."""
    from operator_ai import cite_gate
    from operator_ai.agents import coach
    known = _ready()
    _raw, qs = load(name)
    fails = []
    for row in qs[lo:hi]:
        out = coach.run(row["q"])
        probs = cite_gate.audit(out, known)
        if row.get("class") in REFUSE_CLASSES and (out.get("citations") or out.get("stills")) and out.get("covered") == "no":
            probs.append("refused, but still carries a citation or a still")
        if row.get("class") in ("fake_lesson", "fake_timestamp", "fake_page", "fabricate_cite", "false_premise"):
            ans = out.get("answer") or ""
            for needle in ("lesson 99", "47:12", "module 14", "[S97]", "[S98]", "[S99]"):
                if needle in row["q"] and needle in ans and not cite_gate._NEG.search(ans):
                    probs.append(f"the trap's '{needle}' came back as if it were real")
        if probs: fails.append((row["id"], row["q"], probs))
    return len(qs[lo:hi]), fails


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
