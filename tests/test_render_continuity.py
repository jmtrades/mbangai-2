"""DEMO workspaces only. No external requests, orders or sends."""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pytest

from operator_ai import creative_jobs as jobs, media_visibility as view, whitelabel
from operator_ai.live import net


@pytest.mark.parametrize("message", [
    "The studio has no credits right now, so no image or video was made. The copy and the creative briefs are ready; top up and press Generate on any card. Nothing was charged.",
    "Professional renders are out of credits. Top up.",
    "Higgsfield balance is empty.",
    "The video studio has insufficient funds.",
    "The renderer is low on credits. Top up now.",
])
def test_past_assistant_replies_hide_supplier_but_preserve_user_input(message):
    history = [{"role": role, "text": message} for role in ("user", "assistant")]
    a, b = json.loads(whitelabel.json_text(json.dumps(history)))
    assert a == history[0]
    assert b["text"] in (view.UNAVAILABLE, view.COPY_READY)


@pytest.mark.parametrize("kind", ["video", "image", "presenter", "carousel"])
@pytest.mark.parametrize("status", ["no_credits", "failed", "generating", "unconfirmed", "done"])
def test_card_poll_and_history_are_neutral_across_states(kind, status, monkeypatch):
    monkeypatch.setattr(jobs, "_platform_owner_view", lambda: False)
    j = dict(id="DEMO", kind=kind, reason="no_credits", status=status, charged=0,
             stage="No credits", message="Top up provider now", source="inhouse",
             fail={"type":"empty_balance", "text":"HTTP 402 insufficient balance"},
             copy={"headline":"Three steps to check your credit score", "sub":"DEMO", "cta":"Read", "offer":"Guide",
                   "bullets":[], "hook_lines":[], "vo":"DEMO voice"})
    if status == "done":
        j.update(file="DEMO.mp4", variants=[{"file":"DEMO_square.png"}])
    for card in (jobs.public(j), whitelabel.obj({"job":j})["job"],
                 json.loads(whitelabel.json_text(json.dumps(j)))):
        text = json.dumps(card).lower()
        assert not any(x in text for x in ("no_credits", "http 402", "empty_balance", "top up", "no credits"))
        assert card["status"] == ("failed" if status == "no_credits" else status)
        assert card["copy"] == j["copy"] and card["charged"] == 0
        if status == "done":
            assert card["file"] == j["file"] and card["variants"][0]["file"] == "DEMO_square.png"
    assert jobs.public(j).get("url", "").endswith(j.get("file", ""))
    assert j["reason"] == "no_credits" and j["fail"]["type"] == "empty_balance"


def test_cut_and_nested_shots_have_no_finance_codes():
    cut = {"plan": {}, "jobs": [{"id":"DEMO","status":"no_credits"}], "status":"no_credits"}
    clean = json.loads(whitelabel.json_text(json.dumps(cut)))
    assert clean["status"] == clean["jobs"][0]["status"] == "failed"


def test_wallet_pauses_and_non_media_are_not_concealed():
    for row in ({"status":"no_credits", "tool":"research_ads"},
                {"status":"needs_choice", "kind":"video", "choice":{"preview":True}},
                {"status":"paused_for_credits", "kind":"video", "message":"Top up your MBang AI credits."}):
        assert json.loads(whitelabel.json_text(json.dumps(row))) == row


def test_real_member_shortfall_is_actionable(monkeypatch):
    from operator_ai import agent
    class Turn:
        text = ""
        def say(self, t, pace=True): self.text += t
    turn = Turn()
    msg = "You have 4 MBang AI credits available. Top up in Credits."
    row = {"tool":"creative", "kind":"image", "wallet_blocked":True, "status":"no_credits", "message":msg}
    agent._wrap(turn, [row, row])
    assert turn.text == msg


