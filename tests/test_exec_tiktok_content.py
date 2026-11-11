"""TikTok Content Posting area: Direct Post reads creator_info first and refuses a privacy level TikTok doesn't allow (unaudited
apps: SELF_ONLY only); every post is send-gated. Offline (exec_fakes)."""
import json
import pytest
from operator_ai import tenancy, exec_hub as hub, oauth_connect as oc
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401

OK = {"error": {"code": "ok"}}


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    monkeypatch.setattr(oc, "_secret_file", lambda: {})


def _t(): return tenant("tiktok_content", {"token": "tt_user", "open_id": "oid_123"}, live=True, area="tiktok_content")


def test_direct_post_private_after_creator_info(net):
    net.on("POST", "/v2/post/publish/creator_info/query/", {"data": {"privacy_level_options": ["SELF_ONLY"], "creator_nickname": "coachjo"}, **OK})
    net.on("POST", "/v2/post/publish/video/init/", {"data": {"publish_id": "v_pub_url~v2.123"}, **OK})
    with tenancy.use(_t()):
        a = hub.propose("tiktok_content", "direct_post", {"video_url": "https://media.mbangai.com/v/clip.mp4", "caption": "3 hooks that work"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"] == {"publish_id": "v_pub_url~v2.123", "privacy": "SELF_ONLY", "creator": "coachjo"}
    init = net.calls[1]
    assert init["headers"]["Authorization"] == "Bearer tt_user" and init["json"]["source_info"] == {"source": "PULL_FROM_URL", "video_url": "https://media.mbangai.com/v/clip.mp4"}
    assert init["json"]["post_info"]["privacy_level"] == "SELF_ONLY" and "tt_user" not in json.dumps(d)


def test_public_post_refused_while_unaudited(net):
    net.on("POST", "/v2/post/publish/creator_info/query/", {"data": {"privacy_level_options": ["SELF_ONLY"]}, **OK})
    with tenancy.use(_t()):
        d = hub.decide(hub.propose("tiktok_content", "direct_post", {"video_url": "https://media.mbangai.com/v/a.mp4", "privacy": "PUBLIC_TO_EVERYONE"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "failed" and "SELF_ONLY" in json.dumps(d) and not any("/video/init/" in x["url"] for x in net.calls)


def test_inbox_upload_is_send_gated(net):
    net.on("POST", "/v2/post/publish/inbox/video/init/", {"data": {"publish_id": "v_inbox_1"}, **OK})
    with tenancy.use(_t()):
        a = hub.propose("tiktok_content", "send_to_inbox", {"video_url": "https://media.mbangai.com/v/a.mp4"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["publish_id"] == "v_inbox_1"


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        assert hub.decide(hub.propose("tiktok_content", "direct_post", {"video_url": "https://media.mbangai.com/v/a.mp4"}, OWNER)["id"], "approved", OWNER)["status"] == "done"
    assert not net.calls
