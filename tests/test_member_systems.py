"""Member-facing systems: links, voice, bottleneck scan, video renders, and direct actions.

No network. Existing SSRF refusals stay refusals. Member text does not name a lesson, a module, or a video vendor.
"""
import pytest

from operator_ai import agent, bottleneck_scan as bn, console, creatives as C, link_reader as LR, media_providers as M


def test_normalise_url_strips_wrappers_and_adds_https():
    assert LR.normalise_url("mysite.com.") == "https://mysite.com"
    assert LR.normalise_url("www.example.com") == "https://www.example.com"
    assert LR.normalise_url("<https://example.com/a>") == "https://example.com/a"
    assert LR.normalise_url("[page](https://example.com/b)") == "https://example.com/b"
    assert LR.normalise_url("https://example.com/c&amp;x=1") == "https://example.com/c&x=1"
    assert LR.first_url("see www.example.com, please") == "https://www.example.com"
    assert LR.first_url("paste mysite.com/offer") == "https://mysite.com/offer"


def test_private_recording_404_is_share_guidance_not_a_blame():
    assert "page wasn't found" not in LR.FATHOM_PRIVATE.lower()
    assert "Anyone with the link" in LR.FATHOM_PRIVATE
    assert "anyone with the link" in LR.LOOM_PRIVATE.lower()
    assert "Anyone with the link" in LR.GDOC_PRIVATE


def test_fathom_404_says_private_not_missing(monkeypatch):
    monkeypatch.setattr(LR, "HTTP", lambda *a, **k: LR.Resp(404, a[1], "missing"))
    monkeypatch.setattr(LR, "_net_off", lambda: False)
    monkeypatch.setattr(LR, "_guard", lambda u: None)
    with pytest.raises(LR.LinkError) as e:
        LR.read("https://fathom.video/share/abc")
    assert e.value.reason == "fathom_private"
    assert "wasn't found" not in e.value.msg.lower()
    assert "Anyone with the link" in e.value.msg


def test_plain_404_tries_the_browser_before_not_found(monkeypatch):
    monkeypatch.setattr(LR, "HTTP", lambda *a, **k: LR.Resp(404, a[1], "nope"))
    seen = []
    monkeypatch.setattr(LR, "RENDER", lambda u: seen.append(u) or {"final_url": u, "title": "Offer", "text": " ".join(["coaches book calls"] * 20), "wall": None, "status": 200})
    got = LR.read_page("https://example.com/offer")
    assert seen == ["https://example.com/offer"] and got["words"] > 8


def test_browser_404_stays_not_found(monkeypatch):
    monkeypatch.setattr(LR, "HTTP", lambda *a, **k: LR.Resp(404, a[1], "nope"))
    monkeypatch.setattr(LR, "RENDER", lambda u: {"final_url": u, "title": "404", "text": "Page not found", "wall": None, "status": 404})
    with pytest.raises(LR.LinkError) as e:
        LR.read_page("https://example.com/missing")
    assert e.value.reason == "not_found"


def test_loom_oembed_404_is_not_terminal(monkeypatch):
    calls = []

    def http(method, url, **kw):
        calls.append(url)
        if "oembed" in url:
            return LR.Resp(404, url, "{}")
        if "graphql" in url:
            return LR.Resp(403, url, "{}")
        return LR.Resp(404, url, "")

    monkeypatch.setattr(LR, "HTTP", http)
    monkeypatch.setattr(LR, "_net_off", lambda: False)
    monkeypatch.setattr(LR, "_guard", lambda u: None)
    with pytest.raises(LR.LinkError) as e:
        LR.read("https://www.loom.com/share/" + "a" * 32)
    assert any("graphql" in u for u in calls)
    assert e.value.reason == "loom_private"
    assert "Share" in e.value.msg


def test_ssrf_still_refuses_private_addresses():
    from operator_ai import workspace
    for url in ("http://127.0.0.1/", "http://169.254.169.254/latest/meta-data/", "http://10.1.1.1/", "http://localhost/admin"):
        with pytest.raises(ValueError):
            workspace.check_url(url, resolve=False)


def test_pinned_ips_are_ipv4_first(monkeypatch):
    import socket
    from operator_ai import workspace

    def fake(*a, **k):
        return [
            (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("2606:4700:4700::1111", 443, 0, 0)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("1.1.1.1", 443)),
        ]

    monkeypatch.setattr(workspace.socket, "getaddrinfo", fake)
    u, ips = workspace.pinned_ips("https://example.com/a")
    assert ips == ["8.8.8.8", "1.1.1.1", "2606:4700:4700::1111"]
    assert workspace.check_pinned("https://example.com/a")[1] == "8.8.8.8"
    assert u.hostname == "example.com"


