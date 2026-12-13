"""Audit of 596beae5, ops + low items (CLAUDE_MASTER_PROMPT.txt 32, 33, 34 and parts of 35). Offline, no model, no real network
(the one socket used is a loopback server started by the test itself).

32  scripts/restore_drill.py: "funnels serve" checks PUBLISHED funnels only; a draft must answer 404 to an anonymous visitor.
33  the real-pack test (tests/test_goal_jobs.py) is on the release checklist with OPERATOR_REAL_PACK_PATH.
34  HTTP: account data export (ZIP contents, one per hour) and delete-account + cancel on a client workspace.
35  anonymous POST /api/owner/view-as/end is 401; member_memory.after_turn is quiet on secret-like text; the Autopilot goal
    example is in pounds; an unhandled error answers a JSON 500 and the keep-alive connection survives."""
import http.client, importlib.util, io, json, logging, os, socket, subprocess, sys, threading, time, types, zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.test_api_exec import app, owner, PW  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
O = "/api/office"


def _drill(path=None):
    """scripts/restore_drill.py as a module (it only defines things until main() is called)."""
    sp = importlib.util.spec_from_file_location("restore_drill_audit596", str(path or ROOT / "scripts" / "restore_drill.py"))
    m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m)
    return m


def _two_funnels():
    """One published funnel and one draft in a real client workspace. -> (published slug, draft slug, first page of each)."""
    from operator_ai import sites, tenancy
    from tests.exec_fakes import tenant, OWNER
    t = tenant()
    with tenancy.use(t):
        out = []
        for title in ("Audit596 live page", "Audit596 draft page"):
            m = sites.build("webinar", OWNER, f"# {title}\n\nA plain test page.", title)
            out.append(m["slug"] if isinstance(m, dict) else m)
        live, draft = out
        mm = sites._meta(live); page = mm["pages"][0]
        mm["published"] = {"at": 1, "by": "boss", "where": "hosted", "url": f"/s/{live}/{page}"}
        (sites.root() / live / "site.json").write_text(json.dumps(mm))
        assert not sites._meta(draft).get("published")
    return live, draft, page


# ================================================================================================ 32 restore drill: drafts stay private
def test_restore_drill_draft_private(app, monkeypatch):
    from operator_ai import config
    RD = _drill()
    live, draft, page = _two_funnels()
    monkeypatch.delenv("OPERATOR_DRAFT_PREVIEW_OPEN", raising=False)   # the suite's "drafts open to everyone" switch is off, as on a real host
    published, private = RD.site_states(config.DATA_DIR)
    assert live in published and draft not in published
    assert [draft, page] in private and live not in [s for s, _ in private]
    out = RD.probe_sites(TestClient(app), [live], [[draft, page]])
    assert out["sites"][live] in (200, 307) and out["sites_page"][live] == 200, out
    assert out["drafts"][draft] == [404, 404], out                    # short link and first page: both private
    assert draft not in out["sites"] and draft not in out["sites_page"]   # the draft is never asked to "serve"
    checks = {name: (ok, detail) for name, ok, detail in RD.funnel_checks(out)}
    assert checks["funnels serve"][0] is True and checks["drafts stay private"][0] is True, checks
    # the old rule (every restored funnel must answer 200) is what failed: the same draft, asked as if it were published
    old = RD.probe_sites(TestClient(app), [live, draft], [])
    assert old["sites"][draft] == 404 and dict((n, ok) for n, ok, _ in RD.funnel_checks(old))["funnels serve"] is False
    # a draft that DOES answer an anonymous visitor fails the drill
    monkeypatch.setenv("OPERATOR_DRAFT_PREVIEW_OPEN", "1")
    leaked = RD.probe_sites(TestClient(app), [live], [[draft, page]])
    bad = {name: (ok, detail) for name, ok, detail in RD.funnel_checks(leaked)}
    assert bad["drafts stay private"][0] is False and draft in bad["drafts stay private"][1], bad
    assert bad["funnels serve"][0] is True


