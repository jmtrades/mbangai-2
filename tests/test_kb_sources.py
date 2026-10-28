"""Extended knowledge base (SPEC_MBANG_v2.md): per-corpus metadata, third-party switch ON by default since Junior's 21 Oct 13:10
decision (licence_pending label kept on every third-party chunk), no names to students."""
import json, os, tempfile
from pathlib import Path
import pytest
from operator_ai import config, corpus, kb_sources, tools
from operator_ai.runtime import scrub, scrub_ref

FAKE_TP = "I'm Jeremy Haynes and today Jason Fladlien and I break down the webinar registration page, the show-up rate and the replay sequence " * 4
FAKE_OWNER = "Here is how we run the webinar launch: registration page, reminder ladder, show-up rate, the pitch and the replay follow-up " * 4

@pytest.fixture()
def kb(monkeypatch):
    d = Path(tempfile.mkdtemp(prefix="opai_kb_"))
    monkeypatch.setattr(config, "KB_DIR", d)
    for cid, txt in (("owner_public", FAKE_OWNER), ("ref_webinars", FAKE_TP), ("ref_ads_funnels", FAKE_TP)):
        (d / cid).mkdir()
        (d / cid / "v1.txt").write_text(txt + "\n" + txt + "\n")
        (d / cid / "manifest.jsonl").write_text(json.dumps(dict(id="v1", title="Jason Fladlien: Webinar secrets", url="https://www.youtube.com/watch?v=v1",
                                                                status="ok", file="v1.txt", words=200)) + "\n")
    (d / "ACTIVE.json").write_text(json.dumps({c: ["v1", "v2"] for c in ("owner_public", "ref_webinars", "ref_ads_funnels")}))
    (d / "ref_webinars" / "manifest.jsonl").open("a").write(json.dumps(dict(id="v2", status="no_english_original_captions")) + "\n")
    return d

def test_switch_is_on_by_default(monkeypatch):
    import importlib
    monkeypatch.delenv("OPERATOR_KB_THIRD_PARTY_PUBLIC", raising=False)
    c = importlib.reload(config); assert c.KB_THIRD_PARTY_PUBLIC is True
    monkeypatch.setenv("OPERATOR_KB_THIRD_PARTY_PUBLIC", "0")
    c = importlib.reload(config); assert c.KB_THIRD_PARTY_PUBLIC is False      # still switchable off
    monkeypatch.delenv("OPERATOR_KB_THIRD_PARTY_PUBLIC"); importlib.reload(config)

def test_watchdog_starts_the_app_with_the_switch_on():
    w = (Path(__file__).parent.parent / "scripts" / "watchdog.sh").read_text()
    assert 'OPERATOR_KB_THIRD_PARTY_PUBLIC="${OPERATOR_KB_THIRD_PARTY_PUBLIC:-1}"' in w

def test_switch_off_excludes_third_party(kb, monkeypatch):
    monkeypatch.setattr(config, "KB_THIRD_PARTY_PUBLIC", False)
    docs = kb_sources.list_documents()
    assert {d["corpus"] for d in docs} == {"owner_public"}
    assert all(d["licence_status"] == "owner" for d in docs)
    allc = corpus.list_documents()
    assert not any(kb_sources.is_third_party(d.get("licence_status")) for d in allc)

def test_switch_on_includes_third_party_with_metadata(kb, monkeypatch):
    monkeypatch.setattr(config, "KB_THIRD_PARTY_PUBLIC", True)
    docs = {d["corpus"]: d for d in kb_sources.list_documents()}
    assert set(docs) == {"owner_public", "ref_webinars", "ref_ads_funnels"}
    for d in docs.values():
        for k in ("source", "author", "url", "licence_status", "method_label", "method_internal", "corpus"):
            assert d.get(k), (d["corpus"], k)
    assert docs["ref_webinars"]["licence_status"] == "licence_pending"
    assert docs["ref_webinars"]["author"] == "Jason Fladlien"             # internal field keeps the real source
    assert docs["ref_webinars"]["url"].startswith("https://www.youtube.com/")
    # skipped items (no captions) never become documents
    assert sum(1 for d in kb_sources.list_documents() if d["corpus"] == "ref_webinars") == 1

def test_course_material_is_owner(kb):
    owner = [d for d in corpus.list_documents(include_kb=False)]
    assert owner and all(d["licence_status"] == "owner" for d in owner)
    assert all(d["corpus"] in ("course", "sops") for d in owner)

