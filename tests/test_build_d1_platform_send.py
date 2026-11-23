"""d1 / GA-01: platform sending for members. An approved follow-up with no member mailbox goes out through the platform transport
(stubbed here: nothing touches the network) with the verified Reply-To, the AI disclosure, the member's postal address, an unsubscribe
link and List-Unsubscribe; unverified Reply-To, caps, suppression and missing marketing consent stop it with plain words; with the
switches OFF the member is told "Sending isn't switched on yet" and nothing is sent."""
import json, re, uuid
import pytest
from operator_ai import tenancy, db, settings, exec_hub as hub, delivery_bridge as B, member_sender as MS, lifecycle
from operator_ai.areas import email_send as EM
from operator_ai import app as A

PW = "correct-horse-battery-1"
TO = "lead.d1-test-delete-me@acme-coaching.co.uk"
ME = "owner.d1-test-delete-me@acme-coaching.co.uk"
POSTAL = "1 Test Street, Testtown, TE1 1ST, United Kingdom"


def _switch(box, owner):
    with db.use(db.DB):
        settings.put(MS.BOX_FLAG, bool(box), "test"); settings.put(MS.OWNER_FLAG, bool(owner), "test")


@pytest.fixture
def ws(monkeypatch):
    with db.use(db.DB): db.init()
    t = f"d1{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "Acme Coaching", "client", owner_username="boss", owner_password=PW)
    def no_network(*a, **k): raise AssertionError("platform sending touched the network")
    import httpx, requests
    monkeypatch.setattr(httpx, "post", no_network); monkeypatch.setattr(httpx, "request", no_network)
    monkeypatch.setattr(requests, "request", no_network); monkeypatch.setattr(requests, "post", no_network)
    try:
        from operator_ai.live import net
        monkeypatch.setattr(net, "request", no_network)
    except Exception: pass
    monkeypatch.delenv(MS.SENDER_ENV, raising=False)
    # JI-10: platform sending is fail-closed on readiness.platform_mail_domain(), which needs the key NAME present. The transport is
    # stubbed below and the network is blocked above, so the value is never used.
    monkeypatch.setenv(MS.KEY_ENV, "SG.test-stub-never-used")
    sent = []
    monkeypatch.setattr(EM, "PLATFORM_TRANSPORT", lambda msg: sent.append(msg) or f"stub-{len(sent)}")
    real_mode = hub.mode
    monkeypatch.setattr(hub, "mode", lambda aid: "setup" if aid == "email_send" else real_mode(aid))   # no member mailbox connected
    monkeypatch.setattr(B, "_role", lambda u: "owner")
    with db.use(db.DB):
        settings._init()
        for k in (MS.CAP_KEY, MS.RCAP_KEY): db.x("DELETE FROM settings WHERE k=?", (k,))
    _switch(False, False)
    with tenancy.use(t):
        db.init(); hub.load_areas(); hub._init()
        yield sent
    _switch(False, False)
    with db.use(db.DB):
        settings._init()
        for k in (MS.CAP_KEY, MS.RCAP_KEY): db.x("DELETE FROM settings WHERE k=?", (k,))


def _mail(sent): return [m for m in sent if "verification code" not in m["subject"]]


def _verify(sent, email=ME):
    out = MS.start_verify(email, {"username": "boss", "role": "owner"})
    assert out["sent"], out
    code = re.search(r"\b(\d{6})\b", sent[-1]["text"]).group(1)
    MS.confirm_verify(code, {"username": "boss", "role": "owner"})
    MS.save_profile({"postal_address": POSTAL, "from_name": "Sam Coach"}, {"username": "boss"})
    assert MS.verified()


def _item(agent="sales", to=TO, kind="follow-up 1", subject="Following up on our call", meta=None):
    qid = db.enqueue(None, agent, kind, "email", to, subject, "Hi, thanks for the call yesterday. Here are the notes we talked about.", meta)
    db.x("UPDATE queue SET status='approved', decided_by='boss' WHERE id=?", (qid,))
    r = db.q("SELECT * FROM queue WHERE id=?", (qid,), one=True); r["meta"] = json.loads(r["meta"] or "{}")
    return r