def test_pinned_connect_tries_the_next_address(monkeypatch):
    from operator_ai import workspace
    calls = []

    class Conn:
        def __init__(self, ip):
            self.ip = ip

        def connect(self):
            calls.append(self.ip)
            if self.ip == "8.8.8.8":
                raise OSError("refused")

        def close(self):
            return None

    monkeypatch.setattr(workspace, "_PinnedHTTPConnection", lambda host, ip, **kw: Conn(ip))
    monkeypatch.setattr(workspace, "_PinnedHTTPSConnection", lambda host, ip, **kw: Conn(ip))
    conn = workspace._open_pinned(workspace._syntax_check("https://example.com/"), ["8.8.8.8", "1.1.1.1"], 2)
    assert calls == ["8.8.8.8", "1.1.1.1"]
    assert conn.ip == "1.1.1.1"


def test_private_ip_still_blocks_the_whole_name(monkeypatch):
    import socket
    from operator_ai import workspace

    def fake(*a, **k):
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443)),
        ]

    monkeypatch.setattr(workspace.socket, "getaddrinfo", fake)
    with pytest.raises(ValueError, match="non-public"):
        workspace.pinned_ips("https://example.com/")


def test_one_opener_and_one_closer_stay():
    out = agent.safe("Listen. Your show rate is the leak.\n\nLet's go.")
    assert out.startswith("Listen.") and out.rstrip().endswith("Let's go.")
    twice = agent.safe("Listen. One.\n\nLook. Two.\n\nLet's go. Let's go.")
    assert twice.count("Listen.") + twice.count("Look.") == 1
    assert twice.lower().count("let's go") == 1


def test_programme_voice_ignores_frozen_stock(monkeypatch):
    from operator_ai import voice_style as vs
    saved = {}

    class S:
        def get(self, k, d=None):
            return saved if k == "personality" else d

        def put(self, k, v, by=None):
            if k == "personality":
                saved.clear(); saved.update(v)

    monkeypatch.setattr(console, "settings", S())
    monkeypatch.setattr(console, "_programme_voice", lambda: True)
    saved.clear()
    saved["speaking_style"] = vs.NEUTRAL_SPEAKING_STYLE
    assert console.personality()["speaking_style"] == vs.SPEAKING_STYLE
    saved.clear()
    console.set_personality({"assistant_name": "Desk assistant"}, "t")
    assert "speaking_style" not in saved
    assert saved["assistant_name"] == "Desk assistant"


def test_bottleneck_gather_partial_and_empty(monkeypatch):
    monkeypatch.setattr(bn, "_profile", lambda u: bn._src("profile", "empty"))
    monkeypatch.setattr(bn, "_checkins", lambda u: bn._src("checkins", "empty"))
    monkeypatch.setattr(bn, "_crm", lambda u: bn._src("crm", "not_connected"))
    monkeypatch.setattr(bn, "_website", lambda u: bn._src("website", "empty"))
    monkeypatch.setattr(bn, "_calls", lambda u: bn._src("calls", "empty"))
    monkeypatch.setattr(bn, "_ads", lambda u: bn._src("ads", "empty"))
    monkeypatch.setattr(bn, "_leads", lambda u: bn._src("leads", "empty"))
    g = bn.gather({"username": "m"})
    assert {s["status"] for s in g["sources"]} <= {"empty", "not_connected", "error", "used"}
    assert g["diagnosis"] is None or g["diagnosis"]["bottleneck"] is None
    text = bn.blocked_voice({"username": "m"})
    assert "Listen." in text and "lesson" not in text.lower() and "higgsfield" not in text.lower()
    asks = bn.missing_asks(g)
    assert asks and len(asks) <= 3 and "analyse" not in " ".join(asks).lower()


def test_bottleneck_maps_checkin_numbers(monkeypatch):
    monkeypatch.setattr(bn, "_profile", lambda u: bn._src("profile", "used", {"offer": "Coaching"}))
    monkeypatch.setattr(bn, "_checkins", lambda u: bn._src("checkins", "used", {"latest": {"outreach": 100, "conversations": 20, "booked": 10, "shown": 4, "closed": 1}}))
    monkeypatch.setattr(bn, "_crm", lambda u: bn._src("crm", "not_connected"))
    monkeypatch.setattr(bn, "_website", lambda u: bn._src("website", "empty"))
    monkeypatch.setattr(bn, "_calls", lambda u: bn._src("calls", "empty"))
    monkeypatch.setattr(bn, "_ads", lambda u: bn._src("ads", "empty"))
    monkeypatch.setattr(bn, "_leads", lambda u: bn._src("leads", "used", {"leads": 3, "deliverables": 1}))
    g = bn.gather({"username": "m"})
    assert g["input"]["outbound"]["booked"] == 10
    assert g["input"]["outbound"]["showed"] == 4
    voice = bn.voice(g)
    assert "Listen." in voice
    assert "module" not in voice.lower() and "haynes" not in voice.lower()