def test_chunks_carry_metadata(kb, monkeypatch):
    monkeypatch.setattr(config, "KB_THIRD_PARTY_PUBLIC", True)
    d = [x for x in kb_sources.list_documents() if x["corpus"] == "ref_webinars"][0]
    cs = corpus.chunk_document(d)
    assert cs and all(c.licence_status == "licence_pending" and c.method_label == "Webinar method" and c.url for c in cs)

def test_student_facing_titles_and_quotes_have_no_names(kb, monkeypatch):
    monkeypatch.setattr(config, "KB_THIRD_PARTY_PUBLIC", True)
    banned = ("haynes", "fladlien", "jeremy", "jason", "devin", "megalodon", "mbang")
    for d in kb_sources.list_documents():
        cs = corpus.chunk_document(d)
        ev = tools.evidence_from([{"chunk": c, "score": 1.0} for c in cs[:2]], query="webinar registration")
        for e in ev:
            blob = (e["title"] + " " + e["quote"] + " " + e["method"] + " " + e["file"]).lower()
            if d["licence_status"] != "owner":
                assert not any(b in blob for b in banned), blob
                assert e["title"].startswith("Webinar method") or e["title"].startswith("High-ticket")
            assert "fladlien" not in blob and "haynes" not in blob

def test_scrub_covers_new_names():
    s = scrub("Jeremy Haynes, Jason Fladlien, Devin, Rapid Crush and Megalodon Marketing, and Ambang")
    for b in ("Haynes", "Fladlien", "Devin", "Rapid Crush", "Megalodon", "Ambang"): assert b not in s
    assert "Jeremy" not in scrub_ref("I'm Jeremy", "public_unlicensed") and "Jeremy" in scrub_ref("Jeremy", "owner")

def test_vtt_rolling_captions_are_deduplicated():
    vtt = ("WEBVTT\nKind: captions\nLanguage: en\n\n00:00:00.000 --> 00:00:02.000\nhello<00:00:01.000><c> world</c>\n\n"
           "00:00:02.000 --> 00:00:02.010\nhello world\n \n\n00:00:02.010 --> 00:00:04.000\nhello world\nthis is<c> the webinar</c>\n\n"
           "00:00:04.000 --> 00:00:04.010\nthis is the webinar\n \n")
    lines = kb_sources.vtt_to_lines(vtt)
    assert " ".join(t for _, t in lines) == "hello world this is the webinar"

def test_unpromoted_items_never_go_live(kb, monkeypatch):
    monkeypatch.setattr(config, "KB_THIRD_PARTY_PUBLIC", True)
    (kb / "ACTIVE.json").write_text(json.dumps({"owner_public": ["v1"]}))
    assert {d["corpus"] for d in kb_sources.list_documents()} == {"owner_public"}
    (kb / "ACTIVE.json").unlink()
    assert kb_sources.list_documents() == []

# ---------- Kajabi owner corpus: incremental, idempotent ingest ----------
def _kajabi_src(root):
    (root / "sops").mkdir(parents=True)
    para = "We walk the webinar funnel metric by metric and fix the show-up rate first with the reminder ladder. " * 3
    (root / "transcript_A.md").write_text("# Transcript A: Webinar Funnel Bottleneck Analysis\n\nSource: test.\n\n"
                                          + "\n\n".join(f"**[0:0{i}:00]** {para}" for i in range(1, 6)))
    (root / "lesson_A_webinar.md").write_text("# Lesson A\n- URL: https://david-mbang-elemva.mykajabi.com/products/mgo-training-library/categories/1/posts/2\n"
                                              "- Exact title: Webinar Funnel Bottleneck Analysis\n- Category: MGO - Weekly Group Calls, lesson 24 of 32\n"
                                              "- Video: Length 1:00:00. Wistia media ID: abcdefghij\n")
    (root / "sops" / "brand_new_sop__ZZZZZZZZ.txt").write_text(("Step one of the new follow-up SOP is to send a value asset. " * 20 + "\n") * 2)
    (root / "sops" / "ids.txt").write_text("x\n")