def test_restore_drill_draft_private_site_states(tmp_path):
    """Archived and unpublished funnels count as private; an unreadable site.json is private too (never assumed public)."""
    RD = _drill()
    def site(slug, meta): d = tmp_path / "sites" / slug; d.mkdir(parents=True); (d / "site.json").write_text(meta if isinstance(meta, str) else json.dumps(meta))
    site("pub1", {"slug": "pub1", "pages": ["register"], "published": {"url": "/s/pub1/register"}})
    site("draft1", {"slug": "draft1", "pages": ["watch", "apply"]})
    site("unpub1", {"slug": "unpub1", "pages": ["optin"], "published": None, "unpublished_at": 5})
    site("arch1", {"slug": "arch1", "pages": ["optin"], "published": {"url": "/s/arch1/optin"}, "archived": True})
    site("odd1", {"slug": "odd1", "pages": ["../../etc"]})
    site("broken1", "{not json")
    published, private = RD.site_states(tmp_path)
    assert published == ["pub1"]
    assert sorted(private) == [["arch1", "optin"], ["broken1", None], ["draft1", "watch"], ["odd1", None], ["unpub1", "optin"]]


def test_restore_drill_draft_private_script_wiring():
    """main() uses the split, runs both checks, and never inherits the suite's open-drafts switch into the booted app."""
    src = (ROOT / "scripts" / "restore_drill.py").read_text(encoding="utf-8")
    assert "sites, drafts = site_states(scratch)" in src and "for name, cond, detail in funnel_checks(o): ok(name, cond, detail)" in src
    assert 'env.pop("OPERATOR_DRAFT_PREVIEW_OPEN", None)' in src and "RD.probe_sites(c, json.loads(sys.argv[1]), json.loads(sys.argv[3]))" in src
    assert 'out["sites"] = {s: c.get(f"/s/{s}").status_code for s in' not in src   # the old "every funnel must serve" probe is gone


_SEED = r'''
import json
from operator_ai import db, sites
db.init()
U = {"username": "owner", "role": "owner"}
with db.use(db.DB):
    out = []
    for title in ("Audit596 live page", "Audit596 draft page"):
        m = sites.build("webinar", U, "# " + title + "\n\nA plain test page.", title)
        out.append(m["slug"] if isinstance(m, dict) else m)
    live, draft = out
    mm = sites._meta(live); mm["published"] = {"at": 1, "by": "owner", "where": "hosted", "url": "/s/" + live + "/" + mm["pages"][0]}
    (sites.root() / live / "site.json").write_text(json.dumps(mm))
print("SEED" + json.dumps({"live": live, "draft": draft}))
'''


def test_restore_drill_draft_private_booted_drill(tmp_path):
    """The whole drill, booted, on a real backup that holds one published funnel and one draft (the audit's case). At 596beae5 this
    run reports `FAIL funnels serve {'<published>': 200, '<draft>': 404}`. The suite's OPERATOR_DRAFT_PREVIEW_OPEN=1 is in this
    environment on purpose: the drill must not let it reach the booted app."""
    data = tmp_path / "data"; data.mkdir(); bk = tmp_path / "bk"
    env = {**os.environ, "OPERATOR_DATA_DIR": str(data), "OPERATOR_DEMO_DB": str(data / "operator.db"), "OPERATOR_KB_DIR": str(tmp_path / "kb"),
           "OPERATOR_KNOWLEDGE_STORE": str(tmp_path / "no_ks"), "OPERATOR_BACKUP_ALLOW_NO_KS": "1", "OPERATOR_BACKUP_DIR": str(bk),
           "OPERATOR_DISABLE_LLM": "1", "OPERATOR_TEMPLATE_FALLBACK": "1", "OPERATOR_DRAFT_PREVIEW_OPEN": "1", "PYTHONUTF8": "1", "PYTHONPATH": str(ROOT)}
    def run(*args):
        return subprocess.run([sys.executable, *args], cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=280)
    p = run("-c", _SEED)
    line = next((l for l in p.stdout.splitlines() if l.startswith("SEED")), None)
    assert line, (p.stdout + p.stderr)[-800:]
    made = json.loads(line[4:])
    p = run(str(ROOT / "scripts" / "state_backup.py"), "backup", "--data", str(data), "--out", str(bk))
    assert p.returncode == 0, (p.stdout + p.stderr)[-600:]
    p = run(str(ROOT / "scripts" / "restore_drill.py"))
    reports = sorted(bk.glob("restore_drill_*.json"))
    assert reports, (p.stdout + p.stderr)[-800:]
    rep = json.loads(reports[-1].read_text(encoding="utf-8"))
    checks = {c["check"]: c for c in rep["checks"]}
    assert rep["mode"] == "full" and checks["app boots on restored data"]["ok"], rep["checks"]
    assert checks["funnels serve"]["ok"], checks["funnels serve"]                               # the draft no longer fails it
    assert made["live"] in checks["funnels serve"]["detail"] and made["draft"] not in checks["funnels serve"]["detail"]
    assert checks["drafts stay private"]["ok"] and "1 private funnel(s)" in checks["drafts stay private"]["detail"], checks["drafts stay private"]
    assert "FAIL funnels serve" not in p.stdout and "FAIL drafts stay private" not in p.stdout, p.stdout[-600:]


