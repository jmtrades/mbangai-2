"""F-020: licence table + per-source kill switch for the programme library in member answers (library_licences.py).
Junior stated on 14 Nov 2026 that MBang and Jeremy Haynes gave permission for all their transcripts and Kajabi modules. Members
never see source names or authors; citations read as the programme's own lessons; the kb_scope='course' guard is unchanged."""
from types import SimpleNamespace as NS
import pytest
from operator_ai import library_licences as L, member_method, tenancy, config, kb_sources, attribution as at

NAMES = ("haynes", "jeremy", "mbang", "fladlien")

@pytest.fixture(autouse=True)
def _fresh():
    L._cache.update(at=0.0, rows=None)
    for s in L.SOURCES: L.set_enabled(s, True, by="test")
    yield
    for s in L.SOURCES: L.set_enabled(s, True, by="test")

def test_both_sources_seeded_with_the_owner_stated_grant():
    st = {x["source"]: x for x in L.state()["sources"]}
    assert set(st) == {"mbang", "haynes"}
    for x in st.values():
        assert x["grant_basis"] == "owner-stated written permission 14 Nov 2026" and x["granted_on"] == "2026-11-14" and x["enabled"] is True

def test_kill_switch_removes_a_source_from_member_roots():
    lib = str(kb_sources.read_root() / "ads_library") + "/"
    assert lib in L.roots() and str(config.TRANSCRIPTS_DIR) in L.roots()
    L.set_enabled("haynes", False, by="test")
    assert lib not in L.roots() and str(config.TRANSCRIPTS_DIR) in L.roots() and not L.licensed("haynes")
    L.set_enabled("mbang", False, by="test")
    assert L.roots() == ()
    assert L.source_of(lib + "x.txt") == "haynes" and L.source_of(str(config.SOPS_DIR) + "/a.txt") == "mbang" and L.source_of("/etc/passwd") is None

def test_unknown_source_never_licensed():
    assert not L.licensed("fladlien") and not L.licensed("")
    with pytest.raises(KeyError): L.set_enabled("fladlien", True)

def _ix(monkeypatch):
    prog = str(config.TRANSCRIPTS_DIR) + "/lesson1.txt"; lib = str(kb_sources.read_root() / "ads_library") + "/m1.txt"
    other = str(kb_sources.read_root() / "ref_webinars") + "/w1.txt"
    body = "always lead with the outcome, then the mechanism, then the proof, keep the hook short and test three angles every week in the ad account"
    hits = [{"chunk": NS(id=f"{n}{i}", path=p, doc_id=f"{n}{i}", text=f"Jeremy Haynes says {body} {n}{i}", quality="ok", title=f"Jeremy Haynes {n} module {i}", line_start=1, line_end=2), "score": 1.0 - i / 100}
            for i, (n, p) in enumerate([("lib", lib), ("lib", lib), ("lib", lib), ("prog", prog), ("oth", other), ("prog", prog)])]
    for i, h in enumerate(hits): h["chunk"].doc_id = f"d{i}"
    class Ix:
        def search(self, q, k=8, **kw): return [dict(h) for h in hits]
    monkeypatch.setattr("operator_ai.index.course_index", lambda: Ix())
    monkeypatch.setattr("operator_ai.mbang_method.source_docs", lambda q: None, raising=False)
    return prog, lib, other

def test_member_notes_only_from_licensed_sources_library_capped_and_scrubbed(monkeypatch):
    prog, lib, other = _ix(monkeypatch)
    ns = member_method.notes_meta("How do I write a hook for my ads?")
    paths = [n["_path"] for n in ns]
    assert other not in paths                                  # unlicensed corpus: never used
    assert prog in paths and paths.count(lib) <= member_method.LIBRARY_MAX
    blob = " ".join(n["text"] + " " + n["title"] for n in ns).lower()
    assert not any(x in blob for x in NAMES)
    L.set_enabled("haynes", False, by="test")
    assert all(n["_path"] != lib for n in member_method.notes_meta("How do I write a hook for my ads?"))
    L.set_enabled("mbang", False, by="test")
    assert member_method.notes_meta("How do I write a hook for my ads?") == []

def test_member_citation_reads_as_the_programme_never_a_named_module(monkeypatch):
    src = {"ref": "S1", "title": "Fulfillment Structure and Client Launch Roadmap", "kind": "lesson", "_origin": "programme", "at": "0:18:02"}
    monkeypatch.setattr(tenancy, "is_client", lambda: True); monkeypatch.setattr(tenancy, "is_programme", lambda: True)
    c = at.member_cite(dict(src), "Cut the gap to 48 hours. [S1]")
    assert c["label"] == "Programme, Fulfillment Structure and Client Launch Roadmap, 0:18:02" and "MBang" not in str(c)
    lib = at.member_cite({"ref": "S2", "title": "Hook angles", "kind": "lesson", "_origin": "library_ads"}, "x [S2]")
    assert not any(x in str(lib).replace("MBang AI", "").lower() for x in NAMES)   # the product name may appear; no author, no "MBang's"
    monkeypatch.setattr(tenancy, "is_client", lambda: False)
    assert at.member_cite(dict(src), "x [S1]")["label"].startswith("MBang programme, ")   # the owner's own view keeps the real label

def test_course_kb_scope_guard_unchanged():
    import uuid
    with pytest.raises(tenancy.LicenceError): tenancy.provision("c" + uuid.uuid4().hex[:8], "X", "client", "course")

def test_owner_api_and_refusals():
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    from operator_ai import auth, db
    c = TestClient(app); c.__enter__()
    with db.use(db.DB):
        try: auth.create_user("owner-f020", "owner", "Owner", pw="owner-f020-pw-1", demo=False)
        except Exception: pass
    assert c.get("/api/owner/library/licences").status_code == 401
    assert c.post("/api/auth/login", json={"username": "owner-f020", "password": "owner-f020-pw-1"}).status_code == 200
    r = c.get("/api/owner/library/licences"); assert r.status_code == 200 and len(r.json()["sources"]) == 2
    assert c.post("/api/owner/library/licences", json={"source": "haynes", "enabled": "no"}).status_code == 400
    assert c.post("/api/owner/library/licences", json={"source": "other", "enabled": False}).status_code == 400
    r = c.post("/api/owner/library/licences", json={"source": "haynes", "enabled": False}); assert r.status_code == 200
    assert {x["source"]: x["enabled"] for x in r.json()["sources"]} == {"mbang": True, "haynes": False} and not L.licensed("haynes")
    d = TestClient(app); d.__enter__()
    assert d.post("/api/auth/demo", json={"role": "owner"}).status_code == 200
    assert d.get("/api/owner/library/licences").status_code == 403   # practice/demo owner: never the licence switches