def test_kajabi_ingest_is_incremental_and_idempotent(monkeypatch, tmp_path, capsys):
    import importlib.util
    spec = importlib.util.spec_from_file_location("kik", Path(__file__).parent.parent / "scripts" / "kb_ingest_kajabi.py")
    kik = importlib.util.module_from_spec(spec); spec.loader.exec_module(kik)
    src = tmp_path / "src"; _kajabi_src(src)
    monkeypatch.setattr(kik, "SRC", src); monkeypatch.setattr(config, "KB_DIR", tmp_path / "kb")
    kik.run(); first = json.loads(capsys.readouterr().out)
    assert first["new"] == 2 and first["ok_docs"] == 2
    kik.run(); again = json.loads(capsys.readouterr().out)
    assert again["unchanged"] == 2 and again["new"] == 0 and again["changed"] == 0
    recs = {r["id"]: r for r in kb_sources.read_manifest("kajabi")}
    v = recs["abcdefghij"]
    assert v["doc_type"] == "video" and v["section"] == "MGO - Weekly Group Calls" and v["product"] == "mgo-training-library"
    assert v["url"].startswith("https://david-mbang-elemva.mykajabi.com/") and v["licence_status"] == "owner" and v["author"] == "MBang"
    # change one file -> only that one is re-emitted, under a new pinned name
    t = src / "transcript_A.md"; t.write_text(t.read_text() + "\n\n**[0:09:00]** " + "New closing section about the replay sequence. " * 5)
    kik.run(); ch = json.loads(capsys.readouterr().out)
    assert ch["changed"] == 1 and ch["unchanged"] == 1
    assert kb_sources.read_manifest("kajabi")[0]["file"] != v["file"] or kb_sources.read_manifest("kajabi")[-1]["file"] != v["file"]
    # promoted snapshot: timestamp citations + the old course transcript with the same Wistia id is superseded
    snap = {"kajabi": {r["id"]: r["file"] for r in kb_sources.read_manifest("kajabi") if r["status"] == "ok"}}
    (tmp_path / "kb" / "ACTIVE.json").write_text(json.dumps(snap))
    docs = {d["doc_id"]: d for d in kb_sources.list_documents()}
    vd = docs["kajabi:abcdefghij"]; assert vd["kind"] == "transcript" and vd["wistia_id"] == "abcdefghij"
    cs = corpus.chunk_document(vd)
    ev = tools.evidence_from([{"chunk": cs[0], "score": 1.0}], query="show-up rate")
    assert ev[0]["at"] == "0:01:00" and ev[0]["title"] == "Webinar Funnel Bottleneck Analysis"
    tdir = tmp_path / "tr"; tdir.mkdir(); (tdir / "abcdefghij.txt").write_text("old whisper base transcript " * 30)
    monkeypatch.setattr(config, "TRANSCRIPTS_DIR", tdir)
    ids = {d["doc_id"] for d in corpus.list_documents()}
    assert "abcdefghij" not in ids and "kajabi:abcdefghij" in ids

