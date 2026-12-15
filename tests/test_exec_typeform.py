"""Typeform area: form create / add fields / webhook are write-gated with Typeform's shapes; responses are a read."""
import json
from operator_ai import tenancy, exec_hub as hub
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401


def _t(): return tenant("typeform", {"token": "tf_secret"}, live=True, area="typeform")


def test_create_form_waits_then_posts(net):
    net.on("POST", "api.typeform.com/forms", {"id": "AbC123", "_links": {"display": "https://x.typeform.com/to/AbC123"}})
    net.on("GET", "api.typeform.com/forms/AbC123", {"id": "AbC123", "_links": {"display": "https://x.typeform.com/to/AbC123"}})   # Phase H: read back before "done"
    with tenancy.use(_t()):
        a = hub.propose("typeform", "create_form", {"title": "Discovery call", "fields": [
            {"title": "Your email", "type": "email", "required": True}, {"title": "Budget", "type": "multiple_choice", "choices": ["<1k", "1k+"]}]}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["form_id"] == "AbC123"
    assert d["result"]["confirmed"] is True and d["result"]["link"] == "https://x.typeform.com/to/AbC123"
    assert [(x["method"], x["url"]) for x in net.calls[1:]] == [("GET", "https://api.typeform.com/forms/AbC123")]
    c = net.calls[0]
    assert c["url"] == "https://api.typeform.com/forms" and c["headers"]["Authorization"] == "Bearer tf_secret"
    assert c["json"] == {"title": "Discovery call", "fields": [{"title": "Your email", "type": "email", "validations": {"required": True}},
                                                              {"title": "Budget", "type": "multiple_choice", "properties": {"choices": [{"label": "<1k"}, {"label": "1k+"}]}}]}
    assert "tf_secret" not in json.dumps(d)


def test_add_fields_keeps_existing_and_webhook_https_only(net):
    net.on("GET", "/forms/AbC123/webhooks/mbang", {"tag": "mbang", "url": "https://hooks.example.com/tf", "enabled": True})   # Phase H: the webhook's read-back (before the broader form route)
    net.on("GET", "/forms/AbC123", {"id": "AbC123", "title": "T", "settings": {"is_public": True}, "fields": [{"id": "f1", "title": "Old", "type": "short_text"}]},
           {"id": "AbC123", "title": "T", "fields": [{"id": "f1", "title": "Old", "type": "short_text"}, {"id": "f2", "title": "Phone", "type": "phone_number"}]})   # Phase H: the second read is the read-back, with the new field
    net.on("PUT", "/forms/AbC123/webhooks/mbang", {})
    net.on("PUT", "/forms/AbC123", {})
    with tenancy.use(_t()):
        ad = hub.decide(hub.propose("typeform", "add_fields", {"form_id": "AbC123", "fields": [{"title": "Phone", "type": "phone_number"}]}, OWNER)["id"], "approved", OWNER)
        bad = hub.decide(hub.propose("typeform", "register_webhook", {"form_id": "AbC123", "url": "http://insecure.example.com"}, OWNER)["id"], "approved", OWNER)
        wh = hub.decide(hub.propose("typeform", "register_webhook", {"form_id": "AbC123", "url": "https://hooks.example.com/tf"}, OWNER)["id"], "approved", OWNER)
        badtype = hub.decide(hub.propose("typeform", "create_form", {"title": "x", "fields": [{"title": "x", "type": "payment"}]}, OWNER)["id"], "approved", OWNER)
    assert ad["status"] == "done" and ad["result"]["fields"] == 2
    put = [x for x in net.calls if x["method"] == "PUT" and x["url"].endswith("/forms/AbC123")][0]["json"]
    assert put["settings"] == {"is_public": True} and [f["title"] for f in put["fields"]] == ["Old", "Phone"]
    assert bad["status"] == "failed" and wh["status"] == "done" and badtype["status"] == "failed"
    assert ad["result"]["confirmed"] is True and wh["result"]["confirmed"] is True
    assert [x["method"] for x in net.calls if x["url"].endswith("/webhooks/mbang")] == ["PUT", "GET"]
    assert [x for x in net.calls if x["url"].endswith("/webhooks/mbang")][0]["json"] == {"url": "https://hooks.example.com/tf", "enabled": True, "verify_ssl": True}


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        d = hub.decide(hub.propose("typeform", "create_form", {"title": "x", "fields": [{"title": "Name"}]}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and d["mode"] == "practice" and not net.calls
