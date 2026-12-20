"""Fictional Page grants, no social network or send traffic."""

import json
import time
import urllib.parse

import pytest
from fastapi import HTTPException

from operator_ai import (
    connections,
    db,
    dm_setter,
    exec_hub,
    meta_ads,
    settings,
    setter_policy,
    social_connect,
    tenancy,
)
from operator_ai.areas import social_meta
from tests.exec_fakes import net, OWNER, tenant, _mark_tested  # noqa: F401
from tests.test_exec_social import CONN
from tests.test_setter_workflows import inbound


class Pages:
    def request(self, method, path, op, params):
        assert method == "GET" and path == "me/accounts"
        if params.get("after"):
            return {
                "data": [
                    {
                        "id": "555",
                        "name": "DEMO Studio",
                        "access_token": CONN["page_access_token"],
                        "instagram_business_account": {"id": "888"},
                    }
                ]
            }
        return {
            "data": [
                {
                    "id": "111",
                    "name": "DEMO Clinic",
                    "access_token": CONN["page_access_token"],
                }
            ],
            "paging": {"next": "ignored", "cursors": {"after": "two"}},
        }


def stage():
    return social_connect.stage(
        Pages(), "boss", time.time(), connections.generation("social_meta")
    )


def test_page_selection_owner_only_scoped_verified_and_single_use(net):
    with tenancy.use(tenant()):
        stage()
        assert not social_connect.choices("other")["pages"]
        options = social_connect.choices("boss")
        assert [p["instagram"] for p in options["pages"]] == [False, True]
        assert CONN["page_access_token"] not in json.dumps(options)
        assert not connections.get("social_meta")
        for user, pid in [("other", "555"), ("boss", "222")]:
            with pytest.raises(ValueError):
                social_connect.select(user, pid, options["revision"])
        net.on(
            "GET", "/555", {"id": "555", "instagram_business_account": {"id": "888"}}
        )
        assert social_connect.select("boss", "555", options["revision"])["ok"]
        assert connections.get("social_meta", "ig_user_id") == "888"
        assert not social_connect.choices("boss")["pages"]
        assert not net.urls("POST")
        assert all("access_token" not in c["params"] for c in net.calls)
        assert CONN["page_access_token"] not in json.dumps(db.q("SELECT * FROM audit"))
        with pytest.raises(ValueError):
            social_connect.select("boss", "111", options["revision"])


def test_changed_grant_and_changed_ig_never_rebind(net):
    with tenancy.use(tenant()):
        stage()
        revision = social_connect.choices("boss")["revision"]
        net.on(
            "GET", "/555", {"id": "555", "instagram_business_account": {"id": "889"}}
        )
        with pytest.raises(ValueError):
            social_connect.select("boss", "555", revision)
        assert not connections.get("social_meta")
        connections.clear("social_meta", "boss")
        assert not social_connect.choices("boss")["pages"]
        with pytest.raises(ValueError):
            social_connect.select("boss", "555", revision)


def test_social_oauth_never_uses_ads_configuration_or_replaces_ads(monkeypatch):
    with tenancy.use(tenant()):
        monkeypatch.setattr(
            meta_ads,
            "app_config",
            lambda: {"ready": True, "app_id": "1234", "config_id": "ads"},
        )
        monkeypatch.delenv("OPERATOR_META_LOGIN_CONFIG_ID_SOCIAL", raising=False)
        url = meta_ads.oauth_start("https://example.invalid/oauth", "boss", social=True)
        args = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        assert "config_id" not in args and "ads_management" not in args["scope"][0]
        state = args["state"][0]

        class Login(Pages):
            def __init__(self, *a, **k):
                pass

            def request(self, method, path, op, params):
                if path == "oauth/access_token":
                    return {"access_token": CONN["page_access_token"]}
                return super().request(method, path, op, params)

        monkeypatch.setattr(meta_ads, "Graph", Login)
        before = connections.generation("meta_ads")
        assert meta_ads.oauth_callback("demo", state, "boss")["choose_page"]
        assert connections.generation("meta_ads") == before
        assert not connections.get("social_meta")
        with pytest.raises(meta_ads.MetaError):
            meta_ads.oauth_callback("demo", state, "boss")


def test_check_both_inboxes_no_content_no_send(net):
    with tenancy.use(tenant("social_meta", dict(CONN, ig_user_id="888"), live=True)):
        _mark_tested("social_meta")
        net.on("GET", "/555/conversations", {"data": []}, {"unexpected": True})
        net.on(
            "GET", "/555", {"id": "555", "instagram_business_account": {"id": "888"}}
        )
        with pytest.raises(HTTPException):
            dm_setter.configure({"role": "student"}, {"check_inbox": True})
        checked = dm_setter.configure(OWNER, {"check_inbox": True})
        assert checked["inbox"] == {"messenger": "readable", "instagram": "unverified"}
        assert not net.urls("POST")
        assert all(
            c["params"]["fields"] == "id"
            for c in net.calls
            if c["url"].endswith("/conversations")
        )


@pytest.mark.parametrize(
    "earlier,expected",
    [
        ("Please let me talk to a real person", "human"),
        ("a" * 340 + " do not reply", "suppressed"),
        ("no me llames", "suppressed"),
        ("I want to talk to someone", "human"),
    ],
)
def test_safety_intent_survives_followup_and_display_clipping(net, earlier, expected):
    with tenancy.use(tenant("social_meta", dict(CONN, ig_user_id="888"), live=True)):
        now = time.time()
        convo = inbound("Can I book?")
        convo["messages"]["data"].extend(
            inbound(earlier, "older", ago=15)["messages"]["data"]
        )
        net.on("GET", "/555/conversations", {"data": []}, {"data": [convo]})
        ctx = exec_hub.ctx_for("social_meta", "live")
        row = social_meta.run_inbox(
            exec_hub.Http("social_meta", "live"), {}, ctx, context=True
        )["unanswered"][0]
        assert dm_setter._intent(row) == expected
        dm_setter.process(row, OWNER, ctx, {"started": now - 100}, now)
        assert not dm_setter.can_reply(row, row, ctx)
        assert not net.urls("POST")
        assert dm_setter._state(dm_setter._key(row, ctx))["state"] == expected
        assert dm_setter.status(OWNER)["handoffs"] == int(expected == "human")
        connections.save("social_meta", dict(CONN, page_id="111"), "boss")
        assert dm_setter.status(OWNER)["threads"] == []


def test_version_rollback_requires_review_of_actual_live_policy(monkeypatch):
    with tenancy.use(tenant()):
        now = time.time()
        settings.put(
            setter_policy.KEY,
            {"approved": "old", "pending": "replaced", "checked": "invalid"},
        )
        assert not setter_policy.current(now)
        monkeypatch.setattr(setter_policy, "latest", lambda _: "old")
        assert not setter_policy.check(now)
        assert setter_policy.status()["pending"] == "old"
        assert not setter_policy.accept("replaced", "boss", now)
        assert setter_policy.accept("old", "boss", now)
        assert setter_policy.current(now)