# ================================================================================================ 33 real-pack test on the release checklist
def test_real_pack_test_is_on_the_release_checklist():
    doc = (ROOT / "docs" / "RELEASE_RUNBOOK.md").read_text(encoding="utf-8")
    name = "test_real_pack_every_plan_step_cites_ids_that_resolve_in_the_live_knowledge_pack"
    assert "## 0. Release checklist" in doc
    part = doc.split("## 0. Release checklist", 1)[1].split("\n## 1.", 1)[0]                  # the checklist section only
    for must in ("- [ ] **The real-pack citation test", "OPERATOR_REAL_PACK_PATH", "tests/test_goal_jobs.py", name, "OPERATOR_REQUIRE_REAL_PACK=1", "skipped"):
        assert must in part, must
    # the checklist names a test and a variable that really exist
    t = (ROOT / "tests" / "test_goal_jobs.py").read_text(encoding="utf-8")
    assert f"def {name}(" in t and 'os.environ.get("OPERATOR_REAL_PACK_PATH")' in t and 'os.environ.get("OPERATOR_REQUIRE_REAL_PACK") == "1"' in t
    # and the command on the checklist is a runnable pytest line for that one test with the variable set
    line = next(l for l in part.splitlines() if "OPERATOR_REAL_PACK_PATH=" in l and "pytest" in l)
    assert "OPERATOR_REQUIRE_REAL_PACK=1" in line and f"tests/test_goal_jobs.py::{name}" in line, line


# ================================================================================================ 34 export + delete-account over HTTP
def _zip(r):
    z = zipfile.ZipFile(io.BytesIO(r.content))
    return z, z.namelist()