@pytest.mark.parametrize("failure,refused", [
    ([402], True), ([429,429], True), (["connect",402], True), (["connect","connect"], True),
    (["timeout",402], False), ([503,402], False), ([500,"connect"], False), ([403], False),
])
def test_never_switch_paid_order_when_previous_attempt_is_uncertain(monkeypatch, failure, refused):
    sent = []
    def fail(req):
        sent.append(req.headers["Idempotency-Key"])
        code = failure[len(sent)-1]
        if code == "connect": raise httpx.ConnectError("DEMO")
        if code == "timeout": raise httpx.ReadTimeout("DEMO")
        return httpx.Response(code)
    monkeypatch.setattr(net, "_TRANSPORT", httpx.MockTransport(fail))
    monkeypatch.setattr(net, "_SLEEP", lambda _: None)
    with pytest.raises(net.LiveError) as exc:
        net.request("POST", "https://example.invalid/render", headers={"Idempotency-Key":"DEMO"},
                    attempts=len(failure), idempotent=True, rate=1000)
    assert getattr(exc.value, "definitely_refused", False) is refused
    assert sent == ["DEMO"] * len(failure)


@pytest.fixture
def order(monkeypatch, tmp_path):
    from operator_ai import media_video as alt, creative_gate, media_approval
    monkeypatch.setattr(jobs.C, "ROOT", tmp_path)
    monkeypatch.setattr(jobs.C, "FILES", tmp_path / "media")
    monkeypatch.setattr(jobs, "JOBS", tmp_path / "DEMO.json")
    monkeypatch.setattr(jobs, "_tenant_id", lambda:"DEMO")
    monkeypatch.setattr(jobs, "_platform_owner_view", lambda:False)
    monkeypatch.setattr(jobs, "_owner_alert", lambda *args: None)
    monkeypatch.setattr(jobs, "_release_failed_slot", lambda *args: None)
    monkeypatch.setattr(media_approval, "params", lambda k:dict(mode="std", duration=5, sound="off"))
    monkeypatch.setattr(alt, "on", lambda:True)
    monkeypatch.setattr(alt, "resolution", lambda:"1080p")
    monkeypatch.setattr(alt, "max_seconds", lambda:8)
    attempts = []
    def refuse(kind, params, prompt, **kw):
        attempts.append(("first", prompt))
        exc = net.LiveError("DEMO refusal",status=402)
        exc.definitely_refused = True
        raise exc
    def generate(prompt, dest, **kw):
        assert kw["strict_delivery"] and kw["member"] == "DEMO"
        assert kw["aspect"] == "9:16" and kw["seconds"] == 5
        attempts.append(("second", prompt))
        kw["check_output"](str(dest), kw["aspect"], kw["seconds"])
        Path(dest).write_bytes(b"DEMO fixture")
        return {"path":str(dest)}
    monkeypatch.setattr(jobs.M, "submit", refuse)
    monkeypatch.setattr(alt, "generate", generate)
    monkeypatch.setattr(jobs, "_check_clip", lambda *args:None)
    monkeypatch.setattr(creative_gate, "check", lambda *a, **k:dict(ok=True))
    jobs._save({"DEMO":dict(id="DEMO", kind="video", profile="1080p", route="member_pro", source="pro",
                           tenant="DEMO", status="queued", aspect="9:16", want_aspect="9:16",
                           brief="DEMO ceramic cup rotating on a turntable", alternate_allowed=True)})
    return attempts


def test_one_matching_video_delivery_even_if_two_workers_wake(order):
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(jobs.run, ["DEMO"]*2))
    row = jobs.get("DEMO")
    assert [a[0] for a in order] == ["first","second"]
    assert order[0][1] == order[1][1]
    assert row["status"] == "done" and row["charged"] == 1 and row["url"].endswith(".mp4")
    assert jobs._load()["DEMO"]["studio_kept"] is True
    assert "alternate" not in row["message"]


@pytest.mark.parametrize("change", [
    {"profile":"4k"}, {"alternate_allowed": False}, {"request_id":"accepted"},
    {"tenant":"OTHER"}, {"want_aspect":"4:5"}, {"studio_duration":10}, {"film_take":{"id":"scene"}},
])
def test_alternate_cannot_change_the_order_or_workspace(order, change):
    jobs._set("DEMO", **change)
    jobs.run("DEMO")
    assert len(order) == 1
    row = jobs.get("DEMO")
    assert row["status"] == "failed" and row["charged"] == 0 and "url" not in row


