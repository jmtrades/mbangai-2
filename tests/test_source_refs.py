"""Citations open by document id. No API response in this flow carries an absolute server path, whatever the install folder is called.
CONTROLLED: a temporary corpus file and the test client, no network."""
import json
import re
from pathlib import Path

import pytest

from operator_ai import app as A, attribution, config, corpus, db, diagnostic
from tests.test_v2 import client


def _absolute_paths(body):
    """Windows drive paths and the install or store folders, in the JSON-escaped text a client receives."""
    roots = {str(Path(config.__file__).resolve().parent.parent), str(config.STORE_VIEW), str(config.SOPS_DIR), str(config.TRANSCRIPTS_DIR)}
    found = [r for r in roots if json.dumps(r)[1:-1] in body or r in body]
    return found + re.findall(r'[A-Za-z]:\\\\[^"]+', body)


@pytest.fixture
def doc(tmp_path, monkeypatch):
    f = tmp_path / "guide.txt"
    f.write_text("\n".join(f"line {i}" for i in range(1, 21)), encoding="utf-8")
    client("coach")   # the app builds its search index on first start: that must happen on the real corpus, before the patch
    d = {"doc_id": "sop:guide", "title": "Guide", "path": str(f), "kind": "sop", "quality": "ok"}
    monkeypatch.setattr(corpus, "list_documents", lambda *a, **k: [d])
    return d


def test_source_opens_a_document_by_id_and_returns_no_server_path(doc):
    r = client("coach").get("/api/source", params={"doc": "sop:guide", "start": 3, "end": 4})
    assert r.status_code == 200 and "line 3" in r.json()["lines"]
    assert r.json()["path"] == "Guide" and doc["path"] not in r.text and json.dumps(doc["path"])[1:-1] not in r.text


def test_source_shows_the_store_relative_name_for_a_file_in_the_view(tmp_path, monkeypatch):
    f = tmp_path / "views" / "current" / "sops" / "x.txt"
    f.parent.mkdir(parents=True); f.write_text("one\n", encoding="utf-8")
    client("coach")
    monkeypatch.setattr(corpus, "list_documents", lambda *a, **k: [{"doc_id": "sop:x", "title": "X", "path": str(f), "quality": "ok"}])
    assert client("coach").get("/api/source", params={"doc": "sop:x"}).json()["path"] == "sops/x.txt"


@pytest.mark.parametrize("params", [{"doc": "sop:other"}, {"doc": ""}, {}])
def test_source_refuses_anything_not_in_the_allow_list(doc, params):
    assert client("coach").get("/api/source", params=params).status_code == 403


def test_source_no_longer_takes_a_path_even_an_allowed_one(doc):
    assert client("coach").get("/api/source", params={"path": doc["path"]}).status_code == 403


def test_citations_get_the_document_id_and_never_the_path(doc, monkeypatch):
    monkeypatch.setattr(diagnostic, "_src", lambda rel: Path(doc["path"]))
    out = A._with_sources({"rules": [{"source": {"file": "sops/guide.txt", "line": 2, "quote": "q"}}]})
    assert out["rules"][0]["source"] == {"file": "sops/guide.txt", "line": 2, "quote": "q", "doc_id": "sop:guide"}


def test_a_citation_whose_file_is_not_in_the_corpus_gets_no_link(doc, monkeypatch):
    monkeypatch.setattr(diagnostic, "_src", lambda rel: Path("elsewhere.txt"))
    assert "doc_id" not in A._with_sources({"file": "x.txt", "line": 1, "quote": "q"})


@pytest.mark.parametrize("role", ["student", "coach", "owner"])
def test_coaching_response_has_no_absolute_path(role):
    c = client(role)
    example = c.get("/api/coaching/demo").json()["examples"][0]
    r = c.post("/api/coaching", json={"text": example["text"], "kind": "auto", "demo": True})
    assert r.status_code == 200 and _absolute_paths(r.text) == []


def test_critique_and_diagnostic_responses_have_no_absolute_path():
    c = client("owner")
    r = c.post("/api/critique", json={"text": "Book a call today and we will review your funnel together.", "kind": "auto"})
    assert r.status_code == 200 and _absolute_paths(r.text) == []
    d = c.post("/api/diagnostic", json={"outbound": {"sent": 200, "replies": 10, "calls": 2, "shows": 1, "closes": 0}})
    assert d.status_code == 200 and _absolute_paths(d.text) == []


def test_drop_source_paths_only_touches_citations():
    cite = {"ref": "S1", "doc_id": "sop:a", "title": "A", "quote": "q", "file": "sops/a.txt", "path": "C:/x/a.txt", "_path": "C:/x/a.txt"}
    other = {"path": "/api/x", "status": 200}
    out = attribution.drop_source_paths({"evidence": [cite], "request": other})
    assert out["evidence"] == [{"ref": "S1", "doc_id": "sop:a", "title": "A", "quote": "q", "file": "sops/a.txt"}] and out["request"] == other