def test_export_and_delete_http(app, monkeypatch):
    from operator_ai import api_office, db, member_memory as MM, tenancy
    monkeypatch.delenv("OPERATOR_VIKTOR_WIPE", raising=False)
    api_office._EXPORT_AT.clear()
    c, tid = owner(app)
    me = c.get("/api/me").json(); username = (me.get("user") or me)["username"]
    with tenancy.use(tid):
        MM.save(username, "fact", "My niche is audit596 roofers in Leeds", key="my niche")
        pw_hash = db.q("SELECT pw FROM users WHERE username=?", (username,), one=True)["pw"]
        sess = [r["token"] for r in db.q("SELECT token FROM sessions")]
    assert pw_hash and sess

    # ---- export: signed-in owner only, a real ZIP, contents listed and checked
    assert TestClient(app).get(O + "/workspace-data/export").status_code == 401
    r = c.get(O + "/workspace-data/export")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/zip" and "attachment" in r.headers["content-disposition"] and r.headers["cache-control"] == "no-store"
    z, names = _zip(r)
    assert z.testzip() is None and "manifest.json" in names and "README.txt" in names
    man = json.loads(z.read("manifest.json"))
    assert man["by"] == username and man["tables"] and "never exported" in man["not_included"]
    tables = sorted(n for n in names if n.startswith("tables/"))
    assert tables == sorted(f"tables/{t}.json" for t in man["tables"])                       # the manifest lists exactly the table files
    for t, n in man["tables"].items(): assert len(json.loads(z.read(f"tables/{t}.json"))) == n, t
    assert all(f in names for f in man["files"])
    assert all(n in ("manifest.json", "README.txt") or n.split("/")[0] in ("tables", "agent_memory", "notifications", "schedules", "playbooks", "sites") for n in names), names
    for banned in ("sessions", "connections", "join_codes", "invites", "audit"): assert f"tables/{banned}.json" not in names
    assert not any(n.startswith(("tables/oauth", "tables/tenant", "tables/billing", "tables/sqlite_")) for n in names)
    assert "tables/member_memory.json" in names and "audit596 roofers" in z.read("tables/member_memory.json").decode()
    users = json.loads(z.read("tables/users.json"))
    assert [u["username"] for u in users] == [username]
    blob = b"".join(z.read(n) for n in names)
    assert pw_hash.encode() not in blob and PW.encode() not in blob                          # no password, hashed or plain
    assert not any(s.encode() in blob for s in sess)                                         # no sign-in session
    for u in users: assert not {"pw", "password", "totp_secret"} & set(u), sorted(u)

    # ---- one per hour: the second call inside the hour is 429; another workspace is not held up; after the hour it works again
    again = c.get(O + "/workspace-data/export")
    assert again.status_code == 429 and "less than an hour ago" in again.json()["detail"], again.text
    c2, tid2 = owner(app)
    assert c2.get(O + "/workspace-data/export").status_code == 200
    api_office._EXPORT_AT[tid] = time.time() - 3300
    assert c.get(O + "/workspace-data/export").status_code == 429                            # 55 minutes on: still inside the hour
    api_office._EXPORT_AT[tid] = time.time() - 3601
    assert c.get(O + "/workspace-data/export").status_code == 200                            # just past the hour

    # ---- delete account, then cancel: access and data are as they were
    assert c.post(O + "/workspace-data/delete-account", json={"confirm": "delete"}).status_code == 400
    assert TestClient(app).post(O + "/workspace-data/delete-account", json={"confirm": "DELETE MY ACCOUNT"}).status_code == 401
    d = c.post(O + "/workspace-data/delete-account", json={"confirm": "DELETE MY ACCOUNT"})
    assert d.status_code == 200 and d.json()["requested"] and d.json()["pending"]["can_cancel"], d.text
    code = d.json()["code"]
    assert c.get(O + "/workspace-data").json()["pending_delete"]["code"] == code
    assert c2.post(O + "/workspace-data/delete-account/cancel", json={"code": code}).status_code == 404   # another workspace can't cancel it
    x = c.post(O + "/workspace-data/delete-account/cancel", json={"code": code})
    assert x.status_code == 200 and x.json()["cancelled"] and "Nothing was erased" in x.json()["message"], x.text
    st = c.get(O + "/workspace-data")
    assert st.status_code == 200 and st.json()["pending_delete"] is None
    assert tenancy.get(tid)["status"] == "active" and (c.get("/api/me").json().get("user") or {}).get("username") == username
    with tenancy.use(tid):
        assert [m["text"] for m in MM.list_(username, ["fact"])] == ["My niche is audit596 roofers in Leeds"]   # data intact
    with db.use(db.DB):
        assert db.q("SELECT status FROM data_deletion_requests WHERE code=?", (code,), one=True)["status"] == "cancelled"


