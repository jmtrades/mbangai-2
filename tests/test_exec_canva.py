"""Canva area: autofill and export are write-gated async jobs; job_status reads them back; a 403 on brand templates becomes a
clear "needs Canva Enterprise" message. Offline (exec_fakes)."""
import json
import pytest
from operator_ai import tenancy, exec_hub as hub, oauth_connect as oc
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    monkeypatch.setattr(oc, "_secret_file", lambda: {})


def _t(): return tenant("canva", {"token": "cv_user", "user_id": "UAbc123"}, live=True, area="canva")


def test_autofill_template_then_job_status(net):
    net.on("POST", "api.canva.com/rest/v1/autofills", {"job": {"id": "job_auto_1", "status": "in_progress"}})
    net.on("GET", "api.canva.com/rest/v1/autofills/job_auto_1", {"job": {"id": "job_auto_1", "status": "success",
           "result": {"type": "create_design", "design": {"url": "https://www.canva.com/design/DAF1/edit"}}}})
    with tenancy.use(_t()):
        a = hub.propose("canva", "autofill_template", {"template_id": "DAFtpl123", "fields": {"headline": "Scale to 10k", "cta": "Book a call"}}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
        assert d["status"] == "done" and d["result"] == {"job_id": "job_auto_1", "status": "in_progress", "kind": "autofill", "confirmed": True}   # Phase H: the job was read back
        assert [(x["method"], x["url"]) for x in net.calls] == [("POST", "https://api.canva.com/rest/v1/autofills"), ("GET", "https://api.canva.com/rest/v1/autofills/job_auto_1")]
        s = hub.propose("canva", "job_status", {"kind": "autofill", "job_id": "job_auto_1"}, OWNER)
    c = net.calls[0]
    assert c["method"] == "POST" and c["headers"]["Authorization"] == "Bearer cv_user" and c["json"]["brand_template_id"] == "DAFtpl123"
    assert c["json"]["data"]["headline"] == {"type": "text", "text": "Scale to 10k"}
    assert s["result"]["status"] == "success" and s["result"]["design"] == "https://www.canva.com/design/DAF1/edit"
    assert "cv_user" not in json.dumps(d)


def test_export_design_is_write_gated(net):
    net.on("GET", "api.canva.com/rest/v1/exports/job_exp_1", {"job": {"id": "job_exp_1", "status": "in_progress"}})   # Phase H: read back before "done"
    net.on("POST", "api.canva.com/rest/v1/exports", {"job": {"id": "job_exp_1", "status": "in_progress"}})
    with tenancy.use(_t()):
        a = hub.propose("canva", "export_design", {"design_id": "DAFdesign1", "format": "png"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and net.calls[0]["json"] == {"design_id": "DAFdesign1", "format": {"type": "png"}}
    assert d["result"]["confirmed"] is True and [(x["method"], x["url"]) for x in net.calls] == [("POST", "https://api.canva.com/rest/v1/exports"), ("GET", "https://api.canva.com/rest/v1/exports/job_exp_1")]


def test_brand_template_403_says_enterprise(net):
    from tests.exec_fakes import Resp
    net.on("GET", "api.canva.com/rest/v1/brand-templates", Resp(403, {"code": "permission_denied", "message": "Not allowed"}))
    with tenancy.use(_t()):
        d = hub.propose("canva", "list_brand_templates", {}, OWNER)
    assert d["status"] == "failed" and "Enterprise" in json.dumps(d)


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        assert hub.decide(hub.propose("canva", "create_design", {"title": "Deck"}, OWNER)["id"], "approved", OWNER)["status"] == "done"
    assert not net.calls
