"""bot-fix: uptime monitors probe /healthz and /readyz (and /health, /ready, /api/health) with HEAD. Each must answer like GET, never 405,
both on the inner app and behind the public edge."""
import pytest
from fastapi.testclient import TestClient

PATHS = ("/health", "/healthz", "/ready", "/readyz", "/api/health")

@pytest.mark.parametrize("edge", [False, True])
def test_head_on_probes_is_not_405(monkeypatch, edge):
    if edge: monkeypatch.setenv("OPERATOR_PUBLIC_EDGE", "1")
    from operator_ai.app import app
    c = TestClient(app)
    for p in PATHS:
        g, h = c.get(p), c.head(p)
        assert h.status_code != 405, (p, h.status_code)
        assert h.status_code == g.status_code, (p, g.status_code, h.status_code)
        assert h.content == b"", p