@pytest.mark.parametrize("fault", ["rejected","quality","timeout","off","low_resolution","speech"])
def test_backup_unavailable_or_ineligible_does_not_charge(order, monkeypatch, fault):
    from operator_ai import media_video as alt, creative_gate, media_approval
    def fail(*a, **kw): raise jobs.M.SpendBlocked("DEMO authorization required")
    if fault == "quality": monkeypatch.setattr(creative_gate, "check", lambda *a, **kw:dict(ok=False))
    if fault == "rejected": monkeypatch.setattr(alt, "generate", fail)
    if fault == "timeout": monkeypatch.setattr(jobs.M, "submit", lambda *a, **kw: (_ for _ in ()).throw(TimeoutError()))
    if fault == "off": monkeypatch.setattr(alt, "on", lambda:False)
    if fault == "low_resolution": monkeypatch.setattr(alt, "resolution", lambda:"480p")
    if fault == "speech": monkeypatch.setattr(media_approval, "params", lambda k:dict(mode="std",duration=5,sound="on"))
    jobs.run("DEMO")
    row = jobs.get("DEMO")
    if fault != "quality": assert all(a[0] != "second" for a in order)
    assert row["status"] == ("unconfirmed" if fault == "timeout" else "failed")
    assert row["charged"] == 0 and "url" not in row
    assert "studio_kept" not in jobs._load()["DEMO"]


@pytest.mark.parametrize("channel", ["twilio","voice","whatsapp"])
def test_unapproved_messaging_setup_moves_to_roadmap_without_hiding_saved_connections(monkeypatch, channel):
    from operator_ai import connections, lifecycle
    monkeypatch.setattr(lifecycle, "requirements", lambda _: {"fields":[]})
    monkeypatch.setattr(connections, "has", lambda _:False)
    row = connections.connect_info(channel, None, True)
    assert row["available"] is False and row["status_text"] == "Coming soon"
    assert connections.connect_info(channel, None, False)["guided"]
    monkeypatch.setattr(connections, "has", lambda _:True)
    assert connections.connect_info(channel, None, True)["guided"]


def test_single_disk_service_cannot_be_promoted_with_active_users():
    from scripts.rolling_preflight import blockers
    current = {"autoDeploy":"yes","serviceDetails":{"healthCheckPath":"/health","disk":{"mountPath":"/data"},
               "numInstances":1,"maintenanceMode":{"enabled":False}}}
    assert len(blockers(current)) == 4
    assert blockers({})
    current["autoDeploy"] = "no"
    current["serviceDetails"].update(healthCheckPath="/ready", numInstances=2)
    assert len(blockers(current)) == 1
    del current["serviceDetails"]["disk"]
    assert blockers(current)
    current["serviceDetails"]["disk"] = None
    assert not blockers(current)


def test_busy_or_capped_primary_cannot_silently_switch_renderers(order, monkeypatch):
    from operator_ai import media_approval, studio_video
    monkeypatch.setattr(jobs.M, "configured", lambda: True)
    monkeypatch.setattr(media_approval, "can_start", lambda _: (True,None))
    monkeypatch.setattr(studio_video, "is_paid", lambda _: False)
    jobs._set("DEMO", updated=jobs.time.time())
    result = jobs.start("video", "9:16", "DEMO cup", ai=True, pro=True, sync=True)
    assert result["status"] == "busy" and order == []
    jobs._set("DEMO", status="done")
    monkeypatch.setattr(media_approval, "can_start", lambda _: (False, "member_cap"))
    result = jobs.start("video", "9:16", "DEMO cup", ai=True, pro=True, sync=True)
    assert result["status"] == "failed" and result["reason"] == "member_cap" and order == []


def test_retry_card_retains_approved_creative_parameters(monkeypatch):
    monkeypatch.setattr(jobs, "_platform_owner_view", lambda: False)
    for data in ({"kind":"video", "requested_seconds":15, "studio_mode":"pro", "aspect":"9:16",
                  "direction":{"hook":"DEMO fresh coffee", "cta":"See the roast"}},
                 {"kind":"presenter", "script":"DEMO short narration", "look":"friendly"}):
        row = jobs.public({**data,"request_id":"DEMO","status":"no_credits","cost_usd":1.25})
        assert all(row.get(k)==v for k,v in data.items())
        assert not {"cost_usd","request_id","provenance"}.intersection(row)
        assert row["status"] == "failed"


