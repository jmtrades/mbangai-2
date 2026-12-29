"""CLAUDE_MASTER_FINAL batch 3, owner screens: D3 (+J4), D5, D6, D7, D11 and J7 (D12).

- D3/J4: test and QA workspaces ("TEST ... DELETE ME", "QA LIVETEST", "(test 2)") are one rule (tenancy.is_test), hidden from the
  owner's lists by default and never counted in metrics, the support queue or SLA counts. scripts/tenant_remove.py is a dry run by
  default; a real run needs --tests --apply and the exact confirmation sentence.
- D5: #/live says "Not connected" in plain words when the owner's files aren't on the server; members get 403 on every /api/live route.
- D6: the inbox filter returns only the chosen channel's rows, and the tab counts stay across every channel.
- D7: the channel simulator's example numbers are labelled as made up, and a practice check-in is saved as DEMO (never real data).
- D11: "client credits" (chat or a hash) opens Client credits, never Students; the revenue-share box no longer fires a request per keystroke.
- J7/D12: show_source_names (default true) switches the owner-only source pages to neutral "Library source A/B"; member routes never
  show Kajabi, Haynes or Jeremy whatever the setting.
All fixtures are local; nothing is sent anywhere and no real workspace is touched."""
import io, re, sys, time
from contextlib import redirect_stdout
from pathlib import Path
from fastapi.routing import APIRoute
from operator_ai import tenancy, db, owner_command as oc
from tests.exec_fakes import net, OWNER  # noqa: F401
from tests.test_api_exec import app, P, PW  # noqa: F401
from tests.test_owner_command import owner, boss  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
NAMES = re.compile(r"kajabi|haynes|jeremy", re.I)
web = lambda p: (ROOT / "web/src" / p).read_text(encoding="utf-8")


def named(tid, name):
    tenancy.reg_exec("UPDATE tenants SET name=? WHERE id=?", (name, tid), write=True)
    return tenancy.get(tid)


# ------------------------------------------------------------------ D3 / J4
def test_is_test_catches_the_live_test_rows_and_not_real_names():
    t = lambda name, i="ws-1": tenancy.is_test({"id": i, "name": name, "kind": "client"})
    for n in ("TEST Fit Dads - DELETE ME", "TEST 3 DELETE ME", "QA LIVETEST", "qa livetest 2", "Fit Dads Coaching (test 2)",
              "Gym Co (TEST DELETE ME)", "Acme [test]", "Studio delete-me", "smoke run 4"):
        assert t(n), n
    for n in ("Fit Dads Coaching", "Testimonial Studio", "Contest Coaching", "Quality Coaching", "Attestation Ltd"):
        assert not t(n), n
    assert t("Anything", "qa-123") and t("Anything", "livetest-9")
    assert not tenancy.is_test({"id": "owner", "name": "TEST owner", "kind": "owner"})


def test_test_workspaces_hidden_and_excluded_from_metrics_support_and_sla(app, boss):
    from operator_ai import support, billing_metrics
    _, real = owner(app); _, tst = owner(app)
    named(tst, "Fit Dads Coaching (test 2)")
    assert tenancy.is_test(tenancy.get(tst)) and not tenancy.is_test(tenancy.get(real))
    # command centre: listed with test=True, never in the totals
    oc.refresh(budget=None, force=True); oc._MEMO["ver"] = -1; oc._BG["last"] = 0
    d = boss.get("/api/owner/command").json()
    m = {x["id"]: x for x in d["members"]}
    assert m[tst]["test"] is True and m[real]["test"] is False
    assert d["totals"]["test_members"] >= 1
    # members admin list: flagged, and a real-only total next to the full one
    ov = boss.get("/api/buyers/overview?include_test=1").json()
    row = {r["id"]: r for r in ov["members"]}
    assert row[tst]["test"] is True and row[real]["test"] is False
    assert ov["real_total"] == ov["total"] - ov["test_total"] and ov["test_total"] >= 1
    # owner workspaces list (Client credits reads the flags from here)
    ws = {w["id"]: w for w in boss.get("/api/owner/workspaces").json()["workspaces"]}
    assert ws[tst]["test"] is True
    # support queue and SLA counts: the test workspace never fills them
    with db.use(db.DB): s = support.build(use_memo=False)
    assert s["test_workspaces_excluded"] >= 1 and not any(x.get("tid") == tst for x in s["items"])
    # billing metrics and alerts walk real member workspaces only
    assert tst not in billing_metrics._clients() and real in billing_metrics._clients()


