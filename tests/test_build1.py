"""build1: every funnel / tool build ends in real files: pages, a live /p/k<slug>/ preview, a download pack (zip of HTML/CSS/JS +
copy doc, launch SOP and checklist as Word and PDF) with a sha256 manifest, and forms that capture a lead. Offline (rules copy)."""
import hashlib, io, json, re, zipfile, xml.dom.minidom
from tests.test_parity_v3 import client, wait
from operator_ai import sites, build_kit

def _zip(c, slug):
    r = c.get(f"/api/mbang/sites/{slug}/kit.zip"); assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/zip") and "attachment" in r.headers.get("content-disposition", "")
    return zipfile.ZipFile(io.BytesIO(r.content))

def _check_zip(z):
    names = z.namelist(); root = names[0].split("/")[0]
    man = json.loads(z.read(f"{root}/manifest.json"))
    for f in man["files"]:
        assert hashlib.sha256(z.read(f"{root}/{f['path']}")).hexdigest() == f["sha256"], f["path"]
    for n in names:
        if n.endswith(".docx"):
            d = zipfile.ZipFile(io.BytesIO(z.read(n)))
            for part in ("[Content_Types].xml", "word/document.xml", "_rels/.rels"): xml.dom.minidom.parseString(d.read(part))
        if n.endswith(".pdf"): assert z.read(n)[:5] == b"%PDF-"
        if n.endswith(".html"):
            h = z.read(n).decode()
            assert "/s/" not in re.sub(r"https?://\S+", "", h).replace("</s>", ""), n   # offline pack never points at the app's hosted paths
    return root, names, man

def test_funnel_ask_builds_pages_preview_and_pack():
    c = client("owner")
    rid = c.post("/api/mbang/ask", json={"text": "build me a funnel for my sourdough course"}).json()["run_id"]
    run = wait(c, rid, 120); out = run["output"]
    assert out["sites"], run.get("trace", {}).get("notes")
    s = out["sites"][0]; k = s["kit"]
    assert [p["key"] for p in s["pages"]][0] == "optin" and k["preview"] == f"/p/k{s['slug']}/" and k["fallback"]
    assert any("download pack" in p["step"].lower() and p["status"] == "done" for p in run["trace"]["plan"])
    root, names, man = _check_zip(_zip(c, s["slug"]))
    for f in ("index.html", "apply.html", "thank-you.html", "assets/kit.js", "docs/copy-doc.docx", "docs/launch-sop.pdf", "docs/launch-checklist.docx", "README.md"):
        assert f"{root}/{f}" in names, f
    assert man["fallback"] is True
    d = c.get(f"/api/mbang/deliverables/{out['deliverables'][0]['id']}").json()
    assert d["site"]["slug"] == s["slug"] and d["site"]["kit"]["zip"]
    # live preview: public, renders, form posts capture a lead and move to the next page
    pv = client(None)
    r = pv.get(k["preview"]); assert r.status_code == 200 and "<form" in r.text and "noindex" in r.headers.get("x-robots-tag", "")
    r = pv.post(k["preview"] + "submit?page=optin", data={"name": "Test Lead", "email": "lead@example.com"}, follow_redirects=False)
    assert r.status_code in (302, 303) and r.headers["location"].startswith(k["preview"]), r.headers.get("location")
    subs = (sites.root() / s["slug"] / "submissions.jsonl").read_text()
    assert "lead@example.com" in subs
    for fmt in ("docx", "pdf"):
        r = c.get(f"/api/mbang/sites/{s['slug']}/doc/launch-sop.{fmt}"); assert r.status_code == 200 and len(r.content) > 800