def test_export_and_delete_http_closed_workspace_reopens(app, monkeypatch):
    """With the self-serve switch on, a deletion request closes the workspace at once; the platform owner cancelling it from the
    deletion queue (HTTP) gives the member their access back with the data untouched."""
    from operator_ai import auth, db, member_memory as MM, tenancy
    monkeypatch.setenv("OPERATOR_VIKTOR_WIPE", "1")
    c, tid = owner(app)
    me = c.get("/api/me").json(); username = (me.get("user") or me)["username"]
    with tenancy.use(tid): MM.save(username, "fact", "My offer is the audit596 retainer", key="my offer")
    d = c.post(O + "/workspace-data/delete-account", json={"confirm": "DELETE MY ACCOUNT"}).json()
    assert d["suspended"] and tenancy.get(tid)["status"] == "suspended"
    assert c.get(O + "/workspace-data").status_code == 401                                    # closed: the member's session no longer opens it
    assert c.post(O + "/workspace-data/delete-account/cancel", json={"code": d["code"]}).status_code == 401
    boss = TestClient(app); boss.__enter__()
    with db.use(db.DB):
        try: auth.create_user("owner-audit596", "owner", "Owner", pw="owner-audit596-pw-1", demo=False)
        except Exception: pass
    assert boss.post("/api/auth/login", json={"username": "owner-audit596", "password": "owner-audit596-pw-1"}).status_code == 200
    q = boss.get(O + "/deletion-requests").json()
    assert any(r["code"] == d["code"] and r["status"] == "pending" for r in q["requests"]), q
    x = boss.post(O + "/deletion-requests/cancel", json={"code": d["code"]})
    assert x.status_code == 200 and x.json()["cancelled"], x.text
    assert tenancy.get(tid)["status"] == "active"
    st = c.get(O + "/workspace-data")                                                         # the same member session works again
    assert st.status_code == 200 and st.json()["pending_delete"] is None, st.text
    with tenancy.use(tid):
        assert [m["text"] for m in MM.list_(username, ["fact"])] == ["My offer is the audit596 retainer"]


# ================================================================================================ 35 view-as/end needs a sign-in
def test_view_as_end_needs_sign_in(app):
    from operator_ai import db
    with db.use(db.DB): before = len(db.q("SELECT id FROM audit WHERE action='view_as_end'"))
    anon = TestClient(app)
    r = anon.post("/api/owner/view-as/end")
    assert r.status_code == 401, (r.status_code, r.text)
    assert "set-cookie" not in r.headers or "opai_session" not in r.headers["set-cookie"]
    # made-up cookies are no sign-in either: a view-as-shaped token with no session behind it, and a made-up "return" cookie
    for cookies in ({"opai_session": "T.nosuchws.V9999999999.abcdef"}, {"opai_owner_return": "made-up-return-token"}, {"opai_session": "plain-made-up"}):
        fake = TestClient(app)
        for k, v in cookies.items(): fake.cookies.set(k, v)
        r = fake.post("/api/owner/view-as/end")
        assert r.status_code == 401, (cookies, r.status_code, r.text)
        assert "opai_session=made-up-return-token" not in r.headers.get("set-cookie", "")   # a made-up return cookie is never promoted to a session
    with db.use(db.DB): assert len(db.q("SELECT id FROM audit WHERE action='view_as_end'")) == before   # nothing audited for a stranger


def test_view_as_end_needs_sign_in_real_view_still_ends():
    """The real flow is unchanged: the platform owner starts a view, ends it, and is back in their own session."""
    from operator_ai import tenancy
    from tests.test_v2 import client
    tid = "audit596-viewas"
    if not tenancy.get(tid): tenancy.provision(tid, "Audit596 Coaching", kind="client", owner_username="audit596-u", owner_password="pw-long-enough-1")
    c = client("owner")
    assert c.post(f"/api/owner/view-as/{tid}").status_code == 200
    assert c.get("/api/me").json()["view_as"]["read_only"]
    e = c.post("/api/owner/view-as/end")
    assert e.status_code == 200 and e.json()["ended"]
    me = c.get("/api/me").json()
    assert "view_as" not in me and (me.get("user") or {}).get("role") == "owner"
    e2 = c.post("/api/owner/view-as/end")                                                     # signed in, nothing to end: fine, and says so
    assert e2.status_code == 200 and e2.json()["ended"] is False


# ================================================================================================ 35 member memory: quiet on secret-like text
def _turn(username, text, reply="Noted."):
    from operator_ai import agent, db, threads
    threads.init()
    user = {"username": username, "role": "owner"}
    tid = threads.create(user, "Audit596 chat", "general", agent.SOURCE)
    db.x("INSERT INTO messages(thread_id, role, text, meta, created) VALUES(?,?,?,?,?)", (tid, "user", text, "{}", time.time()))
    return types.SimpleNamespace(user=user, tid=tid, user_text=text, text=reply, events=[])


