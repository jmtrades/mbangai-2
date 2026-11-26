"""M6: the React UI is the default at / (and at /preview/); the classic UI is the fallback at /classic/."""
import re, subprocess, shutil
from pathlib import Path
import pytest
from tests.test_v2 import client

WEB = Path(__file__).resolve().parents[1] / "web"
DIST = WEB / "dist"
built = pytest.mark.skipif(not (DIST / "index.html").exists(), reason="web/dist not built (cd web && npm run verify)")

@built
def test_preview_served_with_csp_and_classic_ui_stays_default():
    c = client(None)
    r = c.get("/preview/"); assert r.status_code == 200 and '<div id="root"' in r.text
    csp = r.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "frame-ancestors 'none'" in csp and r.headers["x-robots-tag"] == "noindex"
    asset = re.search(r'/preview/(assets/[^"]+\.js)', r.text).group(1)
    a = c.get("/preview/" + asset); assert a.status_code == 200 and "immutable" in a.headers["cache-control"]
    assert c.get("/preview/anything/deep#/queue").text == r.text                       # SPA fallback
    assert c.get("/preview/..%2f..%2foperator_ai/app.py").text == r.text                # no traversal out of dist
    tr = c.get("/preview/../operator_ai/app.py"); assert tr.status_code == 404 and "FastAPI" not in tr.text, (tr.status_code, tr.text[:120])   # traversal is refused, never served
    home = c.get("/"); assert home.status_code == 200 and home.text == r.text and '<div id="root"' in home.text   # new UI is the default
    assert "noindex" in home.headers.get("x-robots-tag", "") and "default-src 'self'" in home.headers["content-security-policy"]
    cl = c.get("/classic/"); assert cl.status_code == 200 and '<div id="root"' not in cl.text and 'id="login"' in cl.text   # classic fallback
    assert c.get("/classic", follow_redirects=False).status_code in (302, 307)

@built
def test_preview_build_has_no_secrets_or_external_loads():
    for f in DIST.rglob("*"):
        if f.suffix in (".js", ".css", ".html"):
            t = f.read_text(errors="ignore")
            assert not re.search(r"xai-[A-Za-z0-9]{20,}|EAA[A-Za-z0-9]{30,}|api_key=", t), f
            assert not re.search(r"https?://(?:fonts|cdn|unpkg)", t), f

@pytest.mark.skipif(not shutil.which("node") or not (WEB / "node_modules").exists(), reason="node deps not installed")
def test_ui_design_and_naming_checks_pass():
    r = subprocess.run(["node", "scripts/check.mjs"], cwd=WEB, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr

def test_preview_screens_use_existing_role_features():
    """Each preview screen is gated by an existing auth feature, so roles see exactly what the API allows (several screens may share one)."""
    from operator_ai import auth, app as _app   # noqa: F401  importing the app registers every router's features (e.g. office)
    app = (WEB / "src" / "App.tsx").read_text()
    feats = re.findall(r'feature: "(\w+)"', app)
    assert {"dashboard", "coach", "coaching", "students", "leads", "queue", "chain", "diagnostic", "actions", "settings", "handover", "review", "critique"} <= set(feats)
    for f in feats: assert f in auth.ACCESS

def test_diagnostic_wording_is_neutralised_by_the_preview():
    """Every engine phrase that names the source ("no MBang benchmark", "His material", "His only") is mapped by web/src/lib/scrub.ts."""
    from tests.test_v2 import client as cl
    c = cl("coach"); out = c.post("/api/diagnostic", json=c.get("/api/diagnostic/demo").json()).json()
    texts = []
    def walk(x):
        if isinstance(x, dict): [walk(v) for k, v in x.items() if k not in ("file", "path", "doc_id", "chunk_id", "quote", "title")]
        elif isinstance(x, list): [walk(v) for v in x]
        elif isinstance(x, str): texts.append(x)
    walk(out)
    scrub_ts = (WEB / "src" / "lib" / "scrub.ts").read_text()
    for t in texts:
        for m in re.findall(r"(?i)no MBang benchmark|\bHis \w+", t):
            key = "no MBang benchmark" if "mbang" in m.lower() else m.split()[1]
            assert key in scrub_ts, f"unmapped engine wording: {m!r} in {t!r}"

def test_students_detail_for_preview_is_staff_only():
    """/api/students?detail=1 adds risk, level, flags and recent check-ins; coaches and owners only."""
    from tests.test_v2 import client as cl
    r = cl("coach").get("/api/students?detail=1&limit=200"); assert r.status_code == 200
    d = r.json(); assert d["total"] >= 1 and d["rows"]
    row = d["rows"][0]
    for k in ("risk", "level", "flags", "checkins"): assert k in row
    assert len(row["checkins"]) <= 6
    assert cl("owner").get("/api/students?detail=1").status_code == 200
    assert cl("student").get("/api/students?detail=1").status_code == 403

def test_backup_rotation_keeps_the_pinned_scale_test_copy(tmp_path, monkeypatch):
    from operator_ai import demo_story, config, settings
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    first = demo_story.backup_db(keep=2)
    old = settings.get("scale_test")
    try:
        settings.put("scale_test", {**(old or {}), "backup": first})
        import time
        for _ in range(3): time.sleep(1.05); demo_story.backup_db(keep=2)
        from pathlib import Path
        assert Path(first).exists()
        assert len(list((tmp_path / "backups").glob("pre_reset_*.db"))) == 3
    finally:
        if old is not None: settings.put("scale_test", old)
