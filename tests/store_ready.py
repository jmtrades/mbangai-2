"""Readiness checks against the real knowledge store.

Eight payloads are Git LFS. A checkout that has not run `git lfs pull` still has the pointer files, and /ready is 503
on purpose (operator_ai/lfs_check.py, the same check the app uses). Tests whose subject is a healthy box skip until
the payloads are present. Tests that also check something else (disk, a test switch, auth) keep those assertions and
only require HTTP 200 when the store is actually hydrated.
"""
import pytest

def unhydrated():
    try:
        from operator_ai import lfs_check
        return not lfs_check.state().get("ok")
    except Exception:
        return True

def expected_hydration():
    from operator_ai import lfs_check
    files = lfs_check.state()
    return "pointer_files" if files["pointers"] else "missing_files" if files["missing"] else "ok"

needs_hydrated_store = pytest.mark.skipif(
    unhydrated(),
    reason="knowledge store files are still Git LFS pointers or are missing; git lfs pull and these checks run",
)

def assert_ready_if_hydrated(response):
    """Nothing else is wrong. A hydrated store is ready. Pointer files are the honest 503, not a pretended 200."""
    body = response.json()
    if body.get("ks_hydration") in ("pointer_files", "missing_files"):
        assert body["ks_hydration"] == expected_hydration(), body
        assert response.status_code == 503 and body.get("ready") is False, body
        return
    assert response.status_code == 200 and body.get("ready") is True, response.text
