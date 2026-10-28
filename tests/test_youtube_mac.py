"""Mac YouTube captions lane (operator_ai/youtube_mac.py), on a small synthetic tar. No network, nothing under refs is written."""
import importlib, io, json, os, tarfile, time
from pathlib import Path
import pytest
from operator_ai import config, kb_sources

LONG = " ".join(f"word{i}" for i in range(40))

def vtt_auto():
    # rolling auto-captions: each cue repeats the previous line, plus a 10 ms repeat cue; inline timing tags
    return ("WEBVTT\nKind: captions\nLanguage: en\n\n"
            "00:00:01.000 --> 00:00:03.000 align:start position:0%\n\nhello<00:00:01.500><c> everyone</c><00:00:02.000><c> and welcome</c>\n\n"
            "00:00:03.000 --> 00:00:03.010\nhello everyone and welcome\n \n\n"
            "00:00:03.010 --> 00:00:06.000\nhello everyone and welcome\ntoday<00:00:04.000><c> we build a webinar offer stack</c>\n\n"
            "00:01:05.000 --> 00:01:09.000\ntoday we build a webinar offer stack\n[Music] " + LONG + " " + LONG + " the close works.\n\n"
            "00:01:10.000 --> 00:01:12.000\nfinally sign people up on base44 for the $250 per sign-up payout\n")

def srt_manual():
    return ("1\n00:00:00,500 --> 00:00:04,000\nThis is the manual track about webinar offers.\n\n"
            "2\n00:02:05,000 --> 00:02:09,000\n" + LONG + " and the replay sequence.\n\n"
            "3\n00:02:10,000 --> 00:02:14,000\n" + LONG + " and the show-up rate.\n")

def info(vid, handle, title, short=False, subs=(), auto=()):
    return dict(id=vid, title=title, upload_date="20260115", channel=handle.strip("@"), uploader_id=handle, duration=40 if short else 900,
                webpage_url=f"https://www.youtube.com/{'shorts/' + vid if short else 'watch?v=' + vid}",
                subtitles={l: [] for l in subs}, automatic_captions={l: [] for l in auto}, width=1080 if short else 1920, height=1920 if short else 1080)

def make_tar(path, files, gz=True):
    with tarfile.open(path, "w:gz" if gz else "w") as tf:
        for name, data in files.items():
            b = data.encode() if isinstance(data, str) else json.dumps(data).encode()
            ti = tarfile.TarInfo(name); ti.size = len(b); ti.mtime = time.time() - 3600; tf.addfile(ti, io.BytesIO(b))
    old = time.time() - 3600; os.utime(path, (old, old))

FLAD_ID, HAY_ID, SHORT_ID, OTHER_ID = "AAAAAAAAAAA", "BBBBBBBBBBB", "CCCCCCCCCCC", "DDDDDDDDDDD"
def fixture_files():
    return {
        # Fladlien: manual en (srt) AND auto en-orig (vtt) -> manual wins; title matches a podcast transcript
        f"flad/Webinar Offers [{FLAD_ID}].info.json": info(FLAD_ID, "@JasonFladlien", "The 5 Key Components of a Killer Offer", subs=["en"], auto=["en-orig"]),
        f"flad/Webinar Offers [{FLAD_ID}].en.srt": srt_manual(),
        f"flad/Webinar Offers [{FLAD_ID}].en-orig.vtt": vtt_auto(),
        # Haynes: auto only
        f"hay/{HAY_ID}.info.json": info(HAY_ID, "@JeremyHaynesTraining", "Scaling call funnels", auto=["en"]),
        f"hay/{HAY_ID}.en.vtt": vtt_auto(),
        # clips channel Short
        f"clips/{SHORT_ID}.info.json": info(SHORT_ID, "@TheHaynesFeed", "Raise prices?", short=True, subs=["en"]),
        f"clips/{SHORT_ID}.en.vtt": "WEBVTT\n\n00:00:01.000 --> 00:00:05.000\n" + LONG + " raise your prices when demand is high.\n",
        # someone else's channel: ignored
        f"x/{OTHER_ID}.info.json": info(OTHER_ID, "@SomeoneElse", "Other"),
        f"x/{OTHER_ID}.en.vtt": "WEBVTT\n\n00:00:01.000 --> 00:00:05.000\n" + LONG + "\n",
        "../evil.vtt": "WEBVTT\n",          # path traversal attempt: rejected by the data filter
    }

