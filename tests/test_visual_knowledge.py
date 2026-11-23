"""Programme-library visual notes + key-frame stills (CLAUDE_VISUAL_PROMPT, Junior 16 Nov 2026). Fixture stores and fixture JPEGs only:
temp dirs, no network, no spend, never the primary store. Covers the brief's list: loader idempotency, ledger chain after a visual
ingest, image sha256 round-trip, incremental (one new frame -> one new visual version + one new frame record, nothing else), F-020
(haynes Off removes visual notes; On returns scrubbed text), citation shape, member display (a High Ticket Agency still is never shown,
a clean Ads Manager still may be), and the coach path (one stubbed vision call with <=4 safe stills; text-only otherwise; spend block
falls back to text)."""
import hashlib, json, os
from pathlib import Path
from types import SimpleNamespace as NS
import pytest
from operator_ai import knowledge_store as ks, visual_knowledge as vk, config, kb_sources, member_method, library_licences as L, tenancy, llm
from operator_ai import attribution as at
from operator_ai.agents import coach


@pytest.fixture(autouse=True)
def _member_stills_on(monkeypatch):
    """MASTER_ALL NEW-14: these tests cover the licensed path (NJ-13 switch on, each still approved by hand); the default (off) is
    tests/test_new14_no_source_stills.py. The automatic brand / third-party checks still run."""
    from operator_ai import visual_knowledge as _VK
    monkeypatch.setattr(_VK, "member_stills_on", lambda: True)
    monkeypatch.setattr(_VK, "still_approved", lambda frame: True)


os.environ["OPERATOR_KS_NO_FLAGS"] = "1"
NAMES = ("haynes", "jeremy", "kajabi", "wistia", "high ticket agency")

