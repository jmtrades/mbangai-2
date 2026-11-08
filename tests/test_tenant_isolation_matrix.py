"""Hard tenant isolation, automated across EVERY route (W6 enterprise pass, 31 Oct).

Seeds a unique canary into workspace A (every text column of every table in A's database, A's memory store, A's uploads,
A's built funnel, A's video cut, A's vault) and into the owner's database, then, signed in as workspace B:
  1. calls every GET route the app exposes (path params filled with A's real ids/slugs/tenant id and small integers),
  2. calls every POST/PUT/PATCH/DELETE route that addresses an object by id with A's ids (approve/delete/decide by id),
and asserts B never sees A's canary or the owner's, and that A's database is byte-for-byte unchanged by B's crawl.
Also covers: per-tenant storage paths, vault blobs bound to their tenant, memory store, /t/<A> with B's session."""
import hashlib, json, re, sqlite3, secrets
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

PW = "isolation-test-password-1"
CAN_A = "CANARYA" + secrets.token_hex(6).upper()
CAN_O = "CANARYOWNER" + secrets.token_hex(6).upper()
# /s/<slug> is the PUBLISHED funnel page: public on purpose (that's what a landing page is). Its admin API is checked below.
SKIP_PREFIX = ("/s/", "/api/auth/", "/api/signup", "/api/join", "/preview", "/docs", "/redoc", "/openapi.json", "/api/live/export")

@pytest.fixture(scope="module")
def world(tmp_path_factory):
    from operator_ai import db, auth, buyer
    db.DEMO_DB = Path(db.DB).with_name("demo_iso.db")
    from operator_ai.app import app
    boot = TestClient(app); boot.__enter__()
    with db.use(db.DB):
        auth.create_user("owner-iso", "owner", "Owner", pw="owner-iso-password-1", demo=False)
    owner = TestClient(app); owner.__enter__()
    assert owner.post("/api/auth/login", json={"username": "owner-iso", "password": "owner-iso-password-1"}).status_code == 200
    out = {"app": app, "owner": owner}
    for k, biz, user in (("a", "Alpha Iso Gym", "alpha-iso"), ("b", "Beta Iso Spa", "beta-iso")):
        buyer._RL.clear(); code = buyer.new_invite("iso", 7, "test")
        c = TestClient(app, raise_server_exceptions=False); c.__enter__()
        r = c.post("/api/signup", json={"invite": code, "business": biz, "display": biz, "username": user, "password": PW, "accept_terms": True})
        assert r.status_code == 200, r.text
        out[k], out["t" + k] = c, r.json()["tenant"]["id"]
    return out

def _seed_tables(path, canary):
    """Put the canary into every text column of every table (best effort: constraint failures are skipped)."""
    c = sqlite3.connect(path); n = 0
    for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
        cols = c.execute(f"PRAGMA table_info('{t}')").fetchall()
        vals = {}
        for cid, name, typ, notnull, dflt, pk in cols:
            typ = (typ or "").upper()
            if pk and "INT" in typ: continue
            if "INT" in typ or "REAL" in typ or "NUM" in typ: vals[name] = 1
            else: vals[name] = f"{canary} {name}" if name not in ("pw", "token", "token_hash") else canary + secrets.token_hex(8)
        if not vals: continue
        try:
            c.execute(f"INSERT INTO '{t}'({','.join(repr(k) for k in vals)}) VALUES({','.join('?' * len(vals))})", list(vals.values())); n += 1
        except Exception: pass
    c.commit(); c.close(); return n

@pytest.fixture(scope="module")
def seeded(world):
    from operator_ai import tenancy, db, agent_memory, connections, creative_cut, sites
    ta = tenancy.get(world["ta"])
    with tenancy.use(ta):
        agent_memory.add("alpha-iso", f"{CAN_A} prefers morning calls")
        connections.save("netlify", {"token": CAN_A + "tok"}, "alpha-iso")
        cut = creative_cut.new_cut({"hooks": [CAN_A]}, "alpha-iso")
        try:
            site = sites.build("vsl", {"username": "alpha-iso", "role": "owner"}, f"# {CAN_A} headline for gym owners\n- point one about gyms and members\n", CAN_A + " funnel")
        except Exception: site = {}
        n = _seed_tables(tenancy.db_path(ta), CAN_A)
    with db.use(db.DB): no = _seed_tables(db.DB, CAN_O)
    assert n > 20 and no > 20
    ids = {"cut": cut["id"], "slug": (site or {}).get("slug") or "", "tid": world["ta"]}
    return {"ids": ids, "a_db": tenancy.db_path(ta)}