def test_webinar_and_tools():
    c = client("owner")
    rid = c.post("/api/mbang/ask", json={"text": "Build me a full webinar funnel for my business"}).json()["run_id"]
    run = wait(c, rid, 120); s0 = run["output"]["sites"][0]
    assert s0["kind"] == "webinar" and not s0.get("published")   # A5: a build ask gets the webinar pages as a draft, never the hosted run
    rid = c.post("/api/mbang/ask", json={"text": "Build me a full webinar funnel for my business and host it for me"}).json()["run_id"]
    run = wait(c, rid, 120); s = run["output"]["sites"][0]
    # webrun: a HOSTING ask builds the done-for-you webinar MBang AI hosts and runs; private preview until the member approves it
    assert s["kind"] == "webr" and {"register", "registered", "room", "replay", "apply"} <= {p["key"] for p in s["pages"]}
    assert not s.get("published") and "Approve & go live" in " ".join(n for n in run["trace"].get("notes", []) if isinstance(n, str))
    assert c.get(f"/api/mbang/webinarrun/{s['slug']}").json()["qa"]["score"] > 0
    for ask, tool in (("build me an ROI calculator tool", "roi"), ("make me a lead magnet quiz", "quiz")):
        rid = c.post("/api/mbang/ask", json={"text": ask}).json()["run_id"]
        out = wait(c, rid, 120)["output"]; s = out["sites"][0]
        assert s["kind"] == "tool" and s["kit"]["preview"]
        root, names, _ = _check_zip(_zip(c, s["slug"]))
        assert f"{root}/index.html" in names and f"{root}/docs/launch-sop.pdf" in names
        r = client(None).get(s["kit"]["preview"]); assert r.status_code == 200 and "<script" in r.text

def test_pack_is_tenant_scoped_and_tokens_strict():
    c = client("owner")
    s = sites.build("vsl", {"username": "owner", "role": "owner"}, "# Offer\n- one\n", "Scoped funnel", ask="build me a sales page")
    assert "optin" not in [p["key"] for p in s["pages"]]   # a sales-page ask gets no opt-in step
    assert client("student").get(f"/api/mbang/sites/{s['slug']}/kit.zip").status_code in (403, 404)
    assert c.get("/api/mbang/sites/nothex123456/kit.zip").status_code in (400, 404, 422)
    assert client(None).get("/p/kzzzzzzzzzzzz/").status_code == 404
    assert not build_kit.is_tok("k" + s["slug"][:-1]) and build_kit.is_tok("k" + s["slug"])
    assert client(None).get(f"/p/k{s['slug']}/../site.json").status_code == 404

def test_agentpc_preview_has_a_zip_download(tmp_path, monkeypatch):
    from operator_ai.agentpc import tools as T
    monkeypatch.setenv("OPERATOR_AGENTPC_BASE", str(tmp_path))
    pub = tmp_path / "members" / "m1" / "published" / "abcdef123456"; (pub / "css").mkdir(parents=True)
    (pub / "index.html").write_text("<h1>hi</h1>"); (pub / "css" / "a.css").write_text("h1{}")
    z = zipfile.ZipFile(io.BytesIO(T.preview_zip("abcdef123456")))
    assert sorted(z.namelist()) == ["site/css/a.css", "site/index.html"] and z.read("site/index.html") == b"<h1>hi</h1>"
    assert T.preview_zip("../../etc") is None and T.preview_zip("nope00000000") is None

def test_command_centre_alerts_on_knowledge_and_restore_drill(tmp_path, monkeypatch):
    from operator_ai import metrics, config
    monkeypatch.setattr(config, "DATA_DIR", tmp_path); monkeypatch.setattr(config, "BACKUP_DIR", tmp_path / "bk"); monkeypatch.setattr(config, "ROOT", tmp_path)
    (tmp_path / "bk").mkdir(); (tmp_path / "knowledge_dataset").mkdir()
    keys = lambda: {a["key"]: a["level"] for a in metrics.system({})["alerts"]}
    assert keys().get("restore_drill") == "amber"                      # never drilled
    (tmp_path / "bk" / "restore_drill_1.json").write_text(json.dumps({"ok": False, "checks": [{"check": "domains serve", "ok": False}]}))
    (tmp_path / "knowledge_dataset" / "integrity.json").write_text(json.dumps({"ok": False, "current": "v001", "locations": [{"problems": ["sha mismatch x"]}]}))
    k = keys(); assert k["restore_drill"] == "red" and k["knowledge"] == "red"
    (tmp_path / "bk" / "restore_drill_1.json").write_text(json.dumps({"ok": True, "checks": []}))
    (tmp_path / "knowledge_dataset" / "integrity.json").write_text(json.dumps({"ok": True, "current": "v001", "locations": []}))
    k = keys(); assert "restore_drill" not in k and "knowledge" not in k

