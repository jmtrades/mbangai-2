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

def test_creatives_snapshot_and_path_safety():
    assert len(C.done()) >= 4 and "Higgsfield" in C.section()
    assert C.path("../etc/passwd") is None and C.path("ad1_square_scale-coaching.png")

def test_queue_scrubs_names():
    jid = C.queue(["MBang testimonial ad for Haynes"])[0]
    j = [x for x in C.pending() if x["id"] == jid][0]
    assert "mbang" not in j["prompt"].lower() and "haynes" not in j["prompt"].lower() and "No people" in j["prompt"]
