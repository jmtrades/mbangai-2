"""attribution-v1: one MBang AI voice for members, honest labels, true provenance kept for the owner.
- the library author's SOPs / corpora are labelled "Programme library: High-ticket ads playbook", never "MBang programme";
- member JSON (stored chat cards, coaching/critique-shaped payloads) carries no outside name, platform name, slug, path or file;
- previews are <= 15 words; the owner-only verification view shows the real path/corpus; members get 403 there;
- the built bundle (if present) ships no outside name as literal text."""
import json, re, time
from pathlib import Path
import pytest
from operator_ai import attribution as at, config, db, tenancy, kb_sources
from tests.exec_fakes import net, OWNER  # noqa: F401
from tests.test_api_exec import app, P, PW  # noqa: F401
from tests.test_owner_command import boss, owner  # noqa: F401

LIB_AUTHOR = kb_sources.CORPORA[kb_sources.LIBRARY]["author"]
BANNED_KEYS = {"file", "path", "doc_id", "chunk_id", "lines", "method", "provenance", "licence", "_path", "_origin", "_lines", "corpus", "score", "layer"}
RAW_LIB = {"ref": "S1", "chunk_id": "ads_library:video-x#3", "doc_id": "ads_library:video-x", "kind": "transcript", "title": "High-ticket ads method · reference 2684",
           "file": "kb/ads_library/m1/video_x.txt", "path": "/workspace/operator-ai/data/knowledge_store/views/current/kb/ads_library/m1/video_x.txt", "lines": "1-9",
           "quote": "Like let me show you how the commissions work and why the closer gets paid on show rate", "method": "High-ticket ads method",
           "provenance": "source_unconfirmed", "licence": "licence_pending", "layer": "enrichment", "score": 0.7}
RAW_OWN = {"ref": "S2", "title": "Kajabi lesson: The Value Driven Follow up · at 3:10", "file": "refs/programme_kajabi/videos/sales_07_the-value-driven-follow-up/breakdown.md",
           "line": 4, "at": "3:10", "quote": "Selfish follow-up is everywhere and nobody responds to it."}
ANSWER = "Run every creative in its own ad set so each one gets a fair test [S1]. Follow up with value, not a bare check-in [S2]."

def _banned_text(s):
    low = s.lower()
    hits = at.leaks(s) + [w for w in ("kajabi", "ads_library", "/workspace", "refs/", "high-ticket ads method") if w in low]
    if LIB_AUTHOR: hits += [p for p in LIB_AUTHOR.lower().split() if re.search(rf"\b{re.escape(p)}\b", low)]
    return sorted(set(hits))

def _keys(o, acc=None):
    acc = set() if acc is None else acc
    if isinstance(o, dict):
        for k, v in o.items(): acc.add(k); _keys(v, acc)
    elif isinstance(o, list):
        for v in o: _keys(v, acc)
    return acc

# ---------- classification ----------
def test_library_sops_never_labelled_as_programme():
    sops = Path(config.SOPS_DIR)
    if not sops.exists(): pytest.skip("no SOP dir in this environment")
    table = {r["id"]: r for r in at.sources_table() if r["kind"] == "SOP"}
    by_author = [s for s, r in table.items() if r["byline"] and LIB_AUTHOR.split()[-1].lower() in r["byline"].lower()]
    assert by_author, "expected SOPs presented by the library author"
    for s in by_author: assert table[s]["origin"] == "library_ads", s
    for s in ("thunderdome", "hammer_them", "venus_fly_trap", "if_this_then_that"):
        if s in table: assert table[s]["member_label"] == at.LIB_ADS, s
    for s in ("show_rate_sales_guide", "cold_video_pitch", "mastering_vsls"):
        if s in table: assert table[s]["origin"] == "programme", s
    for s in ("boron_letters", "cashvertising", "breakthrough_advertising"):
        if s in table: assert table[s]["origin"] == "library_ref", s

def test_corpus_origins():
    assert at.corpus_origin(kb_sources.LIBRARY) == "library_ads"
    for cid, m in kb_sources.CORPORA.items():
        o = at.corpus_origin(cid)
        if m.get("author") == LIB_AUTHOR: assert o == "library_ads", cid
        if o == "programme": assert m.get("author") != LIB_AUTHOR

