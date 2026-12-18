"""IG/FB executor: Graph shapes for FB feed/photos, IG container->publish, inbox + 24h-window DM replies."""
import json, time, pytest
from operator_ai import tenancy, exec_hub as hub, connections
from operator_ai.areas import social_meta as SM
from tests.exec_fakes import net, tenant, OWNER, COACH, Resp  # noqa: F401

CONN = {"page_access_token": "EAAG-secret", "page_id": "555"}
IG_POST = {"network": "instagram", "caption": "Saturday class is back at 10am.", "image_url": "https://cdn.example/class.jpg"}

def test_practice_post_gated_offline(net):
    t = tenant()
    with tenancy.use(t):
        a = hub.propose("social_meta", "post", IG_POST, OWNER); assert a["status"] == "awaiting" and "Instagram" in a["summary"]["text"]
        d = hub.decide(a["id"], "approved", OWNER); assert d["status"] == "done" and d["result"]["media_id"].startswith("ig_")
    assert net.calls == []

def test_fb_feed_and_photo_shapes(net):
    net.on("POST", "/555/feed", {"id": "555_1"}); net.on("POST", "/555/photos", {"id": "9", "post_id": "555_2"})
    net.on("GET", "/555_1", {"id": "555_1", "permalink_url": "https://www.facebook.com/555/posts/1"}); net.on("GET", "/555_2", {"id": "555_2", "permalink_url": "https://www.facebook.com/555/posts/2"})   # Phase H: read back before "done"
    t = tenant("social_meta", CONN, live=True)
    with tenancy.use(t):
        d1 = hub.decide(hub.propose("social_meta", "post", {"network": "facebook", "message": "Open day Saturday.", "link": "https://acme.example"}, OWNER)["id"], "approved", OWNER)
        d2 = hub.decide(hub.propose("social_meta", "post", {"network": "facebook", "message": "New studio photo", "image_url": "https://cdn.example/s.jpg"}, OWNER)["id"], "approved", OWNER)
    assert d1["result"]["post_id"] == "555_1" and d2["result"]["post_id"] == "555_2"
    assert d1["status"] == d2["status"] == "done" and d1["result"]["confirmed"] is True and d2["result"]["confirmed"] is True
    assert d1["result"]["link"] == "https://www.facebook.com/555/posts/1" and d2["result"]["link"] == "https://www.facebook.com/555/posts/2"
    G = f"https://graph.facebook.com/{connections.GRAPH_VERSION}"
    assert [(c["method"], c["url"]) for c in net.calls] == [("POST", f"{G}/555/feed"), ("GET", f"{G}/555_1"), ("POST", f"{G}/555/photos"), ("GET", f"{G}/555_2")]   # each write, then its read-back
    w = [c for c in net.calls if c["method"] == "POST"]
    assert w[0]["url"] == f"https://graph.facebook.com/{connections.GRAPH_VERSION}/555/feed" and w[0]["data"] == {"message": "Open day Saturday.", "link": "https://acme.example", "access_token": "EAAG-secret"}
    assert w[1]["data"]["url"] == "https://cdn.example/s.jpg" and w[1]["data"]["caption"] == "New studio photo"
    assert "EAAG-secret" not in json.dumps(d1) + json.dumps(d2)

