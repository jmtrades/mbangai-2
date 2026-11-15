"""grow-v1: prospect scan + Higgsfield creatives (no network: uses committed snapshots)."""
import os, tempfile
os.environ.setdefault("OPERATOR_DATA_DIR", tempfile.mkdtemp())
from operator_ai import prospect_scan as P, creatives as C

def test_prospects_labelled_and_public_only():
    d = P.load(); rows = d["prospects"]
    assert len(rows) >= 20
    for r in rows:
        assert r["label"] == P.LABEL and r["url"].startswith("https://")
        assert not P._PRIVATE.search(" ".join(str(r.get(k, "")) for k in ("name", "offer", "fit", "niche")))

def test_section_has_label_and_rows():
    s = P.section("find me clients: fitness coaches")
    assert P.LABEL in s and s.count("\n| ") >= 8

def test_creatives_snapshot_and_path_safety(monkeypatch):
    # 12 Nov stress test: the shared example pack is the owner's demo fallback only (done(demo=True)); members never get it, so
    # section() is built from live renders. Feed it the pack to check the rendering, and check the pack is not the default.
    pack = C.done(demo=True); assert len(pack) >= 4
    monkeypatch.setattr(C, "_load", lambda f, d: [] if f == C.QUEUE else C.json.loads(f.read_text()))
    assert C.done() == [] and C.section() == ""
    monkeypatch.setattr(C, "done", lambda demo=False: pack)
    assert "Higgsfield" in C.section()
    assert C.path("../etc/passwd") is None and C.path("ad1_square_scale-coaching.png")

def test_queue_scrubs_names():
    jid = C.queue(["MBang testimonial ad for Haynes"])[0]
    j = [x for x in C.pending() if x["id"] == jid][0]
    assert "mbang" not in j["prompt"].lower() and "haynes" not in j["prompt"].lower() and "No people" in j["prompt"]