def test_unknown_defaults_to_library_not_programme():
    assert at.origin_of("", "", "Some untitled note") == "library_ref"
    assert at.origin_of("sops/thunderdome.txt") == "library_ads"

# ---------- member shape ----------
def test_member_cite_shape_and_preview_cap():
    lib, own = at.member_items([RAW_LIB, RAW_OWN], ANSWER)
    assert lib["group"] == at.LIB_ADS and lib["label"].startswith(at.LIB_ADS) and "MBang programme" not in lib["label"]
    assert own["label"].startswith(("MBang programme, ", "Programme, ")) and own["label"].endswith("3:10")
    for c in (lib, own):
        assert not (set(c) & BANNED_KEYS), c
        assert len((c.get("preview") or "").rstrip("…").split()) <= at.PREVIEW_WORDS
        assert not _banned_text(json.dumps(c)), c
    assert "commissions" not in (lib.get("preview") or "")          # library previews never carry the source's words
    assert "fair test" not in (lib.get("preview") or "")            # fix 13 Nov: nor a span of the generated answer
    assert "in our own words" not in json.dumps(lib) and not lib["quote_verified"]   # fix prompt v2: no made-up preview

def test_member_json_on_payload_shapes():
    payload = {"answer": ANSWER, "citations": [RAW_LIB, RAW_OWN],
               "line_fixes": [{"line": 1, "cites": [{"file": "sops/thunderdome.txt", "line": 3, "quote": "x " * 40, "title": "Thunder Dome SOP"}]}],
               "rules": [{"rule": "r", "source": {"file": "course/rulebook.md", "line": 28, "quote": "Make every follow-up add value", "title": "Programme rulebook (course)"}}],
               "note": "see kb/ads_library/m1/video_x.txt from Kajabi", "events": [{"t": "card", "kind": "sources", "items": [RAW_LIB]}]}
    out = json.loads(at.member_text(json.dumps(payload)))
    assert not _banned_text(json.dumps(out)), _banned_text(json.dumps(out))
    assert not (_keys(out) & (BANNED_KEYS - {"line"}))
    assert out["line_fixes"][0]["cites"][0]["group"] == at.LIB_ADS
    assert out["rules"][0]["source"]["group"].endswith("programme") or out["rules"][0]["source"]["group"] == "Programme"

def test_non_citation_json_untouched():
    o = {"items": [{"title": "My funnel", "url": "https://x.example/a", "path": "/deliverables/3", "score": 7}]}
    assert json.loads(at.member_text(json.dumps(o))) == o

# ---------- end to end: member view vs owner view ----------
def test_member_thread_clean_and_owner_sees_truth(app, boss):
    c, tid = owner(app)
    me = c.get("/api/me").json(); uname = (me.get("user") or me).get("username")
    with tenancy.use(tid):
        th = db.x("INSERT INTO threads(username,title,created,updated,source) VALUES(?,?,?,?,?)", (uname, "QA", time.time(), time.time(), "agent"))
        db.x("INSERT INTO messages(thread_id,role,text,meta,created) VALUES(?,?,?,?,?)", (th, "user", "how do I test creatives?", "{}", time.time() - 2))
        meta = {"status": "done", "events": [{"t": "card", "kind": "sources", "items": [RAW_LIB, RAW_OWN], "covered": "yes"}]}   # a pre-v1 stored card
        db.x("INSERT INTO messages(thread_id,role,text,meta,created) VALUES(?,?,?,?,?)", (th, "assistant", ANSWER, json.dumps(meta), time.time()))
        at.record("chat", f"{th}:test", [RAW_LIB, RAW_OWN], ANSWER)
    r = c.get(f"/api/mbang/agent/threads/{th}"); assert r.status_code == 200, r.text
    assert not _banned_text(r.text), _banned_text(r.text)
    assert not (_keys(r.json()) & BANNED_KEYS)
    assert at.LIB_ADS not in r.text and '"kind": "sources"' not in r.text   # live-fixes-4: a member is never told which lesson advice comes from: the old stored card is gone too
    for path in ("/api/owner/attribution/sources", f"/api/owner/attribution/{tid}"):
        assert c.get(path).status_code in (401, 403, 404), path      # members never see the verification view
    v = boss.get(f"/api/owner/attribution/{tid}"); assert v.status_code == 200, v.text
    e = v.json()["entries"][0]
    truth = e["pairs"][0]["true_source"]
    assert truth["path"].endswith("kb/ads_library/m1/video_x.txt") and truth["corpus"] == kb_sources.LIBRARY and truth["author"] == LIB_AUTHOR
    assert e["pairs"][0]["member_sees"]["group"] == at.LIB_ADS and e["member_leaks"] == []
    s = boss.get("/api/owner/attribution/sources").json()
    assert any(r_["id"] == kb_sources.LIBRARY and r_["origin"] == "library_ads" for r_ in s["rows"])