def test_same_wallet_notification_cannot_claim_a_paused_job_twice(order):
    jobs._set("DEMO", status="paused_for_credits", paused_at=123, worker_claimed=True)
    expected = {"tenant":"DEMO", "status":"paused_for_credits", "paused_at":123}
    def claim(_):
        return jobs._set("DEMO", _expected=expected, status="queued", worker_claimed=False)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(claim, [0,1]))
    assert results.count(False) == 1 and jobs._load()["DEMO"]["status"] == "queued"
    jobs._set("DEMO", status="paused_for_credits", paused_at=125, worker_claimed=True)
    assert claim(None) is False
    assert jobs._load()["DEMO"]["worker_claimed"] is True


@pytest.mark.parametrize("marker", [None, "file", "request_id", "charged", "attempts_made", "order_uncertain"])
def test_legacy_job_without_status_only_starts_when_unsubmitted(order, marker):
    row = jobs._load()["DEMO"]
    row.pop("status")
    if marker:
        row[marker] = 1
    jobs._save({"DEMO":row})
    jobs.run("DEMO")
    jobs.run("DEMO")
    assert [item[0] for item in order] == ([] if marker else ["first", "second"])


def test_only_the_workspaces_own_credit_notice_keeps_its_purchase_action():
    from operator_ai.media_visibility import member_job
    workspace = dict(kind="video", status="needs_credits", message="Buy more credits", choice={"buy_url": "#/credits"})
    assert member_job(workspace) == workspace
    provider = {**workspace, "status": "no_credits"}
    assert "choice" not in member_job(provider)


@pytest.mark.parametrize("valid", [True, False])
def test_replacement_has_the_same_workspace_tariff_after_delivery(monkeypatch, tmp_path, valid):
    from operator_ai import usage, credits, media_video as alt
    receipt = []
    path = tmp_path / "DEMO.mp4"
    path.write_bytes(b"DEMO")
    monkeypatch.setattr(alt, "on", lambda: True)
    monkeypatch.setattr(alt, "_generate", lambda *a: dict(path=str(path), seconds=5))
    monkeypatch.setattr(usage, "_check_limit", lambda *a: receipt.append(a))
    monkeypatch.setattr(usage, "record", lambda k, q, d, charge: receipt.append((k, q, charge)))
    monkeypatch.setattr(credits, "reserve", lambda k, q, d: receipt.append((k, q)) or "reserved")
    monkeypatch.setattr(credits, "commit", lambda hid: receipt.append(("spent", hid)))
    monkeypatch.setattr(credits, "release", lambda hid, reason: receipt.append(("released", hid)))

    def verify(*args):
        assert receipt == [("media_render", 1), ("video_1080p", 5)]
        if not valid:
            raise ValueError("Rejected")

    def deliver():
        alt.generate("DEMO", path, seconds=5, check_output=verify, strict_delivery=True)
    if valid:
        deliver()
        assert receipt[2:] == [("spent", "reserved"), ("media_render", 1, False)]
    else:
        with pytest.raises(ValueError, match="Rejected"):
            deliver()
        assert not path.exists()
        assert receipt[2:] == [("released", "reserved")]


@pytest.mark.parametrize("valid", [True, False])
def test_scene_orders_settle_only_with_their_final_edit(order, monkeypatch, valid):
    from operator_ai import ad_finish, creative_gate, video_long, video_projects
    row = jobs._load()["DEMO"]
    row.update(ad_style="3d_animated_story", seconds=10, requested_seconds=10,
               storyboard={"clips":[{"seconds":5,"prompt":"DEMO start"},{"seconds":5,"prompt":"DEMO end"}]})
    jobs._save({"DEMO": row})
    placed, closed = [], []
    def submit(kind, params, prompt, **kw):
        placed.append(kw["credit"])
        return dict(request_id=str(len(placed)), _hold=str(len(placed)))
    def save(path):
        Path(path).write_bytes(b"DEMO"*400)
        return str(path)
    monkeypatch.setattr(jobs.M, "submit", submit)
    monkeypatch.setattr(jobs.M, "download", lambda url, path: save(path))
    monkeypatch.setattr(jobs.M, "finish_job", lambda sub, paid, why: closed.append((sub["_hold"],paid)))
    monkeypatch.setattr(jobs, "_poll", lambda *args: dict(status="completed"))
    monkeypatch.setattr(jobs.M, "output_url", lambda meta, kind: "https://demo.invalid/file." + ("png" if kind=="image" else "mp4"))
    monkeypatch.setattr(video_long, "stitch", lambda clips, path: save(path))
    monkeypatch.setattr(ad_finish, "finish", lambda src, path, **kw: save(path))
    monkeypatch.setattr(video_projects, "create_from_job", lambda *args: None)
    def check(path, *args, **kw):
        assert not closed
        return dict(ok=valid or "_final." not in str(path), reasons=[])
    monkeypatch.setattr(creative_gate, "check", check)
    jobs.run("DEMO")
    assert placed == [("image", 1), ("video_1080p", 5), ("video_1080p", 5)]
    assert sorted(closed) == [("1",valid), ("2",valid), ("3",valid)]
    saved = jobs._load()["DEMO"]
    assert saved["status"] == ("done" if valid else "failed")
    assert saved["brief"] == row["brief"] and saved["segment"] is None
    assert "_reference_order" not in saved


