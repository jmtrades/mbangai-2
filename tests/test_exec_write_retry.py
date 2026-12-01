"""When the executor hub may repeat a request after a provider error. A POST with nothing to stop a repeat must not be repeated after a 5xx.
CONTROLLED: a fake at the requests boundary, no network."""
import pytest
from operator_ai import community_ops as C, exec_hub as hub, settings, tenancy
from tests.exec_fakes import net, tenant, OWNER, Resp  # noqa: F401

SLACK = "https://slack.com/api/chat.postMessage"


def _http():
    hub.load_areas()
    return hub.Http("notify", "live")


@pytest.mark.parametrize("code", [500, 502, 503, 504])
def test_a_plain_post_is_held_after_a_5xx_and_sent_once(net, code):
    net.on("POST", "chat.postMessage", Resp(code, {}), {"ok": True, "ts": "1"})
    with pytest.raises(hub.ExError) as e: _http().req("POST", SLACK, json_body={"text": "x"})
    assert e.value.kind == "unknown" and e.value.code == code and e.value.retry is False and len(net.calls) == 1


def test_a_post_with_an_idempotency_key_may_repeat_and_keeps_its_key(net):
    net.on("POST", "/v1/refunds", Resp(503, {}), {"id": "re_1"})
    hub.load_areas()
    assert hub.Http("stripe_pay", "live").req("POST", "https://api.stripe.com/v1/refunds", headers={"Idempotency-Key": "k1"}, data={"amount": 1}) == {"id": "re_1"}
    assert [c["headers"]["Idempotency-Key"] for c in net.calls] == ["k1", "k1"]


def test_stripe_writes_in_an_action_get_a_key_so_they_may_repeat(net):
    net.on("POST", "/v1/prices", Resp(503, {}), {"id": "price_1"})
    hub.load_areas()
    assert hub.Http("stripe_pay", "live", action="ex_1").req("POST", "https://api.stripe.com/v1/prices", data={}) == {"id": "price_1"}
    assert len({c["headers"]["Idempotency-Key"] for c in net.calls}) == 1 and len(net.calls) == 2


def test_429_is_still_retried_because_the_provider_did_not_act(net):
    net.on("POST", "chat.postMessage", Resp(429, {}), {"ok": True, "ts": "1"})
    assert _http().req("POST", SLACK, json_body={"text": "x"})["ts"] == "1" and len(net.calls) == 2


@pytest.mark.parametrize("url", ["https://oauth2.googleapis.com/token", "https://auth.calendly.com/oauth/token", "https://www.googleapis.com/calendar/v3/freeBusy",
                                 "https://slack.com/api/auth.test", "https://googleads.googleapis.com/v1/customers/1/googleAds:searchStream",
                                 "https://services.leadconnectorhq.com/contacts/upsert", "https://api.porkbun.com/api/json/v3/ping"])
def test_posts_that_only_read_or_overwrite_the_same_record_may_repeat(net, url, monkeypatch):
    from operator_ai.live import ghl_http   # sandbox run S1: the location guard has its own tests (test_s01_ghl_guard); this one is about retries only
    monkeypatch.setattr(ghl_http, "hub_check", lambda *a, **k: None)
    net.on("POST", url, Resp(503, {}), {"ok": True})
    assert _http().req("POST", url, json_body={})["ok"] is True and len(net.calls) == 2


@pytest.mark.parametrize("method", ["GET", "PUT", "DELETE"])
def test_other_methods_keep_their_retry(net, method):
    net.on(method, "example.invalid", Resp(503, {}), {"ok": True})
    assert _http().req(method, "https://example.invalid/x")["ok"] is True and len(net.calls) == 2


def test_a_community_post_that_hits_a_5xx_is_held_and_asking_again_returns_the_held_action(net):
    net.on("POST", "/sendMessage", Resp(502, {}), {"ok": True, "result": {"message_id": 7}})
    v = {"platform": "telegram", "token": "111:DEMO", "account": "demo", "channel": "-100"}
    t = tenant("community", v, live=True, area="community_live", practice=False)
    with tenancy.use(t):
        settings.put("live_telegram_enabled", True, "test")
        C.set_permission(t, "demo", "-100", "boss", "announcement_permission", True)
        text = "Please read the pinned group rules before posting this week."
        a = C.propose_post(t, "demo", "-100", text, user=OWNER)["action"]
        assert hub.decide(a["id"], "approved", OWNER)["status"] == "unknown"
        assert C.propose_post(t, "demo", "-100", text, user=OWNER)["action"]["id"] == a["id"]
    assert len([c for c in net.calls if c["method"] == "POST"]) == 1


def test_a_notification_that_hits_a_5xx_is_held(net):
    net.on("POST", "chat.postMessage", Resp(500, {}), {"ok": True, "ts": "1"})
    t = tenant("notify", {"channel": "slack", "token": "xoxb-DEMO", "target": "C1"}, live=True, practice=False)
    with tenancy.use(t):
        a = hub.propose("notify", "send", {"text": "A booking just came in."}, OWNER)
        assert hub.decide(a["id"], "approved", OWNER)["status"] == "unknown"
    assert len(net.calls) == 1