def test_a_saved_run_loses_its_paths_on_read_and_keeps_the_document_id():
    secret = "C:/install/folder/sops/a.txt"
    ev = {"ref": "S1", "chunk_id": "c1", "doc_id": "sop:a", "kind": "sop", "title": "A", "file": "sops/a.txt", "path": secret, "lines": "1-2", "quote": "q"}
    db.x("INSERT INTO runs(agent,title,subject,status,input,output,trace) VALUES(?,?,?,?,?,?,?)",
         ("review", "path test", "", "done", "{}", json.dumps({"evidence": [ev]}), json.dumps([{"evidence": [ev]}])))
    rid = db.q("SELECT MAX(id) id FROM runs WHERE title='path test'", one=True)["id"]
    r = client("owner").get(f"/api/runs/{rid}")
    assert r.status_code == 200 and secret not in r.text and r.json()["output"]["evidence"][0]["doc_id"] == "sop:a"


def _fake_index(monkeypatch, path):
    from operator_ai import index
    chunk = {"id": "c1", "path": str(path), "text": "Show the offer clearly and ask for the booking.", "kind": "sop", "title": "Guide", "line_start": 1, "line_end": 2, "quality": "ok"}
    class Ix:
        def search(self, q, k=40): return [{"chunk": chunk, "score": 1.0}]
    monkeypatch.setattr(index, "get_index", lambda *a, **k: Ix())


def test_owner_funnel_grounding_cites_a_name_and_not_a_server_path(monkeypatch):
    from operator_ai import autofunnel as F
    src = Path(config.SOPS_DIR) / "guide.txt"
    _fake_index(monkeypatch, src)
    rows, _ = F.ground("vsl", owner=True)
    assert rows and rows[0]["lines"] == "1-2" and rows[0]["path"].endswith("guide.txt")
    assert not Path(rows[0]["path"]).is_absolute() and str(src) not in json.dumps(rows) and json.dumps(str(src))[1:-1] not in json.dumps(rows)


def test_cite_path_for_files_inside_and_outside_the_store_view(tmp_path):
    from operator_ai import autofunnel as F
    assert F._cite_path(tmp_path / "views" / "current" / "sops" / "x.txt") == "sops/x.txt"
    assert F._cite_path(tmp_path / "elsewhere" / "y.txt") == "y.txt"
    assert F._cite_path(tmp_path / "workspace" / "drafts" / "y.txt") == "y.txt"
    assert F._cite_path(tmp_path / "workspace" / "views" / "c0012" / "sops" / "y.txt") == "sops/y.txt"


def _server_file():
    return str(Path(config.DATA_DIR) / "kb" / "private_lesson" / "a.txt")


@pytest.mark.parametrize("wrap", [lambda p: {"title": "T", "path": p, "lines": "1-2"}, lambda p: {"note": f"read from {p} today"}, lambda p: [{"nested": {"file_on_disk": p}}]])
def test_the_member_net_removes_a_server_path_from_any_shape(wrap):
    secret = _server_file()
    out = attribution.member_text(json.dumps(wrap(secret)))
    assert attribution.needs_pass(json.dumps(wrap(secret))) and "private_lesson" not in out and _absolute_paths(out) == []


def test_the_stream_net_removes_a_server_path_from_encoded_events():
    event = json.dumps({"t": "card", "kind": "note", "text": _server_file()})
    out = attribution.text_net(event)
    assert "private_lesson" not in out and json.loads(out)["kind"] == "note"


def test_the_member_net_leaves_links_and_relative_files_alone():
    body = {"url": "/d/shop.example/register", "path": "/api/ops/x", "file": "notes/plan.pdf"}
    assert json.loads(attribution.member_text(json.dumps(body))) == body


def test_a_student_reading_their_own_run_gets_no_server_path():
    c = client("student")
    who = c.get("/api/me").json()
    username = who.get("username") or who.get("user", {}).get("username")
    output = {"grounding": [{"title": "T", "path": _server_file(), "lines": "1-2"}], "note": "see " + _server_file()}
    db.x("INSERT INTO runs(agent,title,subject,status,input,output,trace) VALUES(?,?,?,?,?,?,?)", ("review", "member path test", username, "done", "{}", json.dumps(output), "[]"))
    rid = db.q("SELECT MAX(id) id FROM runs WHERE title='member path test'", one=True)["id"]
    r = c.get(f"/api/runs/{rid}")
    assert r.status_code == 200 and "private_lesson" not in r.text and _absolute_paths(r.text) == []


def test_students_get_the_net_on_the_agent_stream():
    from operator_ai import agent
    assert agent._member_facing({"role": "student"}) is True and agent._member_facing({"role": "owner"}) is False


def test_a_student_reading_a_run_gets_no_lesson_citation_and_no_path():
    c = client("student")
    who = c.get("/api/me").json()
    username = who.get("username") or who.get("user", {}).get("username")
    ev = {"ref": "S1", "doc_id": "sop:a", "kind": "sop", "title": "A", "file": "sops/a.txt", "path": str(Path(config.SOPS_DIR) / "a.txt"), "lines": "1-2", "quote": "q"}
    db.x("INSERT INTO runs(agent,title,subject,status,input,output,trace) VALUES(?,?,?,?,?,?,?)", ("review", "member cite test", username, "done", "{}", json.dumps({"evidence": [ev]}), "[]"))
    rid = db.q("SELECT MAX(id) id FROM runs WHERE title='member cite test'", one=True)["id"]
    r = c.get(f"/api/runs/{rid}")
    assert r.status_code == 200 and _absolute_paths(r.text) == []
    assert r.json()["output"]["evidence"] == []   # live-fixes-4: a member is never told which lesson/SOP advice comes from (the saved run keeps it for the owner)
