"""K-12: a user-entered workspace name is never brand-scrubbed (/api/me shows "MBANG-TEST Clinic")."""
import uuid
from operator_ai import tenancy, app as A

def test_own_tenant_name_survives_scrub():
    import tests.audit596_kit  # noqa: F401  (initialises the db)
    t = f"k{uuid.uuid4().hex[:8]}"; tenancy.provision(t, "MBANG-TEST Clinic", "client", owner_username=f"{t}@example.invalid", owner_password="correct-horse-battery-1")
    with tenancy.use(t):
        out = A.client_scrub_text('{"display": "MBANG-TEST Clinic", "x": "MBang said hi"}', prog=False)
    assert '"MBANG-TEST Clinic"' in out and "the programme said hi" in out