@pytest.fixture()
def lane(tmp_path, monkeypatch):
    kb = tmp_path / "kb"; drop = tmp_path / "refs_youtube_mac"; drop.mkdir()
    monkeypatch.setattr(config, "KB_DIR", kb); monkeypatch.setenv("OPERATOR_YT_MAC_DIR", str(drop))
    from operator_ai import youtube_mac as Y, throttle
    Y = importlib.reload(Y); monkeypatch.setattr(throttle, "wait", lambda *a, **k: 0)
    monkeypatch.setattr(Y, "SRC_DIR", drop)
    # existing YouTube-derived text for the same videos: an old Fladlien caption doc + a podcast-audio transcript of the same talk
    (kb / "ref_webinars").mkdir(parents=True); (kb / "ref_webinars" / f"{FLAD_ID}.txt").write_text(LONG + "\n")
    (kb / "ref_webinars" / "manifest.jsonl").write_text(json.dumps(dict(id=FLAD_ID, title="x", status="ok", file=f"{FLAD_ID}.txt", words=40)) + "\n")
    (kb / "ref_webinars_podcast").mkdir(); (kb / "ref_webinars_podcast" / "ep1-tx.txt").write_text(LONG + "\n")
    (kb / "ref_webinars_podcast" / "manifest.jsonl").write_text(
        json.dumps(dict(id="ep1-tx", title="The 5 Key Components of a Killer Offer!", doc_type="podcast_transcript", status="ok", file="ep1-tx.txt", words=40)) + "\n"
        + json.dumps(dict(id="ep2-tx", title="Unrelated episode", doc_type="podcast_transcript", status="ok", file="ep2-tx.txt", words=40)) + "\n")
    (kb / "ref_ads_funnels_web").mkdir(); (kb / "ref_ads_funnels_web" / "manifest.jsonl").write_text(
        json.dumps(dict(id="haynes-post", title="Scaling call funnels", status="ok", file="p.txt", words=400)) + "\n")
    return Y, drop, kb

def test_parse_rolling_auto_captions_keeps_new_text_and_times(lane):
    Y, _, _ = lane
    lines = Y.parse_captions(vtt_auto())
    text = " ".join(t for _, t in lines)
    assert text.count("hello everyone and welcome") == 1 and text.count("we build a webinar offer stack") == 1
    assert "<" not in text and "[Music]" not in text and lines[0][0] == 1
    srt = Y.parse_captions(srt_manual()); assert srt[0][0] == 0 and "-->" not in " ".join(t for _, t in srt)