@pytest.mark.parametrize("text", [
    "my password is hunter2-audit596, keep that somewhere safe for me",
    "use this api key for the build sk-audit596abcdefghijklmnop",
    "the card number is 4111111111111111 for the ad account",
])
def test_member_memory_quiet_on_secret_text(text, capsys, caplog):
    from operator_ai import db, member_memory as MM
    u = "audit596-mm-" + os.urandom(3).hex()
    with db.use(db.DB):
        t = _turn(u, text)
        with caplog.at_level(logging.INFO, logger="operator_ai.member_memory"):
            MM.after_turn(t)
        rows = db.q("SELECT kind, text FROM member_memory WHERE username=?", (u,))
        audits = db.q("SELECT detail FROM audit WHERE actor=? AND action='memory.refused_secret'", (u,))
    cap = capsys.readouterr()
    assert "Traceback" not in cap.err and "Traceback" not in cap.out, cap.err[-600:]
    assert "ValueError" not in cap.err and "ValueError" not in cap.out
    stored = " | ".join(r["text"] for r in rows)
    for secret in ("hunter2-audit596", "sk-audit596abcdefghijklmnop", "4111111111111111"): assert secret not in stored, stored
    assert not rows, rows                                                                      # nothing secret-like is kept from that turn
    mine = [r for r in caplog.records if r.name == "operator_ai.member_memory" and "secret" in r.getMessage()]
    assert len(mine) == 1, [r.getMessage() for r in caplog.records if r.name == "operator_ai.member_memory"]   # one secret line; the archive note is separate and carries no secret
    line = mine[0].getMessage()
    assert "\n" not in line and "secret" in line and str(t.tid) in line
    for secret in ("hunter2", "sk-audit596", "4111111111111111"): assert secret not in line     # the line never carries the text
    assert audits and not any("hunter2" in a["detail"] or "sk-audit596" in a["detail"] or "4111" in a["detail"] for a in audits)


def test_member_memory_quiet_on_secret_text_ordinary_turn_still_saved(capsys, caplog):
    """The fix does not cost an ordinary turn its memory: facts and the chat summary are still saved, with no log line."""
    from operator_ai import db, member_memory as MM
    u = "audit596-mm-" + os.urandom(3).hex()
    with db.use(db.DB):
        t = _turn(u, "My niche is dental clinics in Leeds.")
        with caplog.at_level(logging.INFO, logger="operator_ai.member_memory"):
            MM.after_turn(t)
        kinds = {r["kind"] for r in db.q("SELECT kind FROM member_memory WHERE username=?", (u,))}
    assert {"fact", "conversation"} <= kinds
    assert not [r for r in caplog.records if r.name == "operator_ai.member_memory"] and "Traceback" not in capsys.readouterr().err


# ================================================================================================ 35 Autopilot example goal in pounds
def test_autopilot_placeholder_currency(app):
    tsx = (ROOT / "web" / "src" / "views" / "Autopilot.tsx").read_text(encoding="utf-8")
    # t966u: 4 Dec 2026 (commit 49df905b) the Autopilot example became "$20/day" on purpose: membership and credit packs are priced in dollars,
    # so no pound sign sits next to them. The server's own example (checked below) still says £20/day; that mismatch is noted in REPORT.md.
    assert 'placeholder="Book 5 calls this month with a $20/day ad spend cap"' in tsx
    assert "£20/day" not in tsx and "$20 a day" not in tsx
    for f in sorted((ROOT / "web" / "src").rglob("*.tsx")):                                    # no OTHER member screen suggests a dollar ad budget
        if f.name == "Autopilot.tsx": continue
        assert "$20/day" not in f.read_text(encoding="utf-8"), f.name
    c, _tid = owner(app)
    r = c.post("/api/operator/start", json={"goal": "   "})                                    # the server's own copy of the same example
    assert r.status_code == 400 and "£20/day" in r.json()["detail"] and "$" not in r.json()["detail"], r.text


