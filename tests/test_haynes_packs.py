"""Packed Haynes lesson ingest: idempotent, timestamped citations, no private-repo URLs, no author in titles."""
import json, os, shutil
from pathlib import Path
import pytest
from operator_ai import ingest_haynes, kb_sources, tools, corpus, config, layers, index
from operator_ai.corpus import Chunk

def _pack(root, course, folder, title, lesson_no, post_id, transcript=None, page=None, lesson=None):
    d = root / course / folder
    d.mkdir(parents=True)
    url = f"https://jeremy-haynes.mykajabi.com/products/{course}/posts/{post_id}"
    if lesson is not None or transcript is not None:
        (d / "lesson.md").write_text(
            f"# {title}\n\n- **Product:** `{course}`\n- **Lesson:** {lesson_no}\n"
            f"- **Post ID:** {post_id}\n- **Source:** {url}\n- **Duration:** 01:20\n\n"
            "How to read this pack: walk the timeline.\n\n---\n\n" + (lesson or "")
        )
    if transcript is not None:
        (d / "transcript.md").write_text(
            f"# Transcript: {title}\n\n- **Source:** {url}\n- **Duration:** 01:20 (80s)\n\n" + transcript
        )
    if page is not None:
        (d / "page-text.md").write_text(f"# Lesson page text (verbatim)\n\n{title}\n{course}\n\n{page}\n")
    return d

@pytest.fixture
def packed(tmp_path, monkeypatch):
    packs = tmp_path / "packs"
    kb = tmp_path / "kb"
    kb.mkdir()
    monkeypatch.setenv("OPERATOR_HAYNES_PACKS", str(packs))
    monkeypatch.setenv("OPERATOR_HAYNES_QUEUE", str(tmp_path / "missing.tsv"))
    monkeypatch.setattr(config, "KB_DIR", kb)
    # transcript includes [unclear]; timestamps at 1x
    _pack(
        packs, "agency-owners-blueprint-accelerator", "15-anatomy-of-a-perfect-client",
        "Anatomy Of A Perfect Client", 15, "16366186",
        transcript="[00:08] You need to know what the perfect client is.\n"
                   "[00:14] Build two lists: perfect clients and do-not clients.\n"
                   "[12:40] Do not take on clients who think small and [unclear] every plan.\n"
                   "[13:00] Hold your standards every single time.\n",
        page="📌 Video Chapters\n👉 12:30 – Do Not: Clients Who Think Small\n",
    )
    _pack(
        packs, "agency-owners-blueprint-accelerator", "10-how-to-keep-a-real-perspective-of-things",
        "How To Keep A Real Perspective Of Things", 10, "16366172",
        transcript="[00:20] Failure and comfort are the two places people get stuck.\n"
                   "[01:10] Get out of your comfort zone or you stay average.\n",
    )
    _pack(
        packs, "jeremys-masterclass-messaging-mastery", "02-master-messaging-sop",
        "Master Messaging SOP", 2, "2198278022",
        lesson="Messaging Mastery SOP\n\nThe Messaging Trifecta: CPO. Circumstances, Problems, and Outcomes.\n"
               "Get this right and your ads work better.\n",
    )
    # empty page-only placeholder should be skipped when there is a video? this one has no transcript and no body
    _pack(
        packs, "agency-owners-blueprint-accelerator", "99-empty-placeholder",
        "Empty Placeholder", 99, "1",
        lesson="",
    )
    return packs, kb

def test_course_title_strips_author_prefix():
    assert ingest_haynes.course_title("agency-owners-blueprint-accelerator") == "Agency Owners Blueprint Accelerator"
    assert ingest_haynes.course_title("jeremy-s-masterclass-sales-mastery") == "Sales Mastery"
    assert "jeremy" not in ingest_haynes.course_title("jeremys-masterclass-facebook-ads-mastery").lower()
    assert "haynes" not in ingest_haynes.cite_title("jeremy-s-masterclass-call-funnel-mastery", 3, "VSL Best Practices").lower()
    assert ingest_haynes.source_label("agency-owners-blueprint-accelerator", 15, "Anatomy Of A Perfect Client").startswith("Jeremy Haynes – ")

def test_ingest_idempotent_and_timestamps(packed, monkeypatch):
    packs, kb = packed
    s1 = ingest_haynes.run(dry=False, promote=False, packs=packs)
    assert s1["new"] >= 3 and s1["ok_docs"] >= 3 and s1["changed"] == 0
    videos = [r for r in kb_sources.read_manifest("ads_packs", source=True) if r.get("doc_type") == "video"]
    rec = next(r for r in videos if r.get("lesson_no") == "15")
    assert rec["title"] == 'Agency Owners Blueprint Accelerator, Lesson 15 "Anatomy Of A Perfect Client"'
    assert rec["post_id"] == "16366186" and rec["timestamps"] is True
    assert "haynes-course-packs" not in json.dumps(rec)
    assert "Jeremy" not in rec["title"] and "Haynes" not in rec["title"]
    txt = (kb / "ads_packs" / rec["file"]).read_text()
    assert "[unclear]" in txt and "think small" in txt
    times = json.loads((kb / "ads_packs" / rec["file"].replace(".txt", ".times.json")).read_text())
    # line with 12:40
    idx = next(i for i, line in enumerate(txt.splitlines()) if "think small" in line)
    assert times[idx] == 12 * 60 + 40
    # second run: unchanged
    s2 = ingest_haynes.run(dry=False, promote=False, packs=packs)
    assert s2["new"] == 0 and s2["changed"] == 0 and s2["unchanged"] >= 3 and s2["ok_docs"] == s1["ok_docs"]
    # edit one transcript -> one changed
    p = packs / "agency-owners-blueprint-accelerator" / "15-anatomy-of-a-perfect-client" / "transcript.md"
    p.write_text(p.read_text() + "\n[13:10] Hold the line on who you take on.\n")
    s3 = ingest_haynes.run(dry=False, promote=False, packs=packs)
    assert s3["changed"] == 1 and s3["new"] == 0