def test_owner_lists_hide_test_workspaces_by_default():
    f = web("components/TestFilter.tsx")
    assert 'localStorage.getItem(KEY) === "1"' in f and "return false" in f          # hidden unless the owner chose to show them
    for v in ("views/Members.tsx", "views/OwnerCredits.tsx", "views/OwnerCommand.tsx"):
        s = web(v)
        assert "useShowTest()" in s and "<TestToggle" in s, v
    assert "withoutTests(d.members" in web("views/Members.tsx")
    assert "withoutTests(data.workspaces" in web("views/OwnerCredits.tsx")
    assert "raw.members.filter((m) => !m.test)" in web("views/OwnerCommand.tsx")


def test_tenant_remove_dry_run_deletes_nothing_and_real_run_needs_the_exact_sentence(app):
    sys.path.insert(0, str(ROOT / "scripts"))
    import tenant_remove as TR
    _, tst = owner(app); named(tst, "TEST Remove Me - DELETE ME")
    _, real = owner(app)
    before = {t["id"] for t in tenancy.all_tenants()}
    folder = tenancy.tenant_dir(tst)
    out = io.StringIO()
    with redirect_stdout(out): assert TR.main([]) == 0                                    # no arguments = dry run
    text = out.getvalue()
    assert "DRY RUN" in text and tst in text and real not in text and "--tests --apply --confirm" in text
    with redirect_stdout(io.StringIO()): assert TR.main(["--dry-run"]) == 0 and TR.main(["--tests"]) == 0
    assert {t["id"] for t in tenancy.all_tenants()} == before and folder.exists()            # nothing changed
    assert tenancy.get(tst)["status"] == "active"
    # a real run without the exact sentence is refused and changes nothing
    r = TR.remove_tests("yes", "test")
    assert r["removed"] == [] and "confirmation must be exactly" in r["refused"]
    r = TR.remove_tests(None, "test", ask=lambda _: "remove 999 test workspaces")
    assert r["removed"] == [] and tenancy.get(tst)["status"] == "active" and folder.exists()
    with redirect_stdout(io.StringIO()): assert TR.main(["--tests", "--apply", "--confirm", "nope"]) == 2
    assert tenancy.get(tst) and tenancy.get(real)


# ------------------------------------------------------------------ D5
def test_live_page_says_not_connected_and_members_get_403(app, boss, monkeypatch, tmp_path):
    for env in ("OPERATOR_LIVE_TRACKER", "OPERATOR_LIVE_SEND_LOG", "OPERATOR_LIVE_DOSSIERS", "OPERATOR_LIVE_SKOOL"):
        monkeypatch.setenv(env, str(tmp_path / f"absent-{env}"))
    from operator_ai import live_data as L
    s = L.summary()
    assert s["connected"] is False and s["status"] == "not connected" and s["status_note"].startswith("Not connected:")
    assert s["prospects"] == 0 and all(not x["exists"] for x in s["sources"])
    member, _ = owner(app)
    for ep in ("summary", "prospects", "diagnostic", "lead-rescue", "setter-audit", "skool", "logins", "onboarding"):
        assert member.get(f"/api/live/{ep}").status_code in (401, 403, 404), ep
    assert member.post("/api/live/lead-rescue", json={"queue_dms": True}).status_code in (401, 403, 404)
    assert "live" not in member.get("/api/me").json()["features"]
    v = web("views/Live.tsx")
    assert "Not connected" in v and '"missing"' not in v and "live-not-connected" in v and "<LiveBadge" in v


