"""FINAL A1: on the one-disk deploy (Render) the app read a stale $DATA/kb instead of the store view, so ads_library and every visual
note were 0 on live (visual_doctor: READY 0/24, 'no visual note among the notes'). These lock the read path and the boot check."""
import json
from pathlib import Path
from operator_ai import config, kb_sources, library_licences

ROOT = Path(__file__).resolve().parents[1]

def _deploy_layout(tmp, monkeypatch, view_active, stale_active):
    data = tmp / "data"; store = data / "knowledge_store"; view = store / "views" / "current"
    (view / "kb").mkdir(parents=True); (data / "kb").mkdir(parents=True)
    (view / "kb" / "ACTIVE.json").write_text(json.dumps(view_active))
    if stale_active is not None: (data / "kb" / "ACTIVE.json").write_text(json.dumps(stale_active))
    monkeypatch.setattr(config, "DATA_DIR", data); monkeypatch.setattr(config, "KB_DIR", data / "kb")
    monkeypatch.setattr(config, "KNOWLEDGE_STORE", store); monkeypatch.setattr(config, "STORE_VIEW", view)
    monkeypatch.setattr(config, "KB_STORE_SOURCE", tmp / "app" / "data" / "kb")   # /app/data/kb: not KB_DIR on the deploy
    return view

def test_deploy_reads_store_view_not_stale_data_kb(tmp_path, monkeypatch):
    view = _deploy_layout(tmp_path, monkeypatch, {"ads_library": {"visual-abc": None, "t1": None}}, {"kajabi": {"x": None}})
    assert kb_sources.store_managed() is True
    assert kb_sources.read_root() == view / "kb"
    assert "visual-abc" in kb_sources.active_ids()["ads_library"]

def test_deploy_without_stale_file_still_reads_view(tmp_path, monkeypatch):
    _deploy_layout(tmp_path, monkeypatch, {"ads_library": {"visual-1": None}}, None)
    assert len(kb_sources.active_ids()["ads_library"]) == 1

def test_fixture_kb_dir_elsewhere_is_read_as_is(tmp_path, monkeypatch):
    _deploy_layout(tmp_path, monkeypatch, {"ads_library": {"visual-1": None}}, None)
    other = tmp_path / "fixture_kb"; other.mkdir(); (other / "ACTIVE.json").write_text(json.dumps({"kajabi": {"k": None}}))
    monkeypatch.setattr(config, "KB_DIR", other)
    assert kb_sources.store_managed() is False and kb_sources.read_root() == other
    assert "ads_library" not in kb_sources.active_ids()

def test_view_without_active_falls_back(tmp_path, monkeypatch):
    view = _deploy_layout(tmp_path, monkeypatch, {}, {"kajabi": {"k": None}})
    (view / "kb" / "ACTIVE.json").unlink()
    assert kb_sources.store_managed() is False

def test_boot_check_fails_when_licence_on_and_no_visual(tmp_path, monkeypatch):
    _deploy_layout(tmp_path, monkeypatch, {"ads_library": {"t1": None}}, None)
    monkeypatch.setattr(library_licences, "licensed", lambda s: True)
    h = library_licences.library_health()
    assert h["ok"] is False and h["visual_active"] == 0 and any("0 visual notes" in p for p in h["problems"])

def test_boot_check_fails_when_ads_library_empty(tmp_path, monkeypatch):
    _deploy_layout(tmp_path, monkeypatch, {"kajabi": {"k": None}}, None)
    monkeypatch.setattr(library_licences, "licensed", lambda s: True)
    h = library_licences.library_health()
    assert h["ok"] is False and h["ads_library_active"] == 0

def test_boot_check_passes_with_visual_and_quiet_when_licence_off(tmp_path, monkeypatch):
    _deploy_layout(tmp_path, monkeypatch, {"ads_library": {"visual-1": None}}, None)
    monkeypatch.setattr(library_licences, "licensed", lambda s: True)
    assert library_licences.library_health()["ok"] is True
    _deploy_layout(tmp_path / "b", monkeypatch, {}, None)
    monkeypatch.setattr(library_licences, "licensed", lambda s: False)
    assert library_licences.library_health()["ok"] is True

def test_shipped_view_carries_ads_library_and_visual_notes():
    """The image's store view (what the deploy promotes to /data) must itself carry the library + visual notes."""
    import subprocess
    cur = ROOT / "data" / "knowledge_store" / "views" / "current"
    try: name = Path(cur).resolve().name if cur.exists() else ""
    except OSError: name = ""
    raw = None
    for v in [name, "c0031739"]:
        p = ROOT / "data" / "knowledge_store" / "views" / v / "kb" / "ACTIVE.json"
        if v and p.exists(): raw = p.read_bytes(); break
    if raw is None:
        raw = subprocess.run(["git", "show", "HEAD:data/knowledge_store/views/c0031739/kb/ACTIVE.json"], cwd=ROOT, capture_output=True).stdout
    d = json.loads(raw.decode("utf-8-sig"))
    ads = d.get("ads_library", {})
    assert len(ads) > 1000 and sum(1 for k in ads if str(k).startswith("visual-")) > 1000

def test_boot_logs_library_health():
    src = (ROOT / "operator_ai" / "app.py").read_text(encoding="utf-8")
    assert "library_health()" in src and "library health" in src
