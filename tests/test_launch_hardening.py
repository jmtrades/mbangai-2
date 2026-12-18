"""Critical launch paths exercise chat, provider preflight and browser recovery offline."""

import pytest
from tests.test_agent import turn
from tests.test_parity_v3 import client, _no_ai


def test_measured_chat(monkeypatch):
    o = client("owner")
    _no_ai(monkeypatch)
    _, answer = turn(o, "Find my bottleneck. 100 booked, 40 showed, 2 closed")
    msg = answer["text"]
    assert "2/40" in msg and "5%" in msg and "20%" in msg, msg


@pytest.mark.parametrize("kind", ["image", "video"])
def test_estimate_matches_member_job_without_submitting(monkeypatch, kind):
    from operator_ai import higgsfield as hf, media_approval
    from types import SimpleNamespace

    monkeypatch.setattr(hf, "enabled", lambda: True)
    monkeypatch.setattr(hf.MP, "_hdr", lambda: {})
    path, expected = hf.MP.body_for(
        kind, {**media_approval.params(kind), "aspect_ratio": "9:16"}, ""
    )

    def quote(method, url, endpoint=path, payload=expected, **kw):
        assert method == "POST" and url == hf.API + "/estimate" + endpoint
        assert kw["allow_redirects"] is False
        assert {**kw["json"], "prompt": ""} == payload
        return SimpleNamespace(status_code=200, json=lambda: {"usd": price})

    monkeypatch.setattr(hf, "_http", quote)
    price = "0.01"
    assert hf.quote_check(kind) == "quote_verified"
    price = "100"
    assert hf.quote_check(kind) == "over_approved_price"
    price = "NaN"
    assert hf.quote_check(kind) == "unexpected_response"


def test_higgsfield_read_recovers_only_same_job(monkeypatch):
    from operator_ai import creative_jobs as jobs
    from operator_ai.live.net import LiveError

    ids = []

    def once(job):
        ids.append(job)
        if len(ids) == 1:
            raise LiveError("busy", status=503, retryable=True)
        return {
            "request_id": job,
            "status": "completed",
            "video": {"url": "https://example.org/v.mp4"},
        }

    monkeypatch.setattr(jobs.M, "status", once)
    monkeypatch.setattr(jobs.M, "output_url", lambda s, k: s["video"]["url"])
    monkeypatch.setattr(jobs, "_set", lambda *a, **k: None)
    monkeypatch.setattr(jobs, "_SLEEP", lambda *a: None)
    assert jobs._poll("local", "video", "accepted", 1)["status"] == "completed"
    assert ids == ["accepted", "accepted"]
    monkeypatch.setattr(
        jobs.M, "status", lambda job: {"request_id": "wrong", "status": "completed"}
    )
    with pytest.raises(jobs.RenderUnconfirmed):
        jobs._poll("local", "video", "accepted", 1)


def test_direction_varies_by_job_without_changing_on_retry():
    from operator_ai import ad_direction as ads

    def prompt(i):
        return ads.direct(
            "video",
            "9:16",
            "Show a beginner dance class",
            {"cta": "Join a lesson"},
            seed=i,
            silent=True,
        )

    assert len(set(prompt(i) for i in range(40))) == 3
    assert "spoken" not in prompt(1) and "Join a lesson" in prompt(1)
    assert prompt(1) == prompt(1)
    assert ads._frame("A macro shot of a hand", 1, "pain") == ""


def test_browser_refuses_partial_identity_and_stale_confirmation():
    from tests.test_webtasks_t945u import S
    from operator_ai.agentpc import web_agent as wa

    s = S(goal="Use account 12345 for 17.20 under name Dana Shepherd.")
    assert wa.grounded("Dana Shepherd", s, "Full name")
    assert not wa.grounded("Dan", s, "Full name")
    assert not wa.grounded("1234", s, "Account number")
    assert not wa.grounded("17", s, "Amount")

    class Driver:
        def observe(self):
            return {"url": self.url(), "title": "Sandbox", "text": "Request submitted"}

        def url(self):
            return "https://example.org/submit"

        def controls(self):
            return [
                {
                    "ref": 2,
                    "kind": "button",
                    "label": "Submit",
                    "tag": "button",
                    "type": "submit",
                }
            ]

    decisions = iter([{"do": "click", "ref": 42}, {"do": "click", "ref": 2}])
    step = wa.make_planner(lambda *_: next(decisions))(s, Driver())
    assert step["confirm"] and "2" in step["selector"]
    s.effects = [{"state": "submitted"}]
    assert (
        wa.make_planner(
            lambda *_: {
                "do": "done",
                "summary": "Sent",
                "evidence": "Request submitted",
            }
        )(s, Driver())
        is None
    )
    assert "couldn't confirm" in s.summary
    assert wa.make_planner(lambda *_: {"do": "click", "ref": 2})(s, Driver()) is None
    assert "couldn't confirm" in s.summary
    s.before_action = "Ready"
    proof = wa.make_planner(
        lambda *_: {"do": "done", "summary": "Sent", "evidence": "Request submitted"}
    )(s, Driver())
    assert proof["do"] == "expect_text"


def test_chat_ads_use_actual_counts(monkeypatch):
    o = client("owner")
    _no_ai(monkeypatch)
    _, answer = turn(
        o,
        "Find my ad bottleneck. 10,000 impressions, 67 link clicks, spent $120, 3 leads",
    )
    text = answer["text"]
    assert "67/10000" in text and "120 ÷ 3 = 40" in text, text