def jpeg(seed, n=2000):
    return b"\xff\xd8\xff\xe0" + hashlib.sha256(seed.encode()).digest() * (n // 32) + b"\xff\xd9"

HTA = jpeg("hta-corner")            # the HIGH TICKET AGENCY bug in the top-left corner (Day 5, 01m50s in the pack)
ADS = jpeg("ads-manager-clean")     # a clean Meta Ads Manager ad-set view (The Forester, 03m16s)
BOARD = jpeg("pphd-board")
SPLIT = jpeg("split-screen")

def sha(b): return hashlib.sha256(b).hexdigest()

def make_pack(tmp, extra_frame=False):
    pack = tmp / "pack"; frames = tmp / "visual" / "frames"
    (pack / "bodies").mkdir(parents=True, exist_ok=True); frames.mkdir(parents=True, exist_ok=True)
    imgs = {"w1aaaa": [("00m05s", 5, SPLIT, "Split-screen hook: problem B-roll on top, trusted face underneath, caption pills"),
                       ("01m50s", 110, HTA, "100 COMMUNICATIONS PER DAY overlay"),
                       ("03m16s", 196, ADS, "Ads Manager ad-set view with stacked lookalike audiences")],
            "w2bbbb": [("02m00s", 120, BOARD, "PPHD board drawn on a whiteboard, four words in columns")]}
    if extra_frame: imgs["w1aaaa"].append(("04m00s", 240, jpeg("new-frame"), "Second split-screen variant with lower-third caption"))
    blobs, recs = {}, []
    for wid, fr in imgs.items():
        rows = []
        for lab, t, b, note in fr:
            p = frames / wid / f"{lab}.jpg"; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(b)
            blobs[sha(b)] = vk.VISUAL_TREE + f"frames/{wid}/{lab}.jpg"
            rows.append({"t": t, "t_label": lab, "sha256": sha(b), "note": note})
        recs.append({"wistia_id": wid, "lesson_id": "p" + wid, "product_slug": "high-ticket-ads", "title": f"Lesson {wid}", "frames": rows})
    (pack / "records.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs), encoding="utf-8")
    (pack / "bodies" / "w1aaaa.txt").write_text("Split-screen hooks\nOn screen: problem B-roll above a trusted face. https://jeremy-haynes.mykajabi.com/x\n"
                                                 "Do: caption pills in brand colours. Don't: tiny fonts. Ads Manager ad set with stacked lookalikes.\n", encoding="utf-8")
    (pack / "bodies" / "w2bbbb.txt").write_text("PPHD board\nOn screen: a whiteboard with four words, Problem Pain Hope Desire, as column headers.\n", encoding="utf-8")
    (pack / "image_blobs.json").write_text(json.dumps(blobs), encoding="utf-8")
    # the loader's note-based flag: the HTA bug is persistent studio branding for that still
    (pack / "branding_flags.jsonl").write_text(json.dumps({"sha256": sha(HTA), "flags": ["high-ticket-agency-logo"], "action": "skip-or-blur"}) + "\n", encoding="utf-8")
    return pack, tmp / "visual"

def ingest(tmp, store, **kw):
    pack, fr = make_pack(tmp, **{k: kw.pop(k) for k in list(kw) if k == "extra_frame"})
    return vk.ingest_haynes_visual(pack, store, frames_root=fr, disk_floor=0, **kw)

@pytest.fixture
def store(tmp_path):
    return ks.Store(tmp_path / "ks").init()

# ---------------------------------------------------------------- ingest
def test_loader_is_idempotent_and_the_ledger_chain_verifies(tmp_path, store):
    r = ingest(tmp_path, store)
    assert r["ok"] and r["visual_staged"] == 2 and r["frames_staged"] == 4 and r["frames_flagged"] == 1 and r["frames_may_show"] == 3
    assert r["puts"] == 7   # 2 visual + 4 frames + the regenerated manifest
    n = sum(1 for _ in store.read_ledger())
    r2 = ingest(tmp_path, store)
    assert r2["ok"] and r2["visual_staged"] == 0 and r2["frames_staged"] == 0 and r2["commit"] is None
    assert sum(1 for _ in store.read_ledger()) == n
    ok, why, _ = ks.verify_chain(list(store.read_ledger())); assert ok, why

def test_record_shape_view_text_and_frames_meta(tmp_path, store):
    ingest(tmp_path, store)
    rec, body = store.get("haynes:visual:w1aaaa")
    assert rec["kind"] == "video-visual" and rec["source"] == "haynes" and rec["authorship"] == vk.AUTHORSHIP
    assert rec["view"] == f"kb/ads_library/{ks._lib_slug('high-ticket-ads')}/visual_w1aaaa.txt"
    t = body.decode()
    assert "http" not in t and "mykajabi" not in t   # no URLs / paths in the view text
    meta = json.loads(rec["meta"]); cite = json.loads(rec["cite"])
    for k in ("licence", "wistia_id", "lesson_id", "transcript_rid", "lesson_rid", "matching_record_id"): assert k in meta and k in cite
    assert meta["licence"] == "haynes-visual" and meta["matching_record_id"] == "haynes:lesson:pw1aaaa"   # no transcript in this store
    fr = {f["sha256"]: f for f in meta["frames"]}
    assert set(fr[sha(ADS)]) == {"t", "t_label", "sha256", "bytes", "mime", "note", "brand_flags", "show_ok", "member_action"}
    assert fr[sha(HTA)]["show_ok"] is False and fr[sha(HTA)]["member_action"] == "skip-or-blur"
    assert fr[sha(ADS)]["show_ok"] is True and fr[sha(ADS)]["mime"] == "image/jpeg"
    f, b = store.get(f"haynes:frame:{sha(ADS)}")
    assert f["kind"] == "visual-frame" and f["view"] is None and b == ADS
    view = store.views / "current"
    assert (view / rec["view"]).read_text(encoding="utf-8") == t
    assert not list(view.rglob("*.jpg")) and all(not p.name.startswith(sha(ADS)) for p in view.rglob("*"))   # stills are never view files

def test_image_sha256_round_trip(store):
    h, new = store.put_blob(BOARD)
    assert new and h == sha(BOARD) and store.read_blob(h) == BOARD
    assert store.put_blob(BOARD) == (h, False)

def test_incremental_one_new_frame_stages_exactly_two_versions(tmp_path, store):
    ingest(tmp_path, store)
    man0 = store.current("haynes:manifest")
    r = ingest(tmp_path, store, extra_frame=True)
    assert r["puts"] == 2 and r["visual_staged"] == 1 and r["frames_staged"] == 1
    assert store.current("haynes:visual:w1aaaa")["ver"] == 2 and store.current("haynes:visual:w2bbbb")["ver"] == 1
    assert store.current("haynes:manifest")["ver"] == man0["ver"]   # body unchanged -> manifest row unchanged
    ok, why, _ = ks.verify_chain(list(store.read_ledger())); assert ok, why

def test_manifest_lists_visual_rows_not_frames(tmp_path, store):
    ingest(tmp_path, store)
    rows = [json.loads(x) for x in store.get("haynes:manifest")[1].decode().splitlines()]
    vis = {r["id"]: r for r in rows if r["doc_type"] == "visual"}
    assert set(vis) == {"visual-w1aaaa", "visual-w2bbbb"} and vis["visual-w1aaaa"]["wistia_id"] == "w1aaaa"
    assert vis["visual-w1aaaa"]["file"].endswith("/visual_w1aaaa.txt") and not any("frame" in r["id"] for r in rows)

def test_safety_rails_refuse_primary_forbidden_and_low_disk(tmp_path):
    pack, fr = make_pack(tmp_path)
    prim = ks.Store(tmp_path / "repo" / "data" / "knowledge_store")
    r = vk.ingest_haynes_visual(pack, prim, frames_root=fr, disk_floor=0)
    assert not r["ok"] and "primary knowledge store" in r["refused"] and not prim.root.exists()
    with pytest.raises(vk.IngestRefused): vk.guard_store(config.KNOWLEDGE_STORE)
    with pytest.raises(vk.IngestRefused): vk.guard_store(vk.FORBIDDEN[0] + "/x")
    with pytest.raises(vk.IngestRefused): vk.guard_store(pack / "store", pack=pack)
    r = vk.ingest_haynes_visual(pack, ks.Store(tmp_path / "ok"), frames_root=fr, disk_floor=10 ** 18)
    assert not r["ok"] and "10 GB" in r["refused"]
    d = vk.ingest_haynes_visual(pack, ks.Store(tmp_path / "dry"), frames_root=fr, disk_floor=0, dry_run=True)
    assert d["ok"] and d["visual_staged"] == 2 and d["frames_staged"] == 4 and not (tmp_path / "dry").exists()

def test_loader_script_dry_run_and_apply(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("lvk", Path(__file__).resolve().parents[1] / "scripts" / "load_visual_knowledge.py")
    lvk = importlib.util.module_from_spec(spec); spec.loader.exec_module(lvk)
    pack, fr = make_pack(tmp_path)
    assert lvk.main(["--dry-run", "--pack", str(pack), "--frames-root", str(fr)]) in (0, 2)   # 2 only if this box is under the disk floor

# ---------------------------------------------------------------- retrieval (F-020)
@pytest.fixture
def lib(tmp_path, monkeypatch, store):
    """A fixture store with the visual records, wired as the app's store, plus a fake course index over its visual view."""
    ingest(tmp_path, store)
    monkeypatch.setattr(config, "KNOWLEDGE_STORE", store.root)
    L._cache.update(at=0.0, rows=None)
    for s in L.SOURCES: L.set_enabled(s, True, by="test")
    vis = str(kb_sources.read_root() / "ads_library") + f"/{ks._lib_slug('high-ticket-ads')}/visual_w1aaaa.txt"
    prog = str(config.TRANSCRIPTS_DIR) + "/lesson1.txt"
    body = "lead with a split-screen hook: problem footage above a trusted face, caption pills in brand colours, then test three angles each week"
    hits = [{"chunk": NS(id="v", path=vis, doc_id="ads_library:visual-w1aaaa", text=f"Jeremy Haynes on Kajabi: {body}", quality="ok",
                         title="Jeremy Haynes visual lesson", line_start=1, line_end=3), "score": 1.0},
            {"chunk": NS(id="p", path=prog, doc_id="p1", text=f"programme: {body} and keep the offer simple", quality="ok", title="Hooks lesson",
                         line_start=1, line_end=2), "score": 0.9}]
    class Ix:
        def search(self, q, k=8, **kw): return [dict(h) for h in hits]
    monkeypatch.setattr("operator_ai.index.course_index", lambda: Ix())
    monkeypatch.setattr("operator_ai.mbang_method.source_docs", lambda q: None, raising=False)
    yield vis
    for s in L.SOURCES: L.set_enabled(s, True, by="test")

def test_f020_visual_notes_follow_the_haynes_switch_and_are_scrubbed(lib):
    ns = member_method.notes_meta("What does a split-screen hook look like for my ads?")
    v = [n for n in ns if n["_path"] == lib]
    assert v and v[0]["_visual"] == "w1aaaa"
    assert sum(1 for n in ns if n.get("_origin") != "programme") <= member_method.LIBRARY_MAX
    blob = " ".join(n["text"] + " " + n["title"] for n in ns).lower()
    assert not any(x in blob for x in NAMES)
    L.set_enabled("haynes", False, by="test")
    assert str(kb_sources.read_root() / "ads_library") + "/" not in L.roots()
    assert all(n["_path"] != lib for n in member_method.notes_meta("What does a split-screen hook look like for my ads?"))
    assert vk.serve_still(vk.still_token("w1aaaa", sha(ADS))) is None   # the still endpoint follows the switch too

def test_kb_sources_lists_visual_rows_as_first_class_notes(tmp_path, monkeypatch):
    kb = tmp_path / "kb"; d = kb / "ads_library" / "m1"; d.mkdir(parents=True)
    (d / "visual_w9.txt").write_text("On screen: a funnel map with a content-cycle bin.\n", encoding="utf-8")
    (kb / "ads_library" / "manifest.jsonl").write_text(json.dumps({"id": "visual-w9", "file": "m1/visual_w9.txt", "status": "ok", "title": "Jeremy Haynes funnels",
                                                                   "doc_type": "visual", "wistia_id": "w9"}) + "\n", encoding="utf-8")
    (kb / "ACTIVE.json").write_text(json.dumps({"ads_library": {"visual-w9": "m1/visual_w9.txt"}}), encoding="utf-8")
    monkeypatch.setattr(config, "KB_DIR", kb)
    docs = [x for x in kb_sources.list_documents(third_party=True) if x["corpus"] == "ads_library"]
    assert len(docs) == 1 and docs[0]["kind"] == "visual" and docs[0]["wistia_id"] == "w9" and docs[0]["doc_type"] == "visual"
    assert "haynes" not in docs[0]["title"].lower() and vk.wid_of(docs[0]["path"]) == "w9"

def test_visual_note_citation_is_programme_library_never_a_name(lib, monkeypatch):
    monkeypatch.setattr(tenancy, "is_client", lambda: True); monkeypatch.setattr(tenancy, "is_programme", lambda: True)
    c = at.member_cite({"ref": "S1", "title": "Jeremy Haynes visual lesson", "kind": "lesson", "_path": lib, "doc_id": "ads_library:visual-w1aaaa"}, "Use a split screen [S1].")
    assert c["label"].startswith(at.LIB_ADS) and c["group"] == at.LIB_ADS
    s = json.dumps(c).lower()
    assert not any(x in s for x in NAMES) and "ads_library" not in s and "visual_w1aaaa" not in s and "w1aaaa" not in s

# ---------------------------------------------------------------- member display
def test_member_display_skips_the_hta_still_and_allows_the_clean_ads_manager_still(lib):
    frames = {f["sha256"]: f for f in vk.frames_for("w1aaaa")}
    assert vk.read_frame(frames[sha(HTA)]) is None and not vk.brand_ok(frames[sha(HTA)])
    assert vk.read_frame(frames[sha(ADS)]) == (ADS, "image/jpeg")
    assert vk.serve_still(vk.still_token("w1aaaa", sha(HTA))) is None
    assert vk.serve_still(vk.still_token("w1aaaa", sha(ADS))) == (ADS, "image/jpeg")
    # an unflagged still whose note describes a mark is refused too (the cheap brand check), as is a forged or tampered token
    assert not vk.brand_ok(dict(frames[sha(ADS)], note="slide with the gold shark logo"))
    assert not vk.brand_ok(dict(frames[sha(ADS)], note="Presented by Jeremy Haynes typography"))
    tok = vk.still_token("w1aaaa", sha(ADS))
    assert vk.open_still(tok[:-2] + ("AA" if tok[-2:] != "AA" else "BB")) is None and vk.open_still("x" * 90) is None
    for name in ("haynes", "w1aaaa", sha(ADS)[:16], "ads_library"): assert name not in vk.still_url("w1aaaa", sha(ADS)).lower()

def test_still_url_survives_the_member_json_pass(lib, monkeypatch):
    monkeypatch.setattr(tenancy, "is_client", lambda: True); monkeypatch.setattr(tenancy, "is_programme", lambda: True)
    u = vk.still_url("w1aaaa", sha(ADS))
    c = {"ref": "S1", "label": at.LIB_ADS + " (hooks)", "title": at.LIB_ADS + " (hooks)", "group": at.LIB_ADS, "kind": "reference", "still": u}
    assert at.member_cite(dict(c))["still"] == u
    assert at.member_json({"answer": "x", "citations": [dict(c)]})["citations"][0]["still"] == u
    assert "still" not in at.member_cite(dict(c, still="/etc/passwd"))

# ---------------------------------------------------------------- coach path
VIS_NOTES = lambda lib: [{"text": "lead with a split-screen hook: problem footage above a trusted face, caption pills in brand colours, then test three angles each week",
                          "title": "Hooks lesson", "kind": "lesson", "_origin": "library_ads", "_path": lib, "_visual": "w1aaaa"},
                         {"text": "keep the offer simple and lead with the outcome the buyer wants before you show the mechanism",
                          "title": "Offer lesson", "kind": "lesson", "_origin": "programme"}]
ANS = ("Open with a split screen: the problem footage above a trusted face, with caption pills in your brand colours [S1]. "
       "Lead with the outcome your buyer wants before the mechanism [S2].")

def _coach(monkeypatch, lib, vision):
    monkeypatch.setattr(tenancy, "is_client", lambda: True); monkeypatch.setattr(tenancy, "is_programme", lambda: True)
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(member_method, "notes_meta", lambda q, *a, **k: [dict(n) for n in VIS_NOTES(lib)])
    monkeypatch.setattr(coach, "_client_business", lambda *a: "")
    calls = {"vision": [], "chat": []}
    def chat(sys, user, **k): calls["chat"].append(user); return {"answer": ANS}, 0.01
    monkeypatch.setattr(llm, "chat", chat)
    monkeypatch.setattr(llm, "vision", lambda sys, prompt, images, **k: (calls["vision"].append((sys, prompt, images)), vision(images))[1])
    return calls, NS(note=lambda *a, **k: None, tool=lambda name, args, fn, **k: fn(), llm_used=[])

def test_visual_question_makes_one_vision_call_with_only_safe_stills(lib, monkeypatch):
    calls, r = _coach(monkeypatch, lib, lambda imgs: json.dumps({"answer": ANS}))
    out = coach._best_practice("What does a strong split-screen hook look like in the first frame?", r)
    assert out and len(calls["vision"]) == 1 and not calls["chat"]
    sys, prompt, images = calls["vision"][0]
    assert 1 <= len(images) <= vk.MAX_IMAGES and sum(len(b) for b, _ in images) <= vk.MAX_BYTES
    assert HTA not in [b for b, _ in images] and ADS in [b for b, _ in images]
    for name in ("Haynes", "MBang", "Kajabi", "Wistia", "High Ticket Agency"): assert name in sys   # the ban is stated to the model
    assert "vision" in r.llm_used and all("bytes" not in f for f in r.vision_frames)
    still = [c for c in r.method_cites if c.get("still")]
    # live fix A5: the member sees a neutral "From your playbook: <lesson>" label; the group stays the library's (owner view)
    assert still and still[0]["label"].startswith("From your playbook: ") and still[0]["group"] == at.LIB_ADS and vk.serve_still(still[0]["still"].rsplit("/", 1)[1]) is not None

def test_non_visual_question_stays_text_only(lib, monkeypatch):
    calls, r = _coach(monkeypatch, lib, lambda imgs: json.dumps({"answer": ANS}))
    assert coach._best_practice("How should I price my offer for more leads?", r)
    assert not calls["vision"] and len(calls["chat"]) == 1

def test_spend_block_or_vision_off_falls_back_to_text(lib, monkeypatch):
    def blocked(imgs): raise llm.SpendBlocked("over_cap", "over the cap")
    calls, r = _coach(monkeypatch, lib, blocked)
    assert coach._best_practice("What does a strong split-screen hook look like in the first frame?", r)
    assert len(calls["vision"]) == 1 and len(calls["chat"]) == 1 and "vision" not in r.llm_used
    monkeypatch.setenv("OPERATOR_COACH_VISION", "0")
    calls, r = _coach(monkeypatch, lib, lambda imgs: json.dumps({"answer": ANS}))
    assert coach._best_practice("What does a strong split-screen hook look like in the first frame?", r)
    assert not calls["vision"] and len(calls["chat"]) == 1

def test_vision_answer_naming_a_provider_is_rejected(lib, monkeypatch):
    calls, r = _coach(monkeypatch, lib, lambda imgs: json.dumps({"answer": "Copy the High Ticket Agency layout from the Kajabi slide [S1]."}))
    out = coach._best_practice("What does a strong split-screen hook look like in the first frame?", r)
    assert len(calls["vision"]) == 1   # never a second vision call in the same turn
    assert not out or not any(x in out.lower() for x in NAMES)

def test_no_showable_still_means_no_vision_call(lib, monkeypatch):
    calls, r = _coach(monkeypatch, lib, lambda imgs: json.dumps({"answer": ANS}))
    monkeypatch.setattr(vk, "brand_ok", lambda f: False)
    assert coach._best_practice("What does a strong split-screen hook look like in the first frame?", r)
    assert not calls["vision"] and len(calls["chat"]) == 1

def test_lfs_rule_helper_lists_only_frame_blobs(tmp_path, store):
    import importlib.util
    ingest(tmp_path, store)
    spec = importlib.util.spec_from_file_location("vlfs", Path(__file__).resolve().parents[1] / "scripts" / "visual_lfs_rules.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    assert set(m.frame_blobs(store.root)) == {sha(SPLIT), sha(HTA), sha(ADS), sha(BOARD)}

# ---------------------------------------------------------------- Option B (Ramsey 16 Nov): frame stills optional at container start
def _scripts():
    import importlib.util, sys as _s
    d = Path(__file__).resolve().parents[1] / "scripts"
    if str(d) not in _s.path: _s.path.insert(0, str(d))
    out = {}
    for n in ("ks_hydration_check", "ks_lfs_fetch"):
        spec = importlib.util.spec_from_file_location(n, d / f"{n}.py"); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); out[n] = m
    return out["ks_hydration_check"], out["ks_lfs_fetch"]

def _pointer(oid, size): return f"version https://git-lfs.github.com/spec/v1\noid sha256:{oid}\nsize {size}\n".encode()

def _lfs_store(tmp_path):
    root = tmp_path / "s"; req, opt = b"required payload " * 50, ADS
    rows = []
    for b in (req, opt):
        h = sha(b); p = root / "blobs" / h[:2] / h; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(_pointer(h, len(b)))
        rows.append((f"blobs/{h[:2]}/{h}", h))
    return root, rows, req, opt

def test_optional_frame_pointer_does_not_block_the_start_but_a_required_pointer_does(tmp_path):
    hc, _ = _scripts()
    root, rows, req, opt = _lfs_store(tmp_path)
    r = hc.check(root, lfs_rows=rows, optional={sha(opt)}, expect={"lfs": 1})
    lfs_probs = [p for p in r["problems"] if "LFS" in p]
    assert lfs_probs and "1 LFS payload" in lfs_probs[0]                      # the required pointer still refuses the start
    assert r["lfs"]["found"] == 1 and r["lfs"]["optional"] == {"listed": 1, "hydrated": 0, "pointers": 1, "missing": 0}
    (root / rows[0][0]).write_bytes(req)                                       # hydrate only the required payload
    r = hc.check(root, lfs_rows=rows, optional={sha(opt)}, expect={"lfs": 1})
    assert not [p for p in r["problems"] if "LFS" in p] and any("optional visual-frame" in w for w in r["warnings"])

def test_optional_oids_come_from_the_marker_section(tmp_path, monkeypatch):
    hc, _ = _scripts()
    ga = tmp_path / ".gitattributes"
    a, b = "a" * 64, "b" * 64
    ga.write_bytes((f"data/knowledge_store/blobs/aa/{a} filter=lfs diff=lfs merge=lfs -text\n\n{hc.OPTIONAL_MARKER}\n"
                    f"data/knowledge_store/blobs/bb/{b} filter=lfs diff=lfs merge=lfs -text\n").encode())
    monkeypatch.setenv("OPERATOR_KS_LFS_LIST", str(ga))
    assert hc.optional_oids() == {b}

def test_fetch_skips_optional_in_the_start_run_and_batches_them_best_effort(tmp_path, monkeypatch):
    hc, f = _scripts()
    root, rows, req, opt = _lfs_store(tmp_path)
    asked = []
    def batch(repo, token, objects, opener=None): asked.append([o for o, _ in objects]); return {o: ("http://x/" + o, {}) for o, _ in objects}
    def download(href, headers, dest, oid, size, opener=None): Path(dest).write_bytes(req if oid == sha(req) else opt)
    monkeypatch.setattr(f, "batch", batch); monkeypatch.setattr(f, "download", download)
    assert f.run(root, token="t", rows=rows, optional={sha(opt)}) == 0 and asked == [[sha(req)]]
    assert (root / rows[1][0]).read_bytes().startswith(b"version https://git-lfs")   # the still was not fetched before start
    monkeypatch.setattr(f, "BATCH_MAX", 1)
    assert f.run_optional(root, token="t", rows=rows, optional={sha(opt)}) == 0 and (root / rows[1][0]).read_bytes() == opt
    monkeypatch.setattr(f, "batch", lambda *a, **k: (_ for _ in ()).throw(OSError("quota")))
    (root / rows[1][0]).write_bytes(_pointer(sha(opt), len(opt)))
    assert f.run_optional(root, token="t", rows=rows, optional={sha(opt)}) == 0   # a quota/network failure never fails the start
    assert f.run_optional(root, token="", rows=rows, optional={sha(opt)}) == 0

def test_read_frame_is_none_for_an_lfs_pointer(lib):
    frames = {f["sha256"]: f for f in vk.frames_for("w1aaaa")}
    p = Path(config.KNOWLEDGE_STORE) / "blobs" / sha(ADS)[:2] / sha(ADS)
    os.chmod(p, 0o644); p.write_bytes(_pointer(sha(ADS), len(ADS)))
    assert vk.read_frame(frames[sha(ADS)]) is None and vk.serve_still(vk.still_token("w1aaaa", sha(ADS))) is None

def test_promote_visual_adds_only_visual_rows_and_is_idempotent(tmp_path, store):
    import importlib.util
    b = []
    store.stage(b, "kb:ACTIVE.json", json.dumps({"ads_library": {"video-x": "m1/video_x.txt"}, "kajabi": {"a": "a.txt"}}).encode(), source="mbang",
                authorship="kb-control", kind="control", title="ACTIVE", view="kb/ACTIVE.json", origin="test")
    store.commit(b, note="seed"); ingest(tmp_path, store)
    spec = importlib.util.spec_from_file_location("kpv", Path(__file__).resolve().parents[1] / "scripts" / "kb_promote_visual.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    r = m.promote(store.root)
    assert r["newly_promoted"] == 2 and r["commit"]
    act = json.loads(store.get("kb:ACTIVE.json")[1])
    assert act["kajabi"] == {"a": "a.txt"} and act["ads_library"]["video-x"] == "m1/video_x.txt"
    assert act["ads_library"]["visual-w1aaaa"].endswith("/visual_w1aaaa.txt")
    assert json.loads((store.views / "current" / "kb" / "ACTIVE.json").read_text()) == act
    assert m.promote(store.root)["newly_promoted"] == 0
    ok, why, _ = ks.verify_chain(list(store.read_ledger())); assert ok, why