# ================================================================================================ 35 grammar: "and the feels risky"
_BROKEN = ("and the feels", "the '' ", 'the "" ', "the “” ", "the ‘’ ", "and the.", "  ")


@pytest.mark.parametrize("said", [
    "The headline is vague and the 'only 3 spots left' feels risky.",
    'The headline is vague and the "only 3 spots left" feels risky.',
    "The headline is vague and the “only 3 spots left” feels risky.",
    "Your page promises a lot and the 'spots are limited' feels risky.",
    'The offer is clear but the "limited time" feels risky without a real deadline.',
])
def test_grammar_feels_risky(said):
    """Where it came from: the scarcity scrub (mbang.URGE) cut a QUOTED scarcity line out of a sentence that was talking about it and
    left the empty quotes: "and the '' feels risky". The line is now named; the pressure wording still does not ship."""
    from operator_ai import agent, mbang
    assert "'' feels risky" in mbang.URGE.sub("", said) or '"" feels risky' in mbang.URGE.sub("", said) or "“” feels risky" in mbang.URGE.sub("", said)   # the old cut
    for fn in (mbang._deurge, agent._deurge_chat, agent._safe):
        out = fn(said)
        assert "the scarcity line feels risky" in out, (fn.__name__, out)
        assert not any(b in out for b in _BROKEN), (fn.__name__, out)
        assert "spots" not in out and "limited time" not in out, (fn.__name__, out)            # the pressure wording itself is still gone
        assert out.endswith(".") and out.startswith(said.split(" and the ")[0].split(" but the ")[0]), (fn.__name__, out)


def test_grammar_feels_risky_neighbours_unchanged():
    from operator_ai import agent, mbang
    # a noun already follows the quote: no doubled noun
    assert mbang._deurge("The headline is vague, and the 'limited spots' claim feels risky without a real cap.") == \
        "The headline is vague, and the scarcity claim feels risky without a real cap."
    # fix6 stays: coaching that says to REMOVE a quoted scarcity line keeps the quote, so the member can see which line is meant
    keep = 'Tighten the close and drop the "Limited spots!" line before you post.'
    assert agent._deurge_chat(keep) == keep
    # a quote that says more than the scarcity line is not renamed: the normal scrub handles it as before
    longer = "Post this: 'Doors open Monday, only 8 places left.' then pin it."
    assert "scarcity line" not in mbang._deurge(longer) and "places left" not in mbang._deurge(longer)
    # ordinary copy with a scarcity line is still scrubbed, and text with none is returned as it was
    assert "spots" not in mbang._deurge("Join the March group. Only 5 spots left.")
    plain = "The headline is vague and the price feels risky."
    assert mbang._deurge(plain) == plain and agent._deurge_chat(plain) == plain


# ================================================================================================ 35 unhandled error: JSON 500, connection kept
class _Server:
    """The real app behind a real uvicorn on a loopback port (the in-process test client never shows a dropped connection)."""
    def __init__(self, asgi):
        import uvicorn
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM); self.sock.bind(("127.0.0.1", 0)); self.sock.listen(16)
        self.port = self.sock.getsockname()[1]
        self.server = uvicorn.Server(uvicorn.Config(asgi, lifespan="off", log_level="critical", access_log=False, http="h11", timeout_keep_alive=30))
        self.thread = threading.Thread(target=lambda: __import__("asyncio").run(self.server.serve(sockets=[self.sock])), daemon=True, name="audit596-uvicorn")
    def __enter__(self):
        self.thread.start()
        end = time.time() + 30
        while not self.server.started and time.time() < end: time.sleep(0.02)
        assert self.server.started, "uvicorn did not start"
        return self
    def __exit__(self, *a):
        self.server.should_exit = True; self.thread.join(15)
        try: self.sock.close()
        except OSError: pass