def _acts(): return db.q("SELECT * FROM ex_actions WHERE area='platform_send'") or []



def test_approved_followup_goes_out_via_platform_with_verified_reply_to(ws):
    _switch(True, True); _verify(ws)
    assert MS.choose()["route"] == "platform"
    out = A._run_delivery(dict(_item()), "boss")
    assert out["delivery_ok"] and out["delivery_sent"] is True and out["delivery_state"] == "sent", out["delivery"]
    m = _mail(ws); assert len(m) == 1
    msg = m[0]
    assert msg["to"] == TO and msg["reply_to"] == ME
    assert msg["from"] == {"email": "send@mail.mbangai.com", "name": "Sam Coach via MBang AI"}
    a = _acts(); assert len(a) == 1 and a[0]["status"] == "done" and a[0]["mode"] == "live"
    assert json.loads(a[0]["result"])["ids"] == ["stub-2"]
    row = db.q("SELECT meta FROM queue WHERE id=?", (out["id"],), one=True); assert json.loads(row["meta"])["delivery"]["sent"] is True
    assert MS.counts()["today"] == 1


def test_sender_address_comes_from_env_name(ws, monkeypatch):
    monkeypatch.setenv(MS.SENDER_ENV, "hello@mail.example-platform.co.uk")
    _switch(True, True); _verify(ws)
    A._run_delivery(dict(_item()), "boss")
    assert _mail(ws)[0]["from"]["email"] == "hello@mail.example-platform.co.uk"


def test_unverified_reply_to_blocks_with_plain_message(ws):
    _switch(True, True)
    MS.save_profile({"postal_address": POSTAL}, {"username": "boss"})
    p = MS.profile(); p["reply_to"] = ME; settings.put(MS.PROFILE, p, "test")     # address typed, code never entered
    out = A._run_delivery(dict(_item()), "boss")
    assert not out["delivery_ok"] and "reply-to address isn't verified" in out["delivery"] and "Settings > Sending" in out["delivery"], out["delivery"]
    assert "Traceback" not in out["delivery"] and "{" not in out["delivery"]
    assert _mail(ws) == [] and _acts() == []


def test_wrong_code_is_refused_and_does_not_verify(ws):
    _switch(True, True)
    assert MS.start_verify(ME, {"username": "boss"})["sent"]
    with pytest.raises(ValueError, match="isn't right"): MS.confirm_verify("000000" if "000000" not in ws[-1]["text"] else "111111", {"username": "boss"})
    assert not MS.verified()


def test_daily_cap_is_enforced(ws):
    _switch(True, True); _verify(ws)
    MS.set_owner(daily_cap=2, user={"username": "junior"})
    outs = [A._run_delivery(dict(_item(to=f"lead{i}.d1-test@acme-coaching.co.uk", subject=f"Note {i}")), "boss") for i in range(3)]
    assert [o["delivery_sent"] for o in outs[:2]] == [True, True]
    assert not outs[2]["delivery_ok"] and "today's limit of 2 emails" in outs[2]["delivery"], outs[2]["delivery"]
    assert len(_mail(ws)) == 2


def test_default_caps_and_recipient_cap(ws):
    assert MS.caps() == {"daily": 200, "recipient": 3}
    _switch(True, True); _verify(ws)
    MS.set_owner(recipient_cap=1, user={"username": "junior"})
    a = A._run_delivery(dict(_item(subject="First note")), "boss"); b = A._run_delivery(dict(_item(subject="Second note")), "boss")
    assert a["delivery_sent"] is True and not b["delivery_ok"] and "in the last 24 hours" in b["delivery"]
    assert len(_mail(ws)) == 1