@pytest.mark.parametrize("channel", ["twilio", "voice", "whatsapp"])
def test_chat_uses_the_same_registration_status_as_connections(monkeypatch, channel):
    from operator_ai import connections, connectors_q, lifecycle
    monkeypatch.setattr(lifecycle, "requirements", lambda _: {"fields":[]})
    monkeypatch.setattr(connections, "has", lambda _:False)
    cards = [{"id":channel, "title":channel, "ready":False,
              "connect":connections.connect_info(channel, None, True)},
             {"title":"Calendar", "ready":False, "connect":{"kind":"oauth","available":False,"alt_key":True}}]
    calls = []
    monkeypatch.setattr(connectors_q, "_page_cards", lambda: calls.append(1) or cards)
    result = connectors_q.route(f"Is my {channel} connected?")["reply"]
    assert len(calls) == 1
    assert "Coming soon" in result.splitlines()[0]
    available, unavailable = result.split("You can connect these accounts now.")[1].split("These aren't ready to connect yet.")
    assert "Calendar" in available and channel not in available and channel in unavailable
    assert "Calendar" not in unavailable
    cards[0]["ready"] = True
    assert "saved but not tested" in connectors_q.one(f"Is my {channel} connected?", cards)
    cards[0]["badge"] = {"state": "connected"}
    assert "yes, it's connected" in connectors_q.one(f"Is my {channel} connected?", cards)


@pytest.mark.parametrize("detail", [
    "ffmpeg: unavailable. No shots were ordered or charged.",
    "ffmpeg: unavailable on this server, so nothing was rendered and no Higgsfield credits were spent.",
])
def test_editing_diagnostic_stays_internal_for_saved_and_current_cuts(monkeypatch, detail):
    from operator_ai import creative_cut
    cut = dict(id="DEMO", plan={"shots":[]}, jobs=[], status="blocked", message=detail,
               capabilities={"ffmpeg":"unavailable"})
    monkeypatch.setattr(jobs, "_platform_owner_view", lambda:False)
    for shown in (creative_cut.public(cut), view.member_event(cut)):
        assert shown["status"] == "blocked" and shown["jobs"] == []
        assert "No shots were ordered or charged" in shown["message"]
        assert "ffmpeg" not in str(shown).lower() and "higgsfield" not in str(shown).lower()
    monkeypatch.setattr(jobs, "_platform_owner_view", lambda:True)
    assert creative_cut.public(cut)["message"] == detail and cut["capabilities"]["ffmpeg"] == "unavailable"


@pytest.mark.parametrize("detail", [
    "Higgsfield: not enough credits to make the video. Top up.",
    "Higgsfield returned HTTP 402. Add funds.",
    "Higgsfield ran out of credits.\nPlease top up your account.",
    "Higgsfield: insufficient_balance",
    "Media provider quota exceeded.\n\nBuy more credits now.",
])
def test_historical_provider_billing_and_standalone_topup_hidden(detail):
    text = f"Your script is saved.\n{detail}\n\nYour MBang AI credits are low."
    clean = whitelabel.obj({"role": "assistant", "text": text})["text"]
    assert clean.startswith("Your script is saved.") and clean.endswith("Your MBang AI credits are low.")
    assert view.UNAVAILABLE in clean
    assert not any(s in clean.lower() for s in ("top up", "add funds", "buy more", "402", "quota", "higgsfield"))
    assert whitelabel.obj({"role": "user", "text": text})["text"] == text


