"""Discord area: posts go out as the PLATFORM bot (Authorization: Bot <OPERATOR_DISCORD_BOT_TOKEN>) after approval, only into a
channel of the member's own connected guild; no bot token -> a setup error and no network call. Offline (exec_fakes)."""
import json
import pytest
from operator_ai import tenancy, exec_hub as hub, oauth_connect as oc
from operator_ai.areas import community_discord as cd
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401

GID, CH, OTHER = "123456789012345678", "223456789012345678", "999999999999999999"
BOT = "fake-bot-token-for-tests"


@pytest.fixture(autouse=True)
def bot(monkeypatch):
    monkeypatch.setattr(oc, "_secret_file", lambda: {})
    monkeypatch.setenv("OPERATOR_DISCORD_BOT_TOKEN", BOT)


def _t(gid=GID): return tenant("discord", {"access_token": "dc_user", "guild_id": gid, "guild_name": "Acme"}, live=True, area="community_discord")


def test_post_waits_for_approval_then_posts_as_the_bot(net):
    net.on("GET", f"/api/v10/channels/{CH}/messages/333", {"id": "333", "channel_id": CH})   # Phase H: the post is read back before "done"
    net.on("GET", f"/api/v10/channels/{CH}", {"id": CH, "guild_id": GID})
    net.on("POST", f"/api/v10/channels/{CH}/messages", {"id": "333"})
    with tenancy.use(_t()):
        a = hub.propose("community_discord", "post_message", {"channel_id": CH, "content": "Welcome in!"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"] == {"message_id": "333", "channel_id": CH, "confirmed": True,
                                                    "link": f"https://discord.com/channels/{GID}/{CH}/333"}
    assert [x["url"] for x in net.calls if x["method"] == "GET"][-1].endswith(f"/channels/{CH}/messages/333")
    post = [x for x in net.calls if x["method"] == "POST"][0]
    assert post["headers"]["Authorization"] == f"Bot {BOT}" and post["json"]["content"] == "Welcome in!"
    assert post["json"]["allowed_mentions"] == {"parse": []} and BOT not in json.dumps(d) and "dc_user" not in json.dumps(d)


def test_channel_in_another_members_server_is_refused(net):
    net.on("GET", f"/api/v10/channels/{CH}", {"id": CH, "guild_id": OTHER})
    with tenancy.use(_t()):
        d = hub.decide(hub.propose("community_discord", "post_message", {"channel_id": CH, "content": "hi"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "failed" and not [x for x in net.calls if x["method"] == "POST"]


def test_missing_bot_token_is_a_setup_error_with_no_call(net, monkeypatch):
    monkeypatch.delenv("OPERATOR_DISCORD_BOT_TOKEN")
    with tenancy.use(_t()):
        d = hub.propose("community_discord", "list_channels", {}, OWNER)
    assert d["status"] == "failed" and "bot" in json.dumps(d).lower() and not net.calls
    ok, why = cd._t({"guild_id": GID, "guild_name": "Acme"})
    assert not ok and "OPERATOR_DISCORD_BOT_TOKEN" in why


def test_create_channel_is_write_gated_and_list_is_read_only(net):
    net.on("POST", f"/api/v10/guilds/{GID}/channels", {"id": "444", "name": "wins"})
    net.on("GET", "/api/v10/channels/444", {"id": "444", "guild_id": GID})   # Phase H: the new channel is read back before "done"
    net.on("GET", f"/api/v10/guilds/{GID}/channels", [{"id": CH, "name": "general", "type": 0}, {"id": "5", "name": "Voice", "type": 2}])
    with tenancy.use(_t()):
        l = hub.propose("community_discord", "list_channels", {}, OWNER)
        assert l["status"] == "done" and l["result"] == {"channels": [{"id": CH, "name": "general"}]}
        a = hub.propose("community_discord", "create_text_channel", {"name": "Wins This Week!"}, OWNER); assert a["status"] == "awaiting"
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and [x for x in net.calls if x["method"] == "POST"][0]["json"] == {"name": "wins-this-week", "type": 0}
    assert d["result"]["confirmed"] is True and d["result"]["link"] == f"https://discord.com/channels/{GID}/444"


def test_no_guild_and_bad_ids_fail_before_any_call(net):
    with pytest.raises(hub.ExError):   # a grant without a server is never "ready", so it can't even go live; the helper refuses too
        cd._guild({"mode": "live", "conn": {"guild_id": ""}})
    with tenancy.use(_t()):
        assert hub.decide(hub.propose("community_discord", "post_message", {"channel_id": "abc", "content": "x"}, OWNER)["id"], "approved", OWNER)["status"] == "failed"
    assert not net.calls


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        d = hub.decide(hub.propose("community_discord", "post_message", {"channel_id": CH, "content": "hi"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and not net.calls