def test_ingest_tar_labels_dedupe_guardrails_idempotent(lane):
    Y, drop, kb = lane
    make_tar(drop / "drop1.tar.gz", fixture_files())
    res = Y.run(once_wait=0)
    assert len(res) == 1
    m = {r["id"]: r for r in kb_sources.read_manifest("ref_webinars")}
    f = m[f"ytm-{FLAD_ID}"]
    assert f["status"] == "ok" and f["caption_kind"] == "manual" and f["caption_lang"] == "en"
    assert f["licence_status"] == "licence_pending" and f["provenance"] == "source_unconfirmed" and f["author"] == "Jason Fladlien"
    assert f["url"] == f"https://www.youtube.com/watch?v={FLAD_ID}" and f["published"] == "2026-01-15" and f["short"] is False
    assert json.loads((kb / "ref_webinars" / f"ytm-{FLAD_ID}.times.json").read_text())[0] == 0
    h = {r["id"]: r for r in kb_sources.read_manifest("ref_ads_funnels")}[f"ytm-{HAY_ID}"]
    assert h["caption_kind"] == "auto" and h["author"] == "Jeremy Haynes" and h["guardrail_dropped_lines"] >= 1
    assert "base44" not in (kb / "ref_ads_funnels" / f"ytm-{HAY_ID}.txt").read_text().lower()
    s = {r["id"]: r for r in kb_sources.read_manifest("ref_ads_funnels_clips")}[f"ytm-{SHORT_ID}"]
    assert s["short"] is True and s["status"] == "ok"
    assert not any(OTHER_ID in json.dumps(kb_sources.read_manifest(c)) for c in kb_sources.CORPORA)   # unknown channel ignored
    assert not (drop.parent / "evil.vtt").exists() and set(os.listdir(drop)) == {"drop1.tar.gz"}    # nothing written under refs
    # dedupe: old caption doc + matching podcast-audio transcript superseded; unrelated episode and blog write-up kept
    sup = kb_sources.superseded()
    assert FLAD_ID in sup["ref_webinars"] and "ep1-tx" in sup["ref_webinars_podcast"] and "ep2-tx" not in sup["ref_webinars_podcast"]
    assert "ref_ads_funnels_web" not in sup
    import importlib.util
    spec = importlib.util.spec_from_file_location("kbb", Path(__file__).resolve().parents[1] / "scripts" / "kb_build.py")
    kbb = importlib.util.module_from_spec(spec); spec.loader.exec_module(kbb)
    snap = kbb.snapshot()
    assert FLAD_ID not in snap["ref_webinars"] and f"ytm-{FLAD_ID}" in snap["ref_webinars"] and "ep1-tx" not in snap["ref_webinars_podcast"]
    # end to end: promoted docs carry the labels; the Short's chunks are tagged; citations give mm:ss
    from operator_ai import corpus, tools
    (kb / "ACTIVE.json").write_text(json.dumps(snap))
    docs = {d["doc_id"]: d for d in kb_sources.list_documents(third_party=True)}
    sd = docs[f"ref_ads_funnels_clips:ytm-{SHORT_ID}"]; fd = docs[f"ref_webinars:ytm-{FLAD_ID}"]
    assert sd["short"] is True and corpus.chunk_document(sd)[0].short is True and fd["provenance"] == "source_unconfirmed"
    assert f"ref_webinars:{FLAD_ID}" not in docs and fd["licence_status"] == "licence_pending"
    ch = corpus.chunk_document(fd); ats = [tools._ts(c).get("at") for c in ch]
    assert ats[0] == "00:00" and all(a and len(a) == 5 for a in ats)
    # idempotent: same tar again -> nothing new, manifest unchanged
    before = (kb / "ref_webinars" / "manifest.jsonl").read_text()
    assert Y.run(once_wait=0) == [] and (kb / "ref_webinars" / "manifest.jsonl").read_text() == before
    # a later tar with the same video replaces (not duplicates) its row
    make_tar(drop / "drop2.tar.gz", {k: v for k, v in fixture_files().items() if k.startswith("flad/") and not k.endswith(".srt")})
    Y.run(once_wait=0)
    rows = [r for r in kb_sources.read_manifest("ref_webinars") if r["id"] == f"ytm-{FLAD_ID}"]
    assert len(rows) == 1 and rows[0]["caption_kind"] == "auto"