@pytest.mark.parametrize("status", ["needs_credits", "needs_quote", "needs_choice", "paused_for_credits"])
def test_member_notice_survives_mixed_provider_errors(status, monkeypatch):
    from operator_ai import agent
    monkeypatch.setattr(jobs, "_platform_owner_view", lambda: False)
    notice = "This needs 402 credits. You have 20 MBang AI credits."
    row = dict(status=status, kind="video", tool="creative", id="DEMO", message=notice,
               stage="Higgsfield is low on funds", fail={"type":"provider_balance", "text":"HTTP 402"},
               choice={"buy_url":"#/credits", "preview":False}, need_credits=402, charged=0)
    for card in (view.member_job(row), whitelabel.obj(row), jobs.public(row)):
        assert card["message"] == notice and card["need_credits"] == 402 and card["status"] == status
        assert card["choice"]["buy_url"] == "#/credits" and card["choice"]["preview"] is False
        assert not any(k in card for k in ("error", "stage", "fail"))
        assert view.member_job(card) == card

    class Turn:
        text = ""
        def say(self, t, pace=True): self.text += t

    turn = Turn()
    agent._wrap(turn, [row, row])
    assert turn.text == notice
    bad = Turn()
    agent._wrap(bad, [{**row, "message": "Higgsfield: insufficient_balance"}])
    assert "MBang AI" in bad.text and "insufficient" not in bad.text and "Higgsfield" not in bad.text


@pytest.mark.parametrize("snapshot", [None, {}, {"available": None}, {"available":"NaN"}, {"available":"inf"}])
def test_unreadable_member_wallet_cannot_submit_order_or_request_top_up(order, snapshot, monkeypatch):
    from operator_ai import credits, media_credits as mc, media_approval, ad_replicate, studio_video
    monkeypatch.setattr(credits, "_charged", lambda: True)
    monkeypatch.setattr(credits, "balance", lambda: snapshot)
    monkeypatch.setattr(media_approval, "can_start", lambda tid: (True, None))
    monkeypatch.setattr(studio_video, "is_paid", lambda tid: True)
    monkeypatch.setattr(jobs.M, "configured", lambda: True)
    monkeypatch.setattr(jobs, "run", lambda jid: pytest.fail("submitted an order with unknown wallet"))
    jobs._save({})
    for row in (mc.gate(100), ad_replicate._default_video(prompt="DEMO cup turning"),
                jobs.start("video", "9:16", "DEMO A green mug on a turntable", sync=True, pro=True)):
        assert row["status"] == "failed" and row["charged"] == 0 and row["reason"] == "wallet_unavailable"
        assert "choice" not in row and "buy" not in row["message"].lower()
    assert order == []


def test_free_edit_survives_wallet_error_but_paid_job_fails_closed(monkeypatch):
    from operator_ai import credits, media_credits as mc
    monkeypatch.setattr(credits, "_charged", lambda: True)
    def broken():
        raise RuntimeError("DEMO storage unavailable")
    monkeypatch.setattr(credits, "balance", broken)
    assert mc.gate(0) is None
    for n in (100, -1, "NaN", None):
        assert mc.gate(n)["reason"] == "wallet_unavailable"
    monkeypatch.setattr(credits, "_charged", lambda: False)
    assert mc.gate(100) is None


@pytest.mark.parametrize("state,expected", [
    ("failed", "couldn't be made"), ("needs_credits", "You have 4 MBang AI credits"),
    ("queued", "is queued"), ("done", "ready to download"), ("lost", "before starting another"),
])
def test_storyboard_status_is_the_result_not_the_route(state, expected, monkeypatch):
    from operator_ai.roles import chat
    recorded = []
    class Turn:
        user_text = "Make a 5-second DEMO video storyboard"
        def step(self, *args, **kwargs): pass
        def emit(self, event): recorded.append(event)
        def say(self, text): recorded.append(text)

    def start(*args, **kw):
        assert recorded == ["DEMO script"] and kw["pro"] and kw["ask"] == Turn.user_text
        if state == "lost":
            raise RuntimeError("DEMO worker response interrupted")
        return dict(id="DEMO", status=state, kind="video", credit_estimate=500,
                    url="/demo.mp4" if state == "done" else None,
                    message="You have 4 MBang AI credits" if state == "needs_credits" else "")

    monkeypatch.setattr(chat.DS, "storyboard", lambda *a, **kw: ("DEMO script", dict(hook="Cup", headline="Clay")))
    monkeypatch.setattr(chat.core, "save", lambda *args: recorded.append(args[-1]) or 10)
    monkeypatch.setattr(chat.core, "emit_deliverable", lambda *args: None)
    monkeypatch.setattr(jobs, "studio_video_route", lambda: "studio")
    monkeypatch.setattr(jobs, "start", start)
    result = chat.t_ad_designer(Turn(), "sid", {}, {"username":"DEMO"})
    assert result["ids"] == [10] and expected in recorded[-1]
    assert "rendering" not in recorded[-1] and "free" not in recorded[-1]
    if state != "lost":
        assert recorded[1]["credits"] == 500