def test_document_only_and_empty_skipped(packed):
    packs, kb = packed
    ingest_haynes.run(dry=False, promote=False, packs=packs)
    man = [m for m in kb_sources.read_manifest("ads_packs", source=True) if m.get("status") == "ok"]
    ids = {m["id"] for m in man}
    assert any("messaging-mastery" in i and i.startswith("d-") and "02" in i for i in ids)
    assert not any(m.get("lesson_no") == "99" for m in man)
    msg = next(m for m in man if m["doc_type"] == "doc" and "messaging-mastery" in m["id"])
    assert "Messaging Mastery" in msg["title"] and "jeremy" not in msg["title"].lower()

def test_citation_format_from_evidence(packed, monkeypatch):
    packs, kb = packed
    ingest_haynes.run(dry=False, promote=False, packs=packs)
    rec = next(m for m in kb_sources.read_manifest("ads_packs", source=True) if m.get("lesson_no") == "15" and m["doc_type"] == "video")
    path = str(kb / "ads_packs" / rec["file"])
    text = Path(path).read_text()
    lines = [l for l in text.splitlines() if l.strip()]
    idx = next(i for i, l in enumerate(lines) if "think small" in l)
    c = Chunk(id=f"ads_packs:{rec['id']}#1", doc_id=f"ads_packs:{rec['id']}", kind="transcript",
              title=rec["title"], path=path, line_start=idx + 1, line_end=idx + 1,
              text=lines[idx], quality="ok", corpus="ads_packs", licence_status="licence_pending")
    ev = tools.evidence_from([{"chunk": c, "score": 1.0}], query="think small")
    assert ev[0]["at"] == "12:40"
    assert ev[0]["cite"] == 'Agency Owners Blueprint Accelerator, Lesson 15 "Anatomy Of A Perfect Client" at 12:40'
    assert "jeremy" not in ev[0]["title"].lower() and "haynes" not in ev[0]["title"].lower()

def test_ads_packs_registered_and_weighted():
    m = kb_sources.CORPORA["ads_packs"]
    assert m["licence_status"] == kb_sources.PUBLIC_UNLICENSED
    assert m["method_label"] == "High-ticket ads method"
    assert "haynes" not in m["method_label"].lower() and "jeremy" not in m["method_label"].lower()
    assert "ads_packs" in kb_sources.TOPNAMES and "ads_packs" in kb_sources.LIBRARY_CORPORA
    assert index.CORPUS_WEIGHT["ads_packs"] < index.CORPUS_WEIGHT["course"]
    assert index.CORPUS_WEIGHT["ads_packs"] >= index.CORPUS_WEIGHT["ads_library"]

def test_blend_prefers_packs_within_library_cap():
    from types import SimpleNamespace as NS
    def _r(cid, corp, lic="licence_pending"):
        return {"score": 5.0, "chunk": NS(id=cid, doc_id=cid.split("#")[0], corpus=corp, licence_status=lic,
                                          title=cid, text="x", kind="doc", quality="ok", path=f"/tmp/{cid}",
                                          line_start=1, line_end=2)}
    res = [_r("c1#1", "course", "owner"), _r("l1#1", "ads_library"), _r("p1#1", "ads_packs"), _r("l2#1", "ads_library")]
    out, _ = layers.blend("how do I handle a call funnel show rate", res, recall=lambda *a, **k: [])
    lib = [r["chunk"].corpus for r in out if getattr(r["chunk"], "corpus", "") in ("ads_library", "ads_packs")]
    assert lib[0] == "ads_packs" and len(lib) <= 2


def test_build_chunks_skips_missing_paths(tmp_path, monkeypatch):
    """A knowledge-store view swap can remove a path after it was listed; the pack must still build."""
    from operator_ai import corpus
    missing = {"doc_id": "ads_packs:gone", "kind": "article", "title": "Gone",
               "path": str(tmp_path / "nope.txt"), "quality": "ok", "corpus": "ads_packs"}
    present_path = tmp_path / "ok.txt"
    present_path.write_text("A short packing test needs enough ordinary words in a row so the chunk is kept.\n" * 10)
    present = {"doc_id": "ads_packs:ok", "kind": "article", "title": "Ok",
               "path": str(present_path), "quality": "ok", "corpus": "ads_packs"}
    monkeypatch.setattr(corpus, "list_documents", lambda third_party=None, **k: [missing, present])
    chunks = corpus.build_chunks()
    assert chunks and all(c.doc_id == "ads_packs:ok" for c in chunks)