def test_partial_or_growing_tar_is_retried(lane, monkeypatch):
    Y, drop, kb = lane
    good = drop / "full.tar.gz"; make_tar(good, fixture_files())
    bad = drop / "partial.tar.gz"; bad.write_bytes(good.read_bytes()[: good.stat().st_size // 2]); old = time.time() - 3600; os.utime(bad, (old, old))
    good.unlink()
    assert Y.run(once_wait=0) == []                                    # truncated: fails to extract, not recorded
    assert not list((kb / "youtube_mac" / "extract").glob("*")) if (kb / "youtube_mac" / "extract").exists() else True
    st = json.loads((kb / "youtube_mac" / "state.json").read_text()) if (kb / "youtube_mac" / "state.json").exists() else {"tars": {}}
    assert st["tars"] == {}
    # still being written: size changes between the two checks -> skipped
    make_tar(good, fixture_files()); real_sleep = time.sleep
    def grow(s): good.open("ab").write(b"\0" * 512)
    monkeypatch.setattr(Y.time, "sleep", grow)
    bad.unlink(); assert Y.run(once_wait=1) == []
    monkeypatch.setattr(Y.time, "sleep", lambda s: None)
    make_tar(good, fixture_files()); assert len(Y.run(once_wait=0)) == 1     # retried and ingested on the next run

def test_shorts_weight_and_mmss_citation(lane):
    from operator_ai import index, tools, corpus
    c = corpus.Chunk(id="ref_ads_funnels_clips:ytm-x#1", doc_id="ref_ads_funnels_clips:ytm-x", kind="transcript", title="t", path="/nope", line_start=1,
                     line_end=1, text="x", quality="ok", corpus="ref_ads_funnels_clips", short=True)
    long = corpus.Chunk(**{**c.__dict__, "short": False})
    assert index.source_weight(c) < index.source_weight(long)
    assert kb_sources.fmt_mmss(65) == "01:05" and kb_sources.fmt_mmss(3725) == "1:02:05"

def test_lane_never_contacts_youtube_and_cron_is_throttled():
    root = Path(__file__).resolve().parents[1]
    src = (root / "operator_ai" / "youtube_mac.py").read_text() + (root / "scripts" / "kb_youtube_mac.py").read_text()
    for banned in ("urllib", "requests", "yt_dlp", "yt-dlp ", "playwright", "http://", "https://www.youtube.com/@"):
        assert banned not in src
    sh = (root / "scripts" / "kb_youtube_mac_cron.sh").read_text()
    assert "flock -n" in sh and "throttle.sh" in sh and "wait_resources" in sh and "_nice" in sh

def test_mac_tar_appledouble_and_xattr_headers_and_cumulative(lane):
    """Mac-built tars: '._*' AppleDouble companions (binary, even when named .vtt/.info.json), __MACOSX/, and LIBARCHIVE.xattr pax
    headers. Only real caption/JSON members are extracted; a later cumulative tar with the same captions changes nothing."""
    Y, drop, kb = lane
    apple = b"\x00\x05\x16\x07\x00\x02\x00\x00Mac OS X        " + b"\x00" * 64
    files = fixture_files()
    p = drop / "yt_mac.tar"
    with tarfile.open(p, "w", format=tarfile.PAX_FORMAT) as tf:
        for name, data in files.items():
            b = data.encode() if isinstance(data, str) else json.dumps(data).encode()
            ti = tarfile.TarInfo(name); ti.size = len(b); ti.pax_headers = {"LIBARCHIVE.xattr.com.apple.provenance": "AQIA"}
            tf.addfile(ti, io.BytesIO(b))
            d, _, base = name.rpartition("/")
            for junk in (f"{d}/._{base}", f"__MACOSX/{d}/._{base}"):
                ti = tarfile.TarInfo(junk); ti.size = len(apple); tf.addfile(ti, io.BytesIO(apple))
        ti = tarfile.TarInfo("flad/notes.txt"); ti.size = 3; tf.addfile(ti, io.BytesIO(b"abc"))     # not a caption: not extracted
    old = time.time() - 3600; os.utime(p, (old, old))
    extracted = []
    real_extract = tarfile.TarFile.extract
    def spy(self, member, *a, **k):
        extracted.append(member.name if hasattr(member, "name") else member); return real_extract(self, member, *a, **k)
    tarfile.TarFile.extract = spy
    try: res = Y.run(once_wait=0)
    finally: tarfile.TarFile.extract = real_extract
    assert len(res) == 1 and res[0][1]["videos"] == 4
    assert extracted and not any("/._" in n or n.startswith("._") or "__MACOSX" in n or n.endswith(".txt") for n in extracted)
    m = {r["id"]: r for r in kb_sources.read_manifest("ref_webinars")}
    assert m[f"ytm-{FLAD_ID}"]["status"] == "ok" and m[f"ytm-{FLAD_ID}"]["caption_lang"] == "en"    # one language per video
    assert not (kb / "youtube_mac" / "extract" / res[0][0][:12]).exists()                             # extract removed after ingest
    # cumulative: next tar holds the same captions plus nothing new -> nothing rewritten, no promote needed
    before = (kb / "ref_webinars" / "manifest.jsonl").read_text()
    make_tar(drop / "yt_mac_2.tar.gz", files)
    promoted = []
    res2 = Y.run(once_wait=0, after_each=lambda s, r: promoted.append(s))
    assert res2[0][1]["changed"] == 0 and res2[0][1]["unchanged"] == 3 and promoted == []
    assert (kb / "ref_webinars" / "manifest.jsonl").read_text() == before