def test_ig_container_status_publish(net):
    net.on("GET", "/555", {"instagram_business_account": {"id": "1784"}}); net.on("POST", "/1784/media_publish", {"id": "M1"})
    net.on("POST", "/1784/media", {"id": "C1"}); net.on("GET", "/C1", {"status_code": "IN_PROGRESS"}, {"status_code": "FINISHED"})
    net.on("GET", "/M1", {"id": "M1", "permalink": "https://www.instagram.com/p/M1/"})   # Phase H: read back before "done"
    t = tenant("social_meta", CONN, live=True)
    with tenancy.use(t): d = hub.decide(hub.propose("social_meta", "post", IG_POST, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["media_id"] == "M1", d
    assert d["result"]["confirmed"] is True and d["result"]["link"] == "https://www.instagram.com/p/M1/"
    u = [c["url"].rsplit(f"/{connections.GRAPH_VERSION}/", 1)[1] for c in net.calls]
    assert u == ["555", "1784/media", "C1", "C1", "1784/media_publish", "M1"]   # the publish flow, then one read-back
    assert net.calls[-1]["method"] == "GET" and net.calls[-1]["params"]["fields"] == "id,permalink"
    assert net.calls[1]["data"]["image_url"] == IG_POST["image_url"] and net.calls[-2]["data"]["creation_id"] == "C1"

def test_validation():
    assert any("photo" in e for e in SM.validate_post({"network": "instagram", "caption": "x"}))
    assert any("30 hashtags" in e for e in SM.validate_post({**IG_POST, "caption": " ".join(f"#t{i}" for i in range(31))}))
    assert any("guarantee" in e for e in SM.validate_post({"network": "facebook", "message": "Guaranteed results"}))

def test_expired_token_maps_to_auth(net):
    net.on("POST", "/555/feed", Resp(400, {"error": {"message": "Error validating access token: Session has expired", "type": "OAuthException", "code": 190}}))
    t = tenant("social_meta", CONN, live=True)
    with tenancy.use(t): d = hub.decide(hub.propose("social_meta", "post", {"network": "facebook", "message": "Hi"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "failed" and d["error"]["kind"] == "auth" and "Page token" in d["error"]["message"]

def test_inbox_and_reply_window(net):
    recent = time.strftime("%Y-%m-%dT%H:%M:%S+0000", time.gmtime(time.time() - 600))
    net.on("GET", "/555/conversations", {"data": [{"messages": {"data": [{"message": "Price?", "from": {"id": "77", "name": "Sam"}, "created_time": recent}]}},
                                                  {"messages": {"data": [{"message": "Thanks", "from": {"id": "555", "name": "Acme"}, "created_time": recent}]}}]})
    net.on("GET", "/555", {"instagram_business_account": {"id": "888"}})
    net.on("POST", "/555/messages", {"message_id": "mid1"})
    t = tenant("social_meta", CONN, live=True)
    with tenancy.use(t):
        inbox = hub.propose("social_meta", "inbox", {}, OWNER); assert inbox["status"] == "done"
        rows = inbox["result"]["unanswered"]; assert len(rows) == 1 and rows[0]["name"] == "Sam" and rows[0]["can_reply"]   # messenger + instagram return the same fake: deduped
        reps = [{**rows[0], "text": "Hi Sam, I'll confirm prices shortly."}, {**rows[0], "name": "Old", "last_user_at": time.time() - 2 * 86400, "text": "late"}]
        a = hub.propose("social_meta", "reply", {"replies": reps}, OWNER); assert a["status"] == "awaiting"
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["result"]["sent"] == 1 and d["result"]["skipped"][0]["why"].startswith("outside")
    m = [c for c in net.calls if c["url"].endswith("/messages")]; assert len(m) == 1
    assert m[0]["data"]["messaging_type"] == "RESPONSE" and json.loads(m[0]["data"]["recipient"]) == {"id": "77"}
    assert "AI assistant" in json.loads(m[0]["data"]["message"])["text"]
    assert [c["params"]["platform"] for c in net.calls if c["url"].endswith("/conversations")] == ["messenger", "instagram"] * 2  # inbox and pre-send recheck

def test_coach_cannot_approve(net):
    t = tenant()
    with tenancy.use(t):
        a = hub.propose("social_meta", "post", IG_POST, COACH)
        with pytest.raises(PermissionError): hub.decide(a["id"], "approved", COACH)

def test_chat_practice_post_inbox_reply(net):
    from operator_ai import agent_exec as X
    from tests.test_agent_exec import T
    t = tenant()
    with tenancy.use(t):
        tp = T("post to instagram: Saturday class is back at 10am https://cdn.example/class.jpg"); X.TOOLS["social_post"](tp, 1, {}, OWNER)
        a = tp.cards("ex_action")[0]["action"]; assert a["status"] == "awaiting" and a["payload"]["caption"] == "Saturday class is back at 10am" and a["payload"]["image_url"]
        tn = T("post to instagram: no photo here"); X.TOOLS["social_post"](tn, 1, {}, OWNER); assert "photo" in tn.said[-1]
        ti = T("check my instagram dms"); X.TOOLS["social_inbox"](ti, 1, {}, OWNER)
        assert ti.cards("ex_table")[0]["rows"][0]["from"].startswith("Demo:")
        tr = T("reply to my dms"); X.TOOLS["social_reply"](tr, 1, {}, OWNER)
        r = tr.cards("ex_action")[0]["action"]; assert r["status"] == "awaiting" and [x["name"] for x in r["payload"]["replies"]] == ["Demo: Sam"]   # Jo is outside 24h
    assert net.calls == []


def test_content_question_is_not_a_publish():
    from operator_ai import agent_plus as AP, agent_exec as AX
    from tests.exec_fakes import OWNER
    AX._load_area_chat()
    r = AP.fast_plan("What should I post on Instagram this week to get coaching leads?", 1, OWNER)
    assert r and r[0]["calls"][0]["tool"] == "coach", r   # a content question goes to the coach, never to the publisher