def _fill(path, ids):
    def rep(m):
        name = m.group(1).split(":")[0].lower()
        if name in ("tid", "tenant"): return ids["tid"]
        if name in ("slug",): return ids["slug"] or "aaaaaaaaaaaa"
        if name in ("cid",) and "cuts" in path: return ids["cut"]
        if name in ("path", "page", "name", "f", "file", "fname"): return "x"
        return "1"
    return re.sub(r"\{([^}]+)\}", rep, path)

def _digest(p):
    c = sqlite3.connect(p); h = hashlib.sha256()
    for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT IN ('sessions','audit','usage_events') ORDER BY name"):
        for row in c.execute(f"SELECT * FROM '{t}' ORDER BY 1"): h.update(repr(row).encode())
    c.close(); return h.hexdigest()

def _flat(routes):
    for r in routes:
        if hasattr(r, "effective_route_contexts"):          # FastAPI >= 0.13x wraps include_router
            yield from r.effective_route_contexts()
        elif hasattr(r, "path"): yield r

def _routes(app, methods):
    out = []
    for r in _flat(app.routes):
        ms = set(getattr(r, "methods", None) or ())
        for m in ms & methods:
            if r.path.startswith(SKIP_PREFIX): continue
            out.append((m, r.path))
    return sorted(set(out))

def test_every_get_route_hides_other_workspace_and_owner(world, seeded):
    b = world["b"]; bad = []; n = 0
    for m, p in _routes(world["app"], {"GET"}):
        url = _fill(p, seeded["ids"])
        try: r = b.get(url)
        except Exception: continue
        n += 1
        for can in (CAN_A, CAN_O):
            if can in r.text: bad.append((url, r.status_code, can[:12]))
    assert n > 120, n
    assert not bad, bad

def test_object_routes_by_id_cannot_touch_other_workspace(world, seeded, monkeypatch):
    # The flows worker moves A's own cursors on its timer, with no request involved. It's paused here so that any change to fl_cursors during the
    # crawl is B's doing; test_flow_ticks_keep_cursor_bookkeeping_in_its_own_workspace covers what the worker itself writes.
    from operator_ai import flows
    monkeypatch.setattr(flows, "tick_all", lambda *a, **k: {})
    before = _digest(seeded["a_db"]); b = world["b"]; bad = []
    for m, p in _routes(world["app"], {"POST", "PUT", "PATCH", "DELETE"}):
        if "{" not in p or p.startswith("/t/") or "webhook" in p or "/s/" in p: continue
        url = _fill(p, seeded["ids"])
        try: r = b.request(m, url, json={})
        except Exception: continue
        if CAN_A in r.text or CAN_O in r.text: bad.append((m, url, r.status_code))
    assert not bad, bad
    assert _digest(seeded["a_db"]) == before, "workspace B's requests changed workspace A's data"

def _cursors(path):
    c = sqlite3.connect(path)
    try: return sorted(c.execute("SELECT tenant, source, last FROM fl_cursors").fetchall())
    finally: c.close()

def test_flow_ticks_keep_cursor_bookkeeping_in_its_own_workspace(world, seeded):
    from operator_ai import flows, tenancy
    ta, tb = world["ta"], world["tb"]; a_db, b_db = seeded["a_db"], tenancy.db_path(tenancy.get(tb))
    with tenancy.use(tenancy.get(ta)): flows.tick()
    a0 = _cursors(a_db); assert [r for r in a0 if r[0] == ta], "A's tick recorded no cursor, so this test would prove nothing"
    with tenancy.use(tenancy.get(tb)): flows.tick()
    assert _cursors(a_db) == a0, "a tick in workspace B changed workspace A's cursors"
    assert {r[0] for r in _cursors(b_db)} == {tb}, "workspace B holds cursor rows belonging to another workspace"
    assert not [r for r in a0 if r[0] == tb]
    canary_rows = [r for r in a0 if r[0] not in (ta,)]                     # the seeded canary row: a tick must neither adopt nor advance it
    with tenancy.use(tenancy.get(ta)): flows.tick()
    assert [r for r in _cursors(a_db) if r[0] not in (ta,)] == canary_rows