def test_unhandled_error_keeps_connection(app):
    from starlette.routing import Route
    async def boom(request): raise RuntimeError("audit596 boom: an error no handler knows")
    route = Route("/api/audit596-boom", boom, methods=["GET"])
    app.router.routes.insert(0, route)
    try:
        with _Server(app) as s:
            conn = http.client.HTTPConnection("127.0.0.1", s.port, timeout=20)
            conn.connect(); first_socket = conn.sock; local = first_socket.getsockname()
            def get(path):
                """One request on the SAME connection. A dropped connection is the failure this test is about."""
                try:
                    conn.request("GET", path, headers={"Accept": "application/json"})
                    r = conn.getresponse(); body = r.read()
                except (http.client.RemoteDisconnected, ConnectionError, http.client.BadStatusLine) as e:
                    pytest.fail(f"the connection was dropped after an unhandled 500 ({type(e).__name__}: {e}) on GET {path}", pytrace=False)
                return r, body
            for _ in range(3):                                                                  # the fuzz run: 500 after 500 on one connection
                r, body = get("/api/audit596-boom")
                assert r.status == 500 and "application/json" in r.getheader("content-type"), (r.status, body[:200])
                j = json.loads(body)
                assert j["ref"] and "Something went wrong on our side" in j["detail"] and "audit596 boom" not in body.decode()   # clean body, no internals
                assert (r.getheader("connection") or "").lower() != "close"
            r, body = get("/api/me")                                                            # and an ordinary request still works on it
            assert r.status == 200 and json.loads(body) is not None
            assert conn.sock is first_socket and conn.sock.getsockname() == local               # never reconnected
            conn.close()
    finally:
        app.router.routes.remove(route)


def test_unhandled_error_keeps_connection_fallback_unit():
    """The fallback itself: (a) nothing sent yet -> a clean JSON 500 and no error for the server; (b) the 500 already sent -> the
    late re-raise is swallowed (logged); (c) an error in the middle of a body is NOT hidden (the server must drop that one);
    (d) the in-process test client still sees the error, so the suite's own tracebacks stay."""
    import asyncio
    from operator_ai import quiet_500 as Q
    def run(inner, scope=None):
        sent = []
        async def send(m): sent.append(m)
        async def receive(): return {"type": "http.request", "body": b"", "more_body": False}
        asyncio.run(Q.Quiet500(inner)(scope or {"type": "http", "method": "GET", "path": "/x", "client": ("203.0.113.9", 1234), "headers": []}, receive, send))
        return sent
    async def nothing_sent(scope, receive, send): raise RuntimeError("boom-a")
    sent = run(nothing_sent)
    assert sent[0]["type"] == "http.response.start" and sent[0]["status"] == 500
    assert dict(sent[0]["headers"])[b"content-type"] == b"application/json"
    body = json.loads(sent[1]["body"]); assert "Something went wrong on our side" in body["detail"] and "boom-a" not in sent[1]["body"].decode()
    async def answered_then_raised(scope, receive, send):
        await send({"type": "http.response.start", "status": 500, "headers": [(b"content-type", b"application/json")]})
        await send({"type": "http.response.body", "body": b'{"detail":"x"}'})
        raise RuntimeError("boom-b")
    sent = run(answered_then_raised)
    assert [m["type"] for m in sent] == ["http.response.start", "http.response.body"]          # passed through once, nothing added
    async def died_mid_body(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"half", "more_body": True})
        raise RuntimeError("boom-c")
    with pytest.raises(RuntimeError, match="boom-c"): run(died_mid_body)
    with pytest.raises(RuntimeError, match="boom-b"):
        run(answered_then_raised, {"type": "http", "method": "GET", "path": "/x", "client": ("testclient", 50000), "headers": []})
    async def fine(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []}); await send({"type": "http.response.body", "body": b"ok"})
    assert [m["type"] for m in run(fine)] == ["http.response.start", "http.response.body"]
    from operator_ai.app import app as real
    stack = real.build_middleware_stack()
    from operator_ai import public_page_cache as _PPC   # t966u: since 4 Dec (t918u) the anonymous-page cache is the outermost layer; Quiet500 sits directly inside it
    inner = stack.app if isinstance(stack, _PPC.PublicPageCache) else stack
    assert isinstance(inner, Q.Quiet500), type(stack)                                           # outermost error layer of the real app (under the page cache)
