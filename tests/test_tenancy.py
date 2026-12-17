"""Multi-tenant isolation: separate databases, vaults (AES-GCM, tenant-bound AAD), settings, budgets, users/sessions,
queues and KB scopes. The course KB is owner-only ('not for resale')."""
import uuid, pytest
from operator_ai import tenancy, db, settings, connections, auth, chain

PW = "correct-horse-battery-1"
def tid(p="c"): return f"{p}{uuid.uuid4().hex[:8]}"
def client(name="Client", scope=None):
    t = tid("cl"); tenancy.provision(t, name, "client", scope, owner_username="boss", owner_password=PW); return t

def test_course_kb_refused_for_clients():
    with pytest.raises(tenancy.LicenceError): tenancy.provision(tid(), "X", "client", "course")
    t = client()
    with pytest.raises(tenancy.LicenceError): tenancy.set_kb_scope(t, "course")
    assert tenancy.get(t)["kb_scope"] == "empty"
    with tenancy.use(t): assert chain.kb_search("objection handling") == []

def test_retrieval_rechecks_licence_even_if_registry_tampered():
    t = client()
    row = {**tenancy.get(t), "kb_scope": "course"}              # simulate a tampered registry row
    with tenancy.use(row):
        with pytest.raises(tenancy.LicenceError): chain.kb_search("anything")

def test_bad_ids_and_reserved():
    for bad in ("api", "A1", "x", "../etc", "1abc", "a" * 40):
        with pytest.raises(tenancy.TenantError): tenancy.provision(bad, "X")
    with pytest.raises(tenancy.TenantError): tenancy.provision(tid(), "X", owner_username="u", owner_password="short")

def test_databases_settings_users_queues_are_separate():
    a, b = client("Alpha"), client("Beta")
    with tenancy.use(a):
        settings.put("brand", "Alpha Co"); db.enqueue(None, "sales", "dm", "instagram", "@alphaco", "s", "Hi there, quick question about your funnel.", {}, False)
        db.current_path() if hasattr(db, "current_path") else None
    with tenancy.use(b):
        assert settings.get("brand") == "Beta"
        assert db.q("SELECT COUNT(*) n FROM queue", one=True)["n"] == 0
        assert auth.login("boss", PW)                            # same username exists separately in B
    with tenancy.use(a):
        assert db.q("SELECT COUNT(*) n FROM queue", one=True)["n"] == 1
        assert settings.get("ai_token_budget") == 0              # new tenants: no AI spend approved
        assert settings.get("live_meta_enabled") is False and settings.get("live_calendar_enabled") is False

def test_session_from_one_tenant_is_unknown_in_another():
    a, b = client(), client()
    with tenancy.use(a): tok = auth.login("boss", PW)
    with tenancy.use(b): assert db.q("SELECT 1 FROM sessions WHERE token=?", (db.tok_hash(tok),), one=True) is None

def test_vault_is_per_tenant_and_bound_to_tenant():
    a, b = client(), client()
    with tenancy.use(a): connections.save("meta_ads", {"access_token": "EAA-tenant-a-secret", "app_secret": "s-a"}, "boss")
    with tenancy.use(b): assert not connections.get("meta_ads", "access_token")
    va, vb = tenancy.tenant_dir(a) / "secrets", tenancy.tenant_dir(b) / "secrets"
    # Directory order is unspecified. The synchronization file can come first.
    blob = (va / "vault.bin").read_bytes()
    assert all(b"EAA-tenant-a-secret" not in p.read_bytes() for p in va.iterdir() if p.is_file())
    assert b"EAA-tenant-a-secret" not in blob and blob.startswith(b"v2:")       # encrypted at rest
    # copying A's sealed vault AND key into B must fail closed (AAD binds the ciphertext to tenant A)
    import shutil
    for name in ("vault.bin", "vault.key"):
        shutil.copy(va / name, vb / name)
    with tenancy.use(b):
        with pytest.raises(connections.VaultError): connections.get("meta_ads")
        assert meta_gates_reason()
def meta_gates_reason():
    from operator_ai.live import meta
    return any("integrity" in r for r in meta.gates()["reasons"])

def test_suspended_tenant_cannot_be_bound():
    t = client(); tenancy.suspend(t)
    with pytest.raises(tenancy.TenantError):
        with tenancy.use(t): pass

def test_only_one_owner_tenant():
    if not any(t["kind"] == "owner" for t in tenancy.all_tenants()):
        tenancy.provision(tid("own"), "Owner", "owner")
    with pytest.raises(tenancy.TenantError): tenancy.provision(tid("own"), "Owner 2", "owner")