def test_other_workspace_door_rejects_session(world, seeded):
    b = world["b"]; ta = world["ta"]
    for p in (f"/t/{ta}/me", f"/t/{ta}/leads", f"/t/{ta}/queue"):
        r = b.get(p); assert r.status_code in (401, 403, 404), (p, r.status_code)
        assert CAN_A not in r.text
    tok = b.cookies.get("opai_session")
    c = TestClient(world["app"]); r = c.get(f"/t/{ta}/me", headers={"x-tenant-session": tok}); assert r.status_code in (401, 403, 404)

def test_memory_store_is_per_workspace(world, seeded):
    from operator_ai import tenancy, agent_memory
    with tenancy.use(world["tb"]):
        assert not any(CAN_A in json.dumps(x) for x in agent_memory.items("alpha-iso"))
        d = agent_memory.scope_dir("agent_memory")
    assert world["tb"] in str(d) and world["ta"] not in str(d)
    r = world["b"].get("/api/memories"); assert CAN_A not in r.text

def test_vault_blob_bound_to_its_workspace(world, seeded):
    from operator_ai import tenancy, connections
    a_vault = tenancy.tenant_dir(world["ta"]) / "secrets" / "vault.bin"; b_dir = tenancy.tenant_dir(world["tb"]) / "secrets"
    assert a_vault.exists()
    with tenancy.use(world["tb"]):
        assert connections.get("netlify", "token") in (None, "")
        b_dir.mkdir(parents=True, exist_ok=True)
        orig = (b_dir / "vault.bin").read_bytes() if (b_dir / "vault.bin").exists() else None
        (b_dir / "vault.bin").write_bytes(a_vault.read_bytes())
        try:
            with pytest.raises(connections.VaultError): connections._load()
        finally:
            if orig is None: (b_dir / "vault.bin").unlink()
            else: (b_dir / "vault.bin").write_bytes(orig)

def test_storage_paths_are_per_workspace(world, seeded):
    from operator_ai import tenancy, db, agent_memory, browse
    for tid in (world["ta"], world["tb"]):
        with tenancy.use(tid):
            root = tenancy.tenant_dir(tid)
            assert Path(db.path()).resolve().is_relative_to(root.resolve())
            for d in (agent_memory.scope_dir("agent_memory"), browse.shots_dir()):
                assert Path(d).resolve().is_relative_to(root.resolve()), d
    for bad in ("../x", "a/../../b", "A", "x", "owner/../../etc"):
        with pytest.raises(tenancy.TenantError): tenancy.tenant_dir(bad)

def test_video_cut_belongs_to_its_workspace(world, seeded):
    cid = seeded["ids"]["cut"]
    assert world["b"].get(f"/api/mbang/agent/cuts/{cid}").status_code in (403, 404)
    assert world["owner"].get(f"/api/mbang/agent/cuts/{cid}").status_code in (403, 404)

def test_funnel_site_admin_belongs_to_its_workspace(world, seeded):
    slug = seeded["ids"]["slug"]
    if not slug: pytest.skip("site build unavailable offline")
    for c in (world["b"], world["owner"]):
        for p in (f"/api/sites/{slug}", f"/api/sites/{slug}/submissions"):
            r = c.get(p); assert r.status_code in (403, 404), (p, r.status_code); assert CAN_A not in r.text

def test_cut_store_scoped_even_with_same_username(world, seeded):
    from operator_ai import tenancy, creative_cut
    cid = seeded["ids"]["cut"]
    with tenancy.use(world["tb"]): assert creative_cut.get(cid) is None
    with tenancy.use(world["ta"]): assert creative_cut.get(cid)["user"] == "alpha-iso"
    assert creative_cut.get(cid) is None   # owner workspace

def test_owner_creative_files_not_served_to_client(world, seeded):
    from operator_ai import creatives
    creatives.FILES.mkdir(parents=True, exist_ok=True); f = creatives.FILES / "isoowner_1.png"; f.write_bytes(b"\x89PNG" + CAN_O.encode())
    try:
        assert world["b"].get("/api/mbang/creatives/isoowner_1.png").status_code == 404
    finally: f.unlink()