# ---------- built bundle ----------
def test_bundle_has_no_outside_names():
    dist = Path(config.ROOT) / "web" / "dist" / "assets"
    js = list(dist.glob("*.js")) if dist.exists() else []
    if not js: pytest.skip("no built bundle here")
    words = [w.lower() for w in LIB_AUTHOR.split()] + ["kajabi", "fladlien"]
    for f in js:
        low = f.read_text(errors="ignore").lower()
        for w in words: assert not re.search(rf"\b{re.escape(w)}\b", low), (f.name, w)


def test_label_prefix_and_marker_preview():
    from operator_ai import attribution as a
    assert a.clean_title("MBang's programme: Outcome Based Offer Creation") == "Outcome Based Offer Creation"
    assert a.clean_title("[course author] programme, Outcome Based") == "Outcome Based"
    ans = "Aim for 3-5 qualified leads a day.\n[S2]\nKeep winners in the same campaign. [S3]"
    assert a.preview_from_answer(ans, "S2").startswith("Aim for 3-5 qualified leads")
    assert a.preview_from_answer(ans, "S3").startswith("Keep winners")
    for n in a.GROUP_NOTE.values():
        assert "the MBang programme" not in n and "MBang's" not in n   # these phrasings get rewritten by the downstream name nets


def test_prescrubbed_chat_card_is_programme():
    from operator_ai import attribution as a
    c = a.member_cite({"ref": "S2", "title": "[course author] programme, Fulfillment Structure and Client Launch Roadmap, 0:18:02"}, "Cut the gap to 48 hours. [S2]")
    assert c["group"] == a.PROGRAMME and c["at"] == "0:18:02"
    assert c["label"] == "MBang programme, Fulfillment Structure and Client Launch Roadmap, 0:18:02"
    assert "[course author]" not in str(c)


def test_web_source_has_no_outside_names():
    """Source-level twin of the bundle check (no build needed): every screen, owner-only chunks included."""
    src = Path(config.ROOT) / "web" / "src"
    words = [w.lower() for w in LIB_AUTHOR.split()] + ["kajabi", "fladlien"]
    for f in list(src.rglob("*.ts")) + list(src.rglob("*.tsx")):
        low = f.read_text(errors="ignore").lower()
        for w in words: assert not re.search(rf"\b{re.escape(w)}\b", low), (f.name, w)


def test_owner_workspace_student_json_net(monkeypatch):
    """Students on the owner workspace get the member JSON net (path/slug/outside names out); owner/coach sessions are untouched."""
    import asyncio, json as _j
    from starlette.responses import StreamingResponse
    from operator_ai import app as A
    roles = {A.db.tok_hash("tok-student"): "student", A.db.tok_hash("tok-owner"): "owner"}   # F-013: sessions are looked up by hash
    monkeypatch.setattr(A.db, "q", lambda sql, args, one=False: {"role": roles.get(args[0], "")})
    A._ROLE_CACHE.clear()
    assert A._student_session("tok-student") is True and A._student_session("tok-owner") is False and A._student_session("") is False
    payload = {"citations": [{"ref": "S1", "title": "Thunderdome testing", "file": "sops/thunderdome_campaign.md", "quote": "x " * 50}],
               "note": f"from {LIB_AUTHOR}'s High-ticket ads method"}
    async def run():
        r = StreamingResponse(iter([_j.dumps(payload).encode()]), media_type="application/json")
        out = await A._student_json(r)
        return out.body.decode()
    txt = asyncio.run(run())
    low = txt.lower()
    for w in [w.lower() for w in LIB_AUTHOR.split()] + ["sops/", "thunderdome_campaign", "high-ticket ads method"]: assert w not in low, w
    assert _j.loads(txt)["citations"] == []   # live-fixes-4: no lesson citation reaches a student either
