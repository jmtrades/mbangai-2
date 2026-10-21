"""Extended knowledge base (SPEC_MBANG_v2.md): per-corpus metadata, third-party switch OFF by default, no names to students."""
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

def test_switch_is_off_by_default():
    assert os.environ.get("OPERATOR_KB_THIRD_PARTY_PUBLIC", "") != "1"
    assert config.KB_THIRD_PARTY_PUBLIC is False

def test_off_by_default_excludes_third_party(kb, monkeypatch):
    monkeypatch.setattr(config, "KB_THIRD_PARTY_PUBLIC", False)
    docs = kb_sources.list_documents()
    assert {d["corpus"] for d in docs} == {"owner_public"}
    assert all(d["licence_status"] == "owner" for d in docs)
    allc = corpus.list_documents()
    assert not any(d.get("licence_status") == "public_unlicensed" for d in allc)

def test_switch_on_includes_third_party_with_metadata(kb, monkeypatch):
    monkeypatch.setattr(config, "KB_THIRD_PARTY_PUBLIC", True)
    docs = {d["corpus"]: d for d in kb_sources.list_documents()}
    assert set(docs) == {"owner_public", "ref_webinars", "ref_ads_funnels"}
    for d in docs.values():
        for k in ("source", "author", "url", "licence_status", "method_label", "method_internal", "corpus"):
            assert d.get(k), (d["corpus"], k)
    assert docs["ref_webinars"]["licence_status"] == "public_unlicensed"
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
    assert cs and all(c.licence_status == "public_unlicensed" and c.method_label == "Webinar method" and c.url for c in cs)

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