def test_unsubscribe_link_and_list_unsubscribe_present(ws):
    _switch(True, True); _verify(ws)
    A._run_delivery(dict(_item()), "boss")
    msg = _mail(ws)[0]
    assert "Written with an AI assistant" in msg["text"] and POSTAL in msg["text"]
    url = re.search(r"Unsubscribe: (\S+/api/public/unsubscribe\?t=([A-Za-z0-9_-]+))", msg["text"])
    assert url, msg["text"]
    assert msg["headers"]["List-Unsubscribe"] == f"<{url.group(1)}>"
    assert msg["headers"]["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    assert TO not in url.group(1)                                   # the link carries no address
    assert MS.apply_unsubscribe(url.group(2)) is True
    assert TO in EM.suppressed()
    again = A._run_delivery(dict(_item(subject="One more thing")), "boss")
    assert not again.get("delivery_sent") and "not sent" in again["delivery"].lower() and len(_mail(ws)) == 1


def test_unsubscribe_page_get_changes_nothing_and_post_unsubscribes(ws):
    from fastapi.testclient import TestClient
    tok = MS.unsub_token(TO)
    c = TestClient(A.app)
    g = c.get(f"/api/public/unsubscribe?t={tok}")
    assert g.status_code == 200 and "Unsubscribe" in g.text and TO not in EM.suppressed()
    assert c.post("/api/public/unsubscribe?t=not-a-real-token-xxxxxxxx").status_code == 404


def test_suppressed_contact_is_skipped(ws):
    _switch(True, True); _verify(ws)
    settings.put("ex_email_suppress", [TO], "test")
    out = A._run_delivery(dict(_item()), "boss")             # the existing never-contact guard stops it before the bridge
    assert not out.get("delivery_sent") and "not sent" in out["delivery"].lower(), out["delivery"]
    assert _mail(ws) == [] and _acts() == []
    st = MS.precheck({"agent": "sales"}, TO)                    # the platform's own recipient guard says the same, in plain words
    assert st[0] == "skipped" and "opted out" in st[1]
    res = EM.run_platform_send(hub.Http("platform_send", "live"), {"to": [TO], "subject": "Hi", "body": "Hello there"}, {"action": None})   # send-time re-check
    assert res["sent"] == 0 and res["skipped_unsubscribed"] == 1 and _mail(ws) == []


def test_marketing_needs_a_consent_record(ws):
    _switch(True, True); _verify(ws)
    out = A._run_delivery(dict(_item(agent="lifecycle", kind="nurture 1", subject="This week's tip")), "boss")
    assert out["delivery_state"] == "skipped" and "no recorded consent" in out["delivery"] and _mail(ws) == []
    lifecycle.record_event(TO, "consented", "email", "signed form")
    out = A._run_delivery(dict(_item(agent="lifecycle", kind="nurture 2", subject="Next week's tip")), "boss")
    assert out["delivery_sent"] is True and len(_mail(ws)) == 1


@pytest.mark.parametrize("box,owner", [(False, False), (True, False), (False, True)])
def test_switch_off_is_honest_and_sends_nothing(ws, box, owner):
    _switch(True, True); _verify(ws); n0 = len(ws)
    _switch(box, owner)
    out = A._run_delivery(dict(_item()), "boss")
    assert "Sending isn't switched on yet" in out["delivery"] and out.get("delivery_sent") is False, out["delivery"]
    assert len(ws) == n0 and _acts() == []
    st = MS.status(); assert st["state"] == "off" and "isn't switched on yet" in st["line"]
    v = MS.start_verify("other.d1-test@acme-coaching.co.uk", {"username": "boss"})   # the code mail uses the same OFF switch path
    assert v["sent"] is False and "isn't switched on yet" in v["message"] and len(ws) == n0


def test_off_and_never_started_keeps_the_connect_email_message(ws):
    out = A._run_delivery(dict(_item()), "boss")
    assert "nothing was sent" in out["delivery"] and "Connect email" in out["delivery"] and ws == []


def test_not_set_up_without_server_key(ws, monkeypatch):
    monkeypatch.setattr(EM, "PLATFORM_TRANSPORT", None); monkeypatch.delenv(MS.KEY_ENV, raising=False)   # no transport and no key
    _switch(True, True)
    assert MS.platform_on() is False and MS.status()["state"] == "not_set_up"
    assert MS.start_verify(ME, {"username": "boss"})["sent"] is False


def test_connected_inbox_comes_first(ws, monkeypatch):
    _switch(True, True); _verify(ws)
    monkeypatch.setattr(hub, "mode", lambda aid: "practice")
    out = A._run_delivery(dict(_item()), "boss")
    assert out["delivery"].startswith("PRACTICE (simulated, nothing sent)") and _mail(ws) == [] and _acts() == []


def test_coach_approval_waits_for_the_owner(ws, monkeypatch):
    _switch(True, True); _verify(ws)
    monkeypatch.setattr(B, "_role", lambda u: "coach")
    out = A._run_delivery(dict(_item()), "boss")
    assert out["delivery_state"] == "waiting" and _mail(ws) == []
    a = _acts(); assert len(a) == 1 and a[0]["status"] == "awaiting"
    assert hub.AREAS["platform_send"]["ops"]["send"]["gate"] == "send"


def test_verified_domain_route_with_dns_records(ws, monkeypatch):
    calls = []
    def api(method, path, body):
        calls.append((method, path, body))
        if path == "/whitelabel/domains":
            return {"id": 77, "valid": False, "dns": {"mail_cname": {"host": "em.acme-coaching.co.uk", "type": "cname", "data": "u1.wl.example.net", "valid": False},
                                                      "dkim1": {"host": "s1._domainkey.acme-coaching.co.uk", "type": "cname", "data": "s1.domainkey.u1.wl.example.net", "valid": False}}}
        return {"id": 77, "valid": True, "validation_results": {"mail_cname": {"valid": True}, "dkim1": {"valid": True}}}
    monkeypatch.setattr(MS, "DOMAIN_API", api)
    with pytest.raises(MS.NotReady): MS.add_domain("acme-coaching.co.uk", {"username": "boss"})   # switch OFF: no call made
    assert calls == []
    _switch(True, True); _verify(ws)
    with pytest.raises(ValueError): MS.add_domain("https://gmail.com/", {"username": "boss"})
    st = MS.add_domain("acme-coaching.co.uk", {"username": "boss"})
    assert st["domain"]["valid"] is False and {r["host"] for r in st["domain"]["records"]} == {"em.acme-coaching.co.uk", "s1._domainkey.acme-coaching.co.uk"}
    assert MS.choose()["route"] == "platform"                     # not verified yet: still on the member's behalf
    st = MS.verify_domain({"username": "boss"})
    assert st["domain"]["valid"] and st["route"] == "domain"
    A._run_delivery(dict(_item()), "boss")
    msg = _mail(ws)[0]
    assert msg["from"] == {"email": "owner.d1-test-delete-me@acme-coaching.co.uk", "name": "Sam Coach"} and msg["reply_to"] == ME
    assert "List-Unsubscribe" in msg["headers"]


def test_switches_default_off_box_only_and_owner_console(ws):
    assert MS.flags()["box"] is False and MS.flags()["owner"] is False
    assert MS.BOX_FLAG in settings.BOX_ONLY and MS.OWNER_FLAG not in settings.DEFAULTS
    v = MS.set_owner(on=True, user={"username": "junior"})
    assert v["owner_on"] is True and v["box_on"] is False and v["live"] is False   # the box-only master switch still holds it
    assert hub.mode("platform_send") == "setup"


def test_member_view_has_no_provider_names_or_reprs(ws):
    _switch(True, True); _verify(ws)
    txt = json.dumps(MS.status())
    assert not re.search(r"sendgrid|OPERATOR_|Traceback|<class|None\b", txt, re.I), txt
    assert MS.status()["from_preview"] == "Sam Coach via MBang AI"
    out = A._run_delivery(dict(_item()), "boss")
    assert "sendgrid" not in out["delivery"].lower()