def _load_kik():
    import importlib.util
    spec = importlib.util.spec_from_file_location("kik2", Path(__file__).parent.parent / "scripts" / "kb_ingest_kajabi.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m

def test_kajabi_videos_layout_status_frames_and_breakdowns(monkeypatch, tmp_path, capsys):
    kik = _load_kik(); src = tmp_path / "src"
    para = "Take a refundable deposit on a verbal yes, then run the show-up ladder before the webinar. " * 3
    for slug, done in (("wgc_24_webinar-funnel-bottleneck-analysis", True), ("wgc_25_high-intent-client-acquisition", False)):
        d = src / "videos" / slug; (d / "frames").mkdir(parents=True)
        (d / "frames" / "f001.jpg").write_bytes(b"x")
        (d / "transcript.md").write_text("# Transcript\n\n" + "\n\n".join(f"[0:{i:02d}:00] {para}" for i in range(1, 6)))
        (d / "breakdown.md").write_text("# Breakdown\n\n" + ("- Script: ask for the deposit now, yes or no. Numbers: show rate target. " * 20))
    (src / "videos.csv").write_text("product,category,index,title,post_url,wistia_id,duration,notes,status\n"
        "MGO Training Library,MGO - Weekly Group Calls,24,Webinar Funnel Bottleneck Analysis - How to Identify & Solve Them,https://david-mbang-elemva.mykajabi.com/products/mgo-training-library/categories/1/posts/24,klmnopqrst,1:00:00,,complete\n")
    (src / "transcripts_status.csv").write_text("slug,status\nwgc_24_webinar-funnel-bottleneck-analysis,done\nwgc_25_high-intent-client-acquisition,transcribing\n")
    (src / "assets").mkdir(); (src / "assets" / "res09_offer_doc.txt").write_text("Offer worksheet: who, what, when, the outcome and the proof. " * 30)
    (src / "assets" / "ASSETS_STATUS.csv").write_text("a,b\n1,2\n")
    monkeypatch.setattr(kik, "SRC", src); monkeypatch.setattr(config, "KB_DIR", tmp_path / "kb")
    kik.run(); out = json.loads(capsys.readouterr().out)
    assert out["by_type"]["video"] == 1 and out["by_type"]["breakdown"] == 1 and out["by_type"]["asset"] == 1   # not-done video skipped
    recs = {r["id"]: r for r in kb_sources.read_manifest("kajabi")}
    v, b = recs["klmnopqrst"], recs["bd-klmnopqrst"]
    assert v["title"].startswith("Webinar Funnel Bottleneck Analysis") and v["section"] == "MGO - Weekly Group Calls" and v["product"] == "MGO Training Library"
    assert v["frames"].endswith("frames") and v["frames_count"] == 1 and v["timestamps"] and b["title"] == v["title"]
    kik.run(); assert json.loads(capsys.readouterr().out)["unchanged"] == 3
    (tmp_path / "kb" / "ACTIVE.json").write_text(json.dumps({"kajabi": {r["id"]: r["file"] for r in recs.values() if r["status"] == "ok"}}))
    docs = {d["doc_id"]: d for d in kb_sources.list_documents()}
    ev_v = tools.evidence_from([{"chunk": corpus.chunk_document(docs["kajabi:klmnopqrst"])[0], "score": 1}], query="deposit")
    ev_b = tools.evidence_from([{"chunk": corpus.chunk_document(docs["kajabi:bd-klmnopqrst"])[0], "score": 1}], query="deposit")
    assert ev_v[0]["at"] == "0:01:00" and ev_v[0]["title"] == v["title"]
    assert "at" not in ev_b[0] and ev_b[0]["title"] == v["title"]

def test_kajabi_ranks_first_for_mbang_method_questions():
    from operator_ai.corpus import Chunk
    from operator_ai import index
    txt = ("Webinar show-up rate: build the reminder ladder, confirmation page video and the WhatsApp group, then take the "
           "refundable deposit on a verbal yes before the sales call. ") * 2
    mk = lambda cid, corp, kind="transcript", lic="owner": Chunk(id=cid, doc_id=cid, kind=kind, title="Lesson", path="/x", line_start=1,
                                                               line_end=1, text=txt, quality="ok", corpus=corp, licence_status=lic)
    ix = index.Index([mk("course1", "course"), mk("yt1", "owner_public"), mk("ref1", "ref_webinars", lic="licence_pending"),
                      mk("sop1", "sops", kind="sop"), mk("kaj1", "kajabi")])
    res = ix.search("how do I fix my webinar show-up rate with the reminder ladder", k=5)
    assert res[0]["chunk"].corpus == "kajabi"
    order = [r["chunk"].corpus for r in res]
    assert order.index("owner_public") < order.index("ref_webinars") and order[-1] == "ref_webinars"

def test_third_party_evidence_carries_licence_pending(kb, monkeypatch):
    monkeypatch.setattr(config, "KB_THIRD_PARTY_PUBLIC", True)
    d = [x for x in kb_sources.list_documents() if x["corpus"] == "ref_webinars"][0]
    ev = tools.evidence_from([{"chunk": corpus.chunk_document(d)[0], "score": 1.0}], query="webinar")
    assert ev[0]["licence"] == "licence_pending" and ev[0]["method"] == "Webinar method"
    # legacy manifests written as public_unlicensed still count as third-party
    assert kb_sources.is_third_party("public_unlicensed") and not kb_sources.enabled("public_unlicensed", third_party=False)

def test_new_corpora_registered_with_neutral_labels():
    for cid in ("ref_webinars_podcast", "ref_ads_funnels_clips", "ref_reading", "ref_webinars_newsletter"):
        m = kb_sources.CORPORA[cid]
        assert m["licence_status"] == "licence_pending"
        assert not any(n in m["method_label"].lower() for n in ("haynes", "fladlien", "jeremy", "jason", "mbang", "halbert"))