def test_kling_payload_is_a_real_ad():
    locked = C.locked("video", "9:16")
    assert locked["duration"] == 10 and locked["sound"] == "on" and locked["multi_shots"] is False and locked["aspect_ratio"] == "9:16"
    _path, body = M.body_for("video", locked, "hook then offer")
    assert body["sound"] == "on" and body["duration"] == 10 and body["multi_shots"] is False
    assert "multi_prompt" not in body
    assert "No people" in C.SAFE and "AI-generated" in C.SAFE


def test_video_credit_failure_does_not_go_inhouse(monkeypatch, tmp_path):
    from operator_ai import creative_jobs as cj
    monkeypatch.setattr(cj.C, "ROOT", tmp_path)
    monkeypatch.setattr(cj.C, "FILES", tmp_path / "files")
    monkeypatch.setattr(cj, "JOBS", tmp_path / "jobs.json")
    store = {}
    monkeypatch.setattr(cj, "_load", lambda: store)
    monkeypatch.setattr(cj, "_save", lambda d: store.update(d) or None)
    monkeypatch.setattr(cj, "_view", lambda: store)
    monkeypatch.setattr(cj, "run", lambda jid: None)
    monkeypatch.setattr(cj, "run_inhouse", lambda *a, **k: (_ for _ in ()).throw(AssertionError("inhouse")))
    monkeypatch.setattr(cj.M, "configured", lambda: False)
    j = cj.start("video", "9:16", "a vertical ad", user="m", fallback=True)
    assert j["status"] == "failed"
    assert "nothing was charged" in j["message"].lower()
    assert j.get("source") != "inhouse"


def test_preview_is_the_only_inhouse_video(monkeypatch, tmp_path):
    from operator_ai import creative_jobs as cj
    monkeypatch.setattr(cj.C, "ROOT", tmp_path)
    monkeypatch.setattr(cj.C, "FILES", tmp_path / "files")
    monkeypatch.setattr(cj, "JOBS", tmp_path / "jobs.json")
    store = {}
    monkeypatch.setattr(cj, "_load", lambda: store)
    monkeypatch.setattr(cj, "_save", lambda d: None)
    monkeypatch.setattr(cj, "_view", lambda: store)
    monkeypatch.setattr(cj, "run_inhouse", lambda jid, *a, **k: None)
    monkeypatch.setattr(cj.M, "configured", lambda: True)
    j = cj.start("video", "9:16", "preview", user="m", preview=True)
    assert store[j["id"]]["source"] == "inhouse"


def test_member_job_has_no_provenance(monkeypatch):
    from operator_ai import creative_jobs as cj
    monkeypatch.setattr(cj, "_platform_owner_view", lambda: False)
    out = cj.public({"id": "ad-1", "kind": "video", "status": "done", "request_id": "req-9", "cost_usd": 1.2})
    assert "provenance" not in out
    monkeypatch.setattr(cj, "_platform_owner_view", lambda: True)
    own = cj.public({"id": "ad-1", "kind": "video", "status": "failed", "request_id": "req-9", "cost_usd": 0.357,
                     "settings": {"model": "kling3_0", "duration": 5}})
    blob = str(own)
    assert "provenance" not in own
    assert "Higgsfield" not in blob and "Kling" not in blob and "kling3_0" not in blob


def test_casual_asks_hit_the_real_tool_and_questions_stay_with_the_coach(monkeypatch):
    from operator_ai import llm
    monkeypatch.setattr(llm, "available", lambda: False)
    monkeypatch.setattr(llm, "_proxied", lambda: False)
    owner = {"username": "owner", "role": "owner"}
    member = {"username": "member", "role": "member"}

    def tools(text, user=member):
        p, _how = agent.plan(text, None, user)
        return [c.get("tool") for c in p.get("calls") or []], [c.get("skill") for c in p.get("calls") or []]

    t, s = tools("yo can you scan https://example.com/offer for me")
    assert t == ["browse"]
    t, s = tools("scan my website when you get a sec")
    assert t == ["browse"] and agent.plan("scan my website when you get a sec", None, member)[0]["calls"][0]["url"] == ""
    t, s = tools("make me a video ad for cold traffic")
    assert t == ["creative"]
    t, s = tools("give me an image ad")
    assert t == ["creative"]
    t, s = tools("run a bottleneck audit and fix the leak")
    assert s == ["optimise"]
    t, s = tools("review my last sales call")
    assert t == ["review_call"]
    t, s = tools("research what med spas charge for a consult")
    assert t == ["research"]
    t, s = tools("build my vsl")
    assert s == ["vsl"]
    t, s = tools("write my email sequence")
    assert t == ["write_sequence"]
    t, s = tools("check my pipeline")
    assert s == ["optimise"]
    t, s = tools("find 8 leads for dentists", owner)
    assert "find_leads" in t
    t, s = tools("how do I write a vsl")
    assert t == ["coach"] and "build" not in t
    t, s = tools("whats the bottleneck in my business")
    assert "build" not in t
    p, how = agent.plan("Build everything for my client Acme Dental", None, owner)
    assert how == "fast" and p["calls"] == [{"tool": "client_build", "client": "Acme Dental"}]


