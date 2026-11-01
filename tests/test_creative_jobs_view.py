"""Scale: job reads use a cached parse that refreshes whenever the jobs file is rewritten."""
import json
from operator_ai import creative_jobs as cj

def test_view_cached_and_refreshes(tmp_path, monkeypatch):
    p = tmp_path / "live_jobs.json"; monkeypatch.setattr(cj, "JOBS", p)
    p.write_text(json.dumps({"a": {"id": "a", "status": "queued"}}))
    assert cj.get("a")["status"] == "queued"
    v1 = cj._view(); assert cj._view() is v1                       # unchanged file: no re-parse
    cj._set("a", status="done")                                     # writer path rewrites the file
    assert cj.get("a")["status"] == "done"
    cj._set("b", status="queued", id="b")
    assert {j["id"] for j in cj.recent()} == {"a", "b"}