# ------------------------------------------------------------------ D6
def test_inbox_channel_filter_returns_that_channel_only(boss):
    from operator_ai import channels_ext as CX
    with db.use(db.DB):
        CX.init()
        for ch, n in (("telegram", 2), ("whatsapp", 1), ("webchat", 3)):
            for i in range(n):
                db.x("INSERT INTO channel_messages(channel,direction,chat_id,text,status,created) VALUES(?,?,?,?,?,?)",
                     (ch, "in", f"b3-{ch}-{i}", f"hello from {ch} {i}", "received", time.time()))
    seen = {}
    for ch in ("telegram", "whatsapp", "webchat", "sms"):
        j = boss.get("/api/inbox", params={"channel": ch}).json()
        assert j["channel"] == ch and {c["channel"] for c in j["conversations"]} <= {ch}
        seen[ch] = {c["chat_id"] for c in j["conversations"]}
        assert j["counts"].get("telegram", 0) >= 2 and j["counts"].get("webchat", 0) >= 3       # counts stay across every channel
    assert seen["telegram"] != seen["whatsapp"] != seen["webchat"] and seen["sms"] == set()
    allc = boss.get("/api/inbox").json()
    assert allc["channel"] == "" and {"telegram", "whatsapp", "webchat"} <= {c["channel"] for c in allc["conversations"]}
    v = web("views/Inbox.tsx")
    assert "filter((c) => !ch || c.channel === ch)" in v and "No ${chLabel} conversations yet" in v


# ------------------------------------------------------------------ D7
def test_simulator_numbers_are_never_saved_as_real_data(monkeypatch):
    from operator_ai import channels
    with db.use(db.DB):
        db.init()
        sid = db.x("INSERT INTO students(name,email,demo,last_checkin) VALUES('B3 Sim Student','b3sim@example.invalid',0,'2026-01-01')")
        monkeypatch.setattr(channels, "linked_user", lambda _id: {"username": "b3sim", "role": "student", "display": "Sim", "student_id": sid})
        upd = lambda: {"update_id": 1, "message": {"message_id": 1, "date": int(time.time()), "text": "/checkin outreach=60 booked=5 shown=3 clients=1 revenue=3000",
                                                    "chat": {"id": 7001, "type": "private"}, "from": {"id": 7001, "is_bot": False, "first_name": "Sim"}}}
        r = channels.simulate(channels.handle_update, upd())
        assert r["action"] == "checkin" and r.get("demo") is True
        row = db.q("SELECT * FROM checkins WHERE student_id=? ORDER BY id DESC LIMIT 1", (sid,), one=True)
        assert row["demo"] == 1 and "simulator" in row["blockers"]
        assert db.q("SELECT last_checkin FROM students WHERE id=?", (sid,), one=True)["last_checkin"] == "2026-01-01"
        assert channels.SIMULATED.get() is False                                    # the flag never leaks past the simulator call
    src = (ROOT / "operator_ai/api_v3.py").read_text(encoding="utf-8")
    for fn in ("channels.simulate(channels.handle_update", "channels.simulate(channels.slack_event", "channels.simulate(channels.email_inbound", "channels.simulate(_e, channels.sms_inbound"):
        assert fn in src, fn
    v = web("views/Channels.tsx")
    assert "made up for practice, not your data" in v and "Example check-in (made-up numbers)" in v and "<Demo" in v


# ------------------------------------------------------------------ D11
def test_client_credits_never_lands_on_students():
    from operator_ai import nav_intent as N
    for t in ("client credits", "open client credits", "take me to client credits", "show me my clients credits", "where are my client credits?"):
        assert N.match(t)["href"] == "#/client-credits", t
    assert N.match("take me to my clients")["href"] == "#/students"                    # unchanged
    app_tsx = web("App.tsx")
    assert '"client-credits": ["client-credits", "credits", "billing"]' in app_tsx
    assert 'owner: ["insights", "console", "start"]' in app_tsx
    assert '"owner-console": ["insights", "console", "start"]' in app_tsx
    assert '{ key: "client-credits", label: "Client credits", feature: "usage_admin"' in app_tsx
    assert re.search(r"\n\s*fulfillment: \[\"fulfilment\", \"client-ops\"\]", app_tsx)      # was swallowed by a comment
    oc_tsx = web("views/OwnerCredits.tsx")
    assert "revshare?period=${asked}" in oc_tsx and "revshare?period=${period}" not in oc_tsx