def test_failed_actions_say_what_happened(monkeypatch):
    from operator_ai import browse
    monkeypatch.setattr(agent.Turn, "persist", lambda self: None)
    monkeypatch.setattr(agent, "client", lambda: False)
    user = {"username": "owner", "role": "owner"}
    turn = agent.Turn(None, None, user)
    turn.user_text = "scan my website"
    out = agent.t_browse(turn, "s", {"tool": "browse", "url": ""}, user)
    assert out.get("needs") == "url" and out.get("final") is True
    assert any(e.get("t") == "question" for e in turn.events)
    assert "example.com" not in (turn.text or "")

    turn = agent.Turn(None, None, user)
    turn.user_text = "research dentists"
    monkeypatch.setattr(browse, "search", lambda *a, **k: [])
    out = agent.t_research(turn, "s", {"tool": "research", "query": "dentists"}, user)
    assert out["sources"] == [] and out.get("final") is True
    assert "nothing I can use" in turn.text
    assert "I found" not in turn.text

    turn = agent.Turn(None, None, user)
    turn.user_text = "make me a video ad"
    monkeypatch.setattr(agent, "_render_credits", lambda: 0)
    out = agent.t_creative(turn, "s", {"tool": "creative", "kind": "video", "prompt": "make me a video ad"}, user)
    assert out["status"] == "unavailable"
    assert "nothing was charged" in out["message"].lower()
    assert "higgsfield" not in out["message"].lower()
    assert "higgsfield" not in turn.text.lower()


def test_direct_action_runs_the_job(monkeypatch):
    assert agent.direct_action("how do I fix my show rate?", False) is None
    scan = agent.direct_action("can you scan my site https://example.com and tell me what's broken", False)
    assert scan["calls"][0]["tool"] == "browse" and scan["calls"][0]["url"].startswith("https://example.com")
    vid = agent.direct_action("make me a video ad for my offer", True)
    assert vid["calls"][0] == {"tool": "creative", "kind": "video", "prompt": "make me a video ad for my offer"}
    bn_ = agent.direct_action("what's the bottleneck in my funnel, just fix it", False)
    assert bn_["calls"][0]["skill"] == "optimise"
    call = agent.direct_action("review my last sales call please", False)
    assert call["calls"][0]["tool"] == "review_call"
    research = agent.direct_action("research roofing coaches in the UK", False)
    assert research["calls"][0]["tool"] == "research"
    funnel = agent.direct_action("build my vsl", False)
    assert funnel["calls"][0]["skill"] == "vsl"
    crm = agent.direct_action("check my pipeline in the crm", False)
    assert crm["calls"][0]["skill"] == "optimise"


def test_voice_prompt_has_no_member_citation_tags():
    from operator_ai import voice_private as vp
    from operator_ai import agent_plus as ap
    assert "CITATIONS WIN" not in vp.INSTRUCTIONS
    assert "Never write [S#]" in vp.INSTRUCTIONS
    assert "I'd be happy to help" in vp.INSTRUCTIONS  # named as a ban, not an opener
    assert "asked what to charge, the first line is a concrete price or range" in ap.QUICK_SYS
    assert "Never open on a different problem" in ap.QUICK_SYS
    assert "[S2]" not in ap.QUICK_SYS
    assert "220 words" in ap.QUICK_SYS


def test_pending_consent_url_is_reused(monkeypatch):
    from operator_ai import threads
    store = {}

    def q(sql, args=(), one=False):
        if "pending_url" in sql and one:
            row = store.get(args[0])
            return row

    def x(sql, args=()):
        if sql.startswith("UPDATE") and "pending_url=?" in sql:
            store[args[1]] = {"pending_url": args[0], "awaiting_consent": 1}
        elif "awaiting_consent=0" in sql:
            store.pop(args[0], None)
        return 1

    monkeypatch.setattr(threads, "ensure_consent_columns", lambda: None)
    monkeypatch.setattr(threads.db, "q", q)
    monkeypatch.setattr(threads.db, "x", x)
    threads.set_pending_consent(7, "https://fathom.video/share/abc")
    assert threads.pending_consent(7) == "https://fathom.video/share/abc"
    threads.clear_pending_consent(7)
    assert threads.pending_consent(7) is None
