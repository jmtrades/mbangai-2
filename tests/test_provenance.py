"""Provenance (21 Oct 12:41 steer): in Kajabi Live #39 [0:42:17] MBang says Hammer Them and other methods came from his
mentor ("I just took them"). Unconfirmed material carries provenance=source_unconfirmed and is never presented to students
as "MBang's method": they see the neutral method label only, with no ownership claim."""
import json, re, time
import pytest
from operator_ai import provenance, corpus, tools, runtime, db
from tests.test_v2 import client

OWNERSHIP = re.compile(r"m\s?-?bang|\bdavid\b|\bjo[eë]l\b|course author\]?(?:'s|’s)|programme owner|presented by|(?:created|invented|developed) by|"
                       r"\bhis (own )?(method|strategy|framework)", re.I)

class FakeChunk:
    def __init__(self, title, text, path="/workspace/course/x.txt"):
        self.id, self.doc_id, self.kind, self.title, self.path, self.text = "c1", "d1", "sop", title, path, text
        self.line_start, self.line_end, self.quality, self.licence_status, self.method_label, self.corpus = 1, 5, "ok", "owner", "Programme method", "course"

def test_kb_documents_carry_provenance_and_default_to_unconfirmed():
    docs = corpus.list_documents()
    assert docs and all(d.get("provenance") in (provenance.CONFIRMED, provenance.UNCONFIRMED) for d in docs)
    by = {d["path"].replace("\\", "/").rsplit("/", 1)[-1]: d["provenance"] for d in docs}
    assert by.get("Hammer_Them_Ad_Strategy_SOP_1_.txt") == provenance.UNCONFIRMED          # credited to his mentor (Live #39)
    assert sum(p == provenance.UNCONFIRMED for p in by.values()) > sum(p == provenance.CONFIRMED for p in by.values())
    assert all(d["provenance"] == provenance.UNCONFIRMED for d in docs if d.get("licence_status") != "owner")

def test_named_methods_basis_cites_live_39():
    assert provenance.METHODS["hammer_them"][2] == provenance.UNCONFIRMED and "Live #39" in provenance.METHODS["hammer_them"][3]
    assert provenance.METHODS["cuban_link"][2] == provenance.CONFIRMED and "0:41:27" in provenance.METHODS["cuban_link"][3]

def test_unconfirmed_chunk_gets_neutral_label_without_ownership():
    ev = tools.evidence_from([{"chunk": FakeChunk("Hammer Them Ad Strategy SOP", "Hammer them: retarget warm leads 15-20 times a week."), "score": 1.0}])[0]
    assert ev["provenance"] == provenance.UNCONFIRMED and ev["method"] == "Hammer Them ad method"
    assert not OWNERSHIP.search(ev["method"]) and ev["method"] != provenance.OWN
    plain = tools.evidence_from([{"chunk": FakeChunk("Live call 12", "Book the call within five minutes."), "score": 1.0}])[0]
    assert plain["provenance"] == provenance.UNCONFIRMED and plain["method"] == provenance.NEUTRAL

def test_confirmed_material_may_say_programme_method():
    ev = tools.evidence_from([{"chunk": FakeChunk("Cuban Link", "Optimise the profile first.", "/workspace/sops/cuban_link.txt"), "score": 1.0}])[0]
    assert ev["provenance"] == provenance.CONFIRMED and ev["method"] == provenance.OWN

@pytest.mark.parametrize("text", ["MBang's Hammer Them method says to retarget daily.", "Use David Mbang's own Hammer Them strategy.",
                                  "This is his Thunder Dome test.", "Hammer Them, which was created by MBang, works.", "That's MBang's method."])
def test_student_text_never_claims_ownership_of_unconfirmed_methods(text):
    out = runtime.scrub(text)
    assert not OWNERSHIP.search(out), out

def test_student_ask_about_hammer_them_has_no_ownership_claim():
    s = client("student")
    top = (db.q("SELECT MAX(id) m FROM runs", one=True) or {}).get("m") or 0
    try:
        r = s.post("/api/coach", json={"question": "How does the hammer them retargeting strategy work, how many impressions per lead? (prov test)"}).json()
        end = time.time() + 240       # the first owner index load takes about 30 s alone, longer with other test shards running
        while time.time() < end:
            out = s.get(f"/api/runs/{r['run_id']}").json()
            if out.get("status") in ("done", "error"): break
            time.sleep(0.2)
        o = out["output"]
        assert o, f"the run never finished: {out.get('status')}"
        blob = json.dumps({"a": o.get("answer"), "m": [c.get("method") for c in (o.get("citations") or []) + (o.get("related") or [])]})
        assert not OWNERSHIP.search(blob), blob[:400]
        hammer = [c for c in (o.get("citations") or []) + (o.get("related") or []) if re.search(r"hammer", (c.get("title", "") + c.get("quote", "")), re.I)]
        assert all(c.get("provenance") == provenance.UNCONFIRMED and c.get("method") != provenance.OWN for c in hammer)
    finally:
        db.x("DELETE FROM runs WHERE id>?", (top,))

def test_pitch_positioning_is_internal_and_names_no_other_coach():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    doc = (root / "docs" / "PITCH_POSITIONING.md").read_text()
    assert "INTERNAL ONLY" in doc and "undated" in doc
    assert not re.search(r"jeremy|haynes|fladlien|devin", doc, re.I)
    for f in list((root / "operator_ai").rglob("*.py")) + list((root / "operator_ai" / "static").rglob("*.html")) + list((root / "web" / "src").rglob("*.ts*")):
        assert "PITCH_POSITIONING" not in f.read_text(errors="ignore"), f
    assert client("owner").get("/docs/PITCH_POSITIONING.md").status_code in (401, 403, 404)