def test_member_client_credits_chat_goes_to_their_own_credits(app):
    from operator_ai import nav_intent as N
    _, tid = owner(app)

    class T:
        def __init__(self): self.cards = []; self.said = []
        def emit(self, e): self.cards.append(e)
        def say(self, s): self.said.append(s)
    with tenancy.use(tid):
        u = db.q("SELECT * FROM users WHERE role='owner' LIMIT 1", one=True)
        t = T(); assert N.turn(t, "open client credits", dict(u)) is True
    assert [c for c in t.cards if c.get("kind") == "nav"][0]["href"] == "#/credits"


# ------------------------------------------------------------------ J7 / D12
def test_show_source_names_default_true_and_false_is_neutral(boss):
    from operator_ai import source_names as S, settings
    with db.use(db.DB): assert settings.get("show_source_names") is True and S.show()
    on = boss.get("/api/owner/kb"); assert on.status_code == 200
    assert NAMES.search(on.text)                                                     # true: today's names (owner only)
    assert boss.post("/api/settings", json={"show_source_names": False}).status_code == 200
    try:
        off = boss.get("/api/owner/kb"); assert off.status_code == 200
        assert not NAMES.search(off.text) and "Library source" in off.text
        ids = [c["id"] for c in off.json()]
        nid = S.neutral_id("kajabi")
        assert nid in ids and "kajabi" not in ids
        assert boss.get(f"/api/owner/kb/{nid}").status_code == 200                    # the neutral id still opens that source
        assert boss.post("/api/owner/kb/priority", json={"corpus": nid, "priority": 1.2}).status_code == 200
        with db.use(db.DB): assert settings.get("kb_priority", {}).get("kajabi") == 1.2
        q = boss.get("/api/owner/queries"); assert q.status_code == 200 and not NAMES.search(q.text)
        assert S.text("From Jeremy Haynes' Kajabi library") == f"From {S.label('ref_ads_funnels')}' {S.label('kajabi')} library"
        assert S.text("https://jeremy-haynes.mykajabi.com/library") == "(link hidden)"
    finally:
        assert boss.post("/api/settings", json={"show_source_names": True}).status_code == 200
        with db.use(db.DB): settings.put("kb_priority", {}, "test")
    assert NAMES.search(boss.get("/api/owner/kb").text)
    s = web("views/Settings.tsx")
    assert "show_source_names" in s and "Show source names on my owner pages" in s and "!_.me.tenant" in s


def _member_get_routes(app):
    skip = ("/api/auth/", "/api/live/export", "/api/signup", "/api/join")
    for r in app.routes:
        if isinstance(r, APIRoute) and "GET" in r.methods and r.path.startswith("/api/") and "{" not in r.path and not r.path.startswith(skip) \
                and "stream" not in r.path and not r.path.endswith((".csv", ".zip", ".ics")):
            yield r.path


def test_member_routes_never_show_source_names_either_way(app, boss):
    member, _ = owner(app)
    checked = 0
    for value in (True, False):
        assert boss.post("/api/settings", json={"show_source_names": value}).status_code == 200
        for p in _member_get_routes(app):
            r = member.get(p)
            if r.status_code != 200 or not (r.headers.get("content-type") or "").startswith("application/json"): continue
            assert not NAMES.search(r.text), (value, p, NAMES.search(r.text).group(0))
            checked += 1
        for p, params in (("/api/search", {"q": "high ticket ads funnel webinar library"}), ("/api/corpus", {})):
            r = member.get(p, params=params)
            if r.status_code == 200: assert not NAMES.search(r.text), p
    assert boss.post("/api/settings", json={"show_source_names": True}).status_code == 200
    assert checked > 40