def test_knowledge_dataset_build_verify_tamper_and_haynes_rules(tmp_path):
    import subprocess, sys, os, stat
    src = tmp_path / "src"; (src / "t").mkdir(parents=True); (src / "s").mkdir()
    (src / "t" / "lesson1.txt").write_text("offer stack lesson"); (src / "s" / "sop1.md").write_text("# SOP\nstep"); (src / "m.json").write_text('{"m": 1}')
    env = {**os.environ, "KD_ROOT": str(tmp_path / "kd"), "KD_MIRRORS": str(tmp_path / "mirror"), "KD_TRANSCRIPTS": str(src / "t"), "KD_SOPS": str(src / "s"), "KD_METHOD": str(src / "m.json")}
    run = lambda *a: subprocess.run([sys.executable, "scripts/knowledge_dataset.py", *a], env=env, capture_output=True, text=True)
    assert run("build").returncode == 0
    r = run("daily"); assert r.returncode == 0, r.stdout + r.stderr
    v1 = (tmp_path / "kd" / "CURRENT").read_text().strip()
    assert (tmp_path / "mirror" / f"{v1}.tar").is_file() and (tmp_path / "mirror" / f"{v1}.tar.sha256").is_file()
    assert run("build").returncode == 0 and (tmp_path / "kd" / "CURRENT").read_text().strip() == v1     # unchanged sources: no new version
    f = next((tmp_path / "kd" / "versions" / v1 / "transcripts").rglob("*.txt")); f.chmod(stat.S_IWUSR | stat.S_IRUSR); f.write_text("tampered")
    assert run("verify").returncode == 2 and not json.loads((tmp_path / "kd" / "integrity.json").read_text())["ok"]
    f.write_text("offer stack lesson")
    assert run("verify").returncode == 0
    (tmp_path / "kd" / "slots" / "haynes" / "methods.jsonl").write_text(json.dumps({"id": "h1", "method": "x", "summary": "s", "transcript": "verbatim dump"}) + "\n")
    r = run("verify"); assert r.returncode == 2 and json.loads((tmp_path / "kd" / "integrity.json").read_text())["haynes_problems"]
    (tmp_path / "kd" / "slots" / "haynes" / "methods.jsonl").write_text(json.dumps({"id": "h1", "method": "x", "summary": "s", "citation": {"title": "T", "locator": "p1"}}) + "\n")
    assert run("verify").returncode == 0
    (src / "t" / "lesson2.txt").write_text("new lesson"); assert run("daily").returncode == 0
    assert (tmp_path / "kd" / "CURRENT").read_text().strip() != v1 and (tmp_path / "kd" / "versions" / v1).is_dir()   # new version, old kept

def test_explicit_page_build_asks_always_get_pages_whatever_skill_wrote_the_copy():
    from operator_ai import agent as a
    for t, want in [("make me a page that gets leads", "vsl"), ("build me a website", "vsl"), ("give me a funnel for my webinar", "webinar"),
                    ("write my about page", None), ("set up my facebook page", None), ("give me feedback on my sales page", None), ("write 3 facebook ads", None)]:
        assert a._site_kind("outreach", t) == want, t
    assert a._site_kind("funnel", "My funnel converts at 1%, what should I fix?") is None and a._site_kind("funnel", "build me a funnel for my sourdough course") == "vsl"

def test_build1_client_before_after_story_is_an_invented_result():
    from operator_ai import guardrails as g
    bad = ["One change that moved one of the programme's clients from stuck to scaling",
           "How I took two clients from 0 to fully booked", "A client went from invisible to booked out."]
    for t in bad:
        assert g.check(t)["blocked"], t
        assert g.RESULT_PLACEHOLDER in g.strip_invented_results(t), t
    for ok in ["Take your clients from cold to booked with one page", "Move from stuck to scaling in 12 weeks",
               "We help coaches get clients from Instagram to calls"]:
        assert not g.check(ok)["blocked"], ok

def test_build1_ai_off_pages_are_labelled_template_and_skip_internal_lines():
    from operator_ai import sites
    md = "# Client acquisition\n- When reviewing a student's ad, funnel page or video sales letter, check these in order.\n- Celebrate effort, not only outcomes: a student who sent outreach\n- A simple weekly plan you can follow at home\n"
    c = sites._rules_copy("vsl", md, {}, None, "Client acquisition")
    assert all(not sites._INTERNAL_LINE.search(b) for b in c["bullets"]) and c["sub"][0].isupper()
    h = sites._shell({"brand": "X"}, "t", "<p>x</p>")
    ai_off = sites.finish({"ai": False, "kind": "vsl", "copy": {}}, h)
    assert "drafted with AI" not in ai_off and sites.TEMPLATE_NOTE in ai_off
    import os; os.environ["OPERATOR_SITE_AI_FOOTER"] = "1"   # launch D5: the live-page AI label is a setting (default off)
    try: assert "Page drafted with AI · check" in sites.unpreview(sites.finish({"ai": True, "kind": "vsl", "copy": {}}, h), " · check every line before you publish")
    finally: os.environ.pop("OPERATOR_SITE_AI_FOOTER", None)
    assert "Preview, not live" not in sites.unpreview(ai_off) and "Built-in draft" in sites.unpreview(ai_off)