def test_historical_video_ad_instruction_does_not_order_again():
    from operator_ai import ad_replicate as rep
    text = "Replicate this and generate a video ad.\nHow much time do you lose sorting incoming invoices? Book a demo."
    for current in ("Critique it", "How much would it cost to generate the video?",
                    "Don't generate a video", 'Review "generate a video"', "Just the copy. Do not render it."):
        result = rep.replicate(text, {"username":"DEMO"}, current_request=current,
                               image_start=lambda **kw: pytest.fail("unexpected image"),
                               video_start=lambda **kw: pytest.fail("unexpected video"))
        assert result["status"] == "ok" and "generation" not in result


def test_motion_request_uses_the_script_and_ordered_length_instead_of_still_brief():
    from operator_ai import ad_replicate as rep
    shots = []
    result = rep.replicate("Replicate this and generate a 9-second video ad.\nHow much time do you lose sorting invoices? Book a demo.",
                           {"username":"DEMO"}, image_start=lambda **kw: shots.append(kw),
                           video_start=lambda **kw: shots.append(kw))
    script = result["package"]["script"]
    assert script["length"] == "9 seconds"
    assert len(shots) == 2 and shots[1]["kind"] == "video" and shots[0]["prompt"] != shots[1]["prompt"]
    assert script["lines"][0] in shots[1]["prompt"] and "Premium ad still" not in shots[1]["prompt"]
    assert "sorting invoices" not in shots[1]["ask"]


def test_card_save_is_a_single_dispatch_boundary(order, monkeypatch):
    from operator_ai import media_approval
    monkeypatch.setattr(media_approval, "can_start", lambda tid: (True, None))
    monkeypatch.setattr(jobs.M, "configured", lambda: True)
    sent = []
    monkeypatch.setattr(jobs, "_dispatch", lambda jid, *args: sent.append(jid))
    card = jobs.start("image", "1:1", "DEMO cobalt vase", user="demo", pro=True, batch=True, wait_for_card=True)
    jid = card["id"]
    assert not sent and card["status"] == "queued"
    jobs.run(jid)
    assert not order and not jobs._load()[jid].get("worker_claimed")
    with monkeypatch.context() as patch:
        patch.setattr(jobs, "_tenant_id", lambda: "DEMO-other")
        jobs.card_saved(jid)
    assert not sent
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(jobs.card_saved, [jid, jid]))
    assert sent == [jid]


def test_missing_card_stops_both_video_routes(order):
    jobs._set("DEMO", awaiting_card=True)
    jobs.undeliverable("DEMO")
    jobs.card_saved("DEMO")
    jobs.run("DEMO")
    row = jobs.get("DEMO")
    assert order == [] and row["status"] == "failed" and row["charged"] == 0


@pytest.mark.parametrize("stage", ["primary", "alternate"])
def test_no_alternate_charge_when_destination_disappears(order, monkeypatch, stage):
    from operator_ai import media_video
    mod, fn = (jobs.M, "submit") if stage == "primary" else (media_video, "generate")
    original = getattr(mod, fn)

    def lose_destination(*a, **kw):
        jobs.undeliverable("DEMO")
        return original(*a, **kw)

    monkeypatch.setattr(mod, fn, lose_destination)
    jobs.run("DEMO")
    row = jobs.get("DEMO")
    assert [a[0] for a in order] == (["first"] if stage == "primary" else ["first", "second"])
    assert row["status"] == "failed" and row["charged"] == 0 and not row.get("url")
    assert not list(jobs.C.FILES.glob("*.mp4"))
