"""Local fictional workspaces. No third-party traffic, publishing or paid tools."""

from fastapi.testclient import TestClient
from operator_ai import tenancy, flows, exec_hub, meta_ads, office, webinar_system, db
from tests.test_tenant_isolation_matrix import world, seeded  # noqa: F401


def test_six_workspace_boundaries_and_no_session(world, seeded, monkeypatch):
    from operator_ai import api_custom_domains

    monkeypatch.setattr(api_custom_domains.CD, "limit", lambda: 1)
    user = {"username": "alpha-iso", "role": "owner"}
    with tenancy.use(tenancy.get(world["ta"])):
        fid = flows.create_flow(user, {"name": "DEMO Alpha"})["id"]
        exec_hub._init()
        meta_ads.init()
        db.x(
            "INSERT INTO ex_actions(id,area,op,status,mode,by) VALUES('demo-ex','pipedrive','find','done','practice',?)",
            (user["username"],),
        )
        db.x(
            "INSERT INTO meta_actions(id,kind,status,mode,by) VALUES('demo-ad','draft','done','practice',?)",
            (user["username"],),
        )
        did = office.add_deal(user, {"name": "DEMO A deal"})["id"]
        webinar_system.save(
            {
                "id": "demowebinar123",
                "tenant": world["ta"],
                "username": user["username"],
                "demo": True,
            }
        )
    slug = seeded["ids"]["slug"]
    assert slug
    routes = [
        ("get", f"/api/flows/{fid}"),
        ("get", "/api/mbang/exec/actions/demo-ex"),
        ("get", "/api/mbang/meta/actions/demo-ad"),
        ("patch", f"/api/office/deals/{did}"),
        ("post", f"/api/mbang/sites/{slug}/domain"),
        ("post", "/api/webinar/ops/demowebinar123/auto"),
    ]
    guest = TestClient(world["app"])
    for method, route in routes:
        opts = {} if method == "get" else {"json": {}}
        assert guest.request(method, route, **opts).status_code in (401, 403), route
        response = world["b"].request(method, route, **opts)
        assert response.status_code in (403, 404), (route, response.status_code)
    with tenancy.use(tenancy.get(world["ta"])):
        assert office.get_deal(did)["name"] == "DEMO A deal"
        assert not webinar_system.load("demowebinar123").get("auto_rejoin")