def test_build1_template_tools_never_claim_built_with_ai():
    from operator_ai import tools_builder as tb
    quiz = {"slug": "abc123abc123", "kind": "tool", "tool": "quiz", "params": tb.params("quiz", "make me a lead magnet quiz"), "title": "Lead quiz", "ai_spec": False}
    h = tb.render(quiz, "app")
    assert "built with AI" not in h and tb.TEMPLATE_FOOT in h
    legacy_roi = {k: v for k, v in quiz.items() if k != "ai_spec"} | {"tool": "roi", "params": tb.params("roi", "ROI calculator"), "title": "ROI"}
    assert "built with AI" not in tb.render(legacy_roi, "app")
    assert "built with AI" in tb.render({**quiz, "ai_spec": True}, "thanks")


def test_t228u_start_build_runs_live_on_public_link(monkeypatch):
    """t228u: the funnel runs LIVE on the member's public link (no files to handle); the download pack is an optional copy."""
    from operator_ai import oauth_connect
    monkeypatch.setattr(oauth_connect, "public_base", lambda request=None: "https://funnels.example.test")
    c = client("owner")
    rid = c.post("/api/mbang/ask", json={"text": "build me a sales funnel and publish it"}).json()["run_id"]   # F-143: live only when asked   # webrun: webinar/VSL asks go to the approval-gated done-for-you builders
    run = wait(c, rid, 120); s = run["output"]["sites"][0]
    # audit 596 item 1: the ask to publish makes one approval card; the build itself publishes nothing and claims nothing
    from operator_ai import db, exec_hub as hub
    monkeypatch.setattr(hub, "SYNC", True)
    assert not (s.get("published") or {}).get("url")
    assert s["kit"]["zip"]   # the copy is still there
    notes = " ".join(n for n in run["trace"].get("notes", []) if isinstance(n, str))
    assert "Your funnel is live" not in notes and not re.search(r"\b(?:unzip|upload)\b", notes, re.I)
    with db.use(db.DB):
        assert not sites._meta(s["slug"]).get("published")
        acts = [a for a in hub.recent("hosted_site", 30) if a["status"] == "awaiting" and a["op"] == "publish" and (a.get("payload") or {}).get("slug") == s["slug"]]
    assert len(acts) == 1 and acts[0]["summary"]["gate"] == "post", acts
    r = c.post(f"/api/mbang/exec/actions/{acts[0]['id']}/decide", json={"decision": "approved"})   # the owner's tap: now it runs live on the public link
    assert r.status_code == 200 and r.json()["status"] == "done", r.text
    with db.use(db.DB): pub = sites._meta(s["slug"]).get("published") or {}
    assert pub.get("url", "").startswith(f"https://funnels.example.test/s/{s['slug']}/")
    h = c.get(f"/s/{s['slug']}/{s['pages'][0]['key']}").text
    assert "Preview, not live" not in h


def test_f143_chat_build_without_publish_ask_stays_a_private_draft(monkeypatch):
    """F-143 (15 Nov): a chat build is a draft only the owner can open until the member says 'publish it'."""
    from operator_ai import oauth_connect
    monkeypatch.setattr(oauth_connect, "public_base", lambda request=None: "https://funnels.example.test")
    c = client("owner")
    rid = c.post("/api/mbang/ask", json={"text": "build me a sales funnel"}).json()["run_id"]
    run = wait(c, rid, 120); s = run["output"]["sites"][0]
    assert not (s.get("published") or {}).get("url")
    notes = " ".join(n for n in run["trace"].get("notes", []) if isinstance(n, str))
    assert "Your funnel is live" not in notes and "publish it" in notes


def test_t228u_go_live_skips_tools_and_never_raises(monkeypatch):
    assert sites.go_live(None, {}) is None
    assert sites.go_live({"kind": "tool", "slug": "x"}, {}) == {"kind": "tool", "slug": "x"}
    assert sites.go_live({"kind": "vsl", "slug": "doesnotexist0"}, {"username": "nobody"}) == {"kind": "vsl", "slug": "doesnotexist0"}
