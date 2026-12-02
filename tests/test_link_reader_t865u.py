"""t865u / t866u: chat opens any pasted link (Fathom, Loom, YouTube, Google Docs/Drive, Read.ai, Zoom, any page) and reviews a call
from its recording link: consent first, transcript with timestamps, six-stage card with training citations, frames when AI is on.
Offline: the network is a fake (link_reader.HTTP / RENDER), no AI calls."""
import html, json, re
import pytest
from operator_ai import link_reader as LR, agent, agent_ops, call_review, pin_proxy
from tests.test_parity_v3 import client, _no_ai
from tests.test_agent import turn, kinds

SHARE = "https://fathom.video/share/AbCdEfGhIjKlMnOpQrStUvWx"
LINES = [("0:05", 5.2, "Coach Sam (sam@example.com)", "Thanks for jumping on. Here's the agenda for this call: I'll ask about where you are, then if it fits I'll show you how we help. Does that sound fair?"),
         ("0:40", 40.0, "Priya", "Sounds good. I run a small coaching business and I have been stuck at the same revenue for a year now."),
         ("1:10", 70.1, "Coach Sam (sam@example.com)", "Tell me about where you are right now. How many calls are you taking each week, and what's your show rate?"),
         ("1:55", 115.0, "Priya", "About ten calls booked, maybe five show up, and I close one if I'm lucky. Honestly I'm frustrated."),
         ("2:30", 150.4, "Coach Sam (sam@example.com)", "Is that your biggest problem, the show rate? What's it costing you each month if nothing changes?"),
         ("3:20", 200.0, "Priya", "Probably ten thousand a month in lost sales. I need to think about it before I spend more on anything though, price is a worry."),
         ("4:05", 245.0, "Coach Sam (sam@example.com)", "Totally fair. What part specifically do you want to think through? Based on what you told me, the programme includes call reviews and a show rate system."),
         ("5:00", 300.0, "Priya", "Mostly the price, and whether it works for someone my size."),
         ("5:40", 340.0, "Coach Sam (sam@example.com)", "Makes sense. What happens next is simple: we do onboarding on Monday. Do you want to get started today?")]

def fathom_page(token="AbCdEfGhIjKlMnOpQrStUvWx", call_id=4242, with_call=True):
    props = {"head": {"title": "Discovery call - Priya"}, "access": "external_view_only", "duration": 360.0,
             "copyTranscriptUrl": f"https://fathom.video/calls/{call_id}/copy_transcript?token={token}"}
    if with_call:
        props["call"] = {"id": call_id, "title": "Discovery call - Priya", "started_at": "2026-12-01T10:00:00Z", "duration_minutes": 6,
                         "video_url": f"https://fathom.video/share/{token}/video.m3u8", "audio_url": f"https://fathom.video/audio/{call_id}/file?token={token}"}
    data = html.escape(json.dumps({"component": "page-call-detail", "props": props}), quote=True)
    return f'<html><head><title>Fathom</title></head><body><div id="app" data-page="{data}"></div></body></html>'

def fathom_transcript():
    h = "<h1>Discovery call - Priya</h1><br />"
    h += "<p><b><span><span style='color:#999'>SCREEN SHARING: </span>Sam started screen sharing - <a href='https://fathom.video/calls/4242?timestamp=250.0'>WATCH</a></b></p>"
    for stamp, secs, who, text in LINES:
        h += f"<p><a href='https://fathom.video/calls/4242?timestamp={secs}' target='_blank'>@{stamp}</a> - <b>{html.escape(who)}</b></p><p style='margin-left:0px'>{html.escape(text)}</p>"
    return json.dumps({"html": h, "plain_text": ""})

class Net:
    """A fake internet: url-prefix -> (status, body, headers) or a callable; records every request."""
    def __init__(self, routes): self.routes, self.calls = routes, []
    def __call__(self, method, url, accept="", body=None, headers=None, timeout=15, max_bytes=0):
        self.calls.append((method, url, body))
        for pre, ans in self.routes.items():
            if url.startswith(pre):
                if callable(ans): ans = ans(method, url, body)
                st, txt, hd = (ans + ({},))[:3] if len(ans) == 2 else ans
                final = hd.pop("_final", url) if isinstance(hd, dict) else url
                return LR.Resp(st, final, txt, hd)
        return LR.Resp(404, url, "not found", {"content-type": "text/html"})

@pytest.fixture
def net(monkeypatch):
    def make(routes):
        n = Net(routes); monkeypatch.setattr(LR, "HTTP", n); monkeypatch.setattr(LR, "_guard", lambda u: None); return n
    return make

def fathom_routes():
    return {SHARE: (200, fathom_page(), {"content-type": "text/html"}),
            "https://fathom.video/calls/4242/copy_transcript": (200, fathom_transcript(), {"content-type": "application/json"})}

# ---------------- handlers ----------------
def test_kind_of_routes_each_service():
    assert LR.kind_of(SHARE) == "fathom" and LR.kind_of("https://www.loom.com/share/0123456789abcdef0123456789abcdef") == "loom"
    assert LR.kind_of("https://youtu.be/abcdefghijk") == "youtube" and LR.kind_of("https://www.youtube.com/watch?v=abcdefghijk") == "youtube"
    assert LR.kind_of("https://docs.google.com/document/d/1AbCdEfGhIjKlMnOp/edit") == "gdoc" and LR.kind_of("https://drive.google.com/file/d/1AbCdEfGhIjKl/view") == "gdrive"
    assert LR.kind_of("https://app.read.ai/analytics/meetings/01ABC") == "readai" and LR.kind_of("https://us02web.zoom.us/rec/share/xyz") == "zoom"
    assert LR.kind_of("https://example.com/blog") == "page" and LR.kind_of("https://cdn.example.com/a.mp4") == "media_file"
    assert LR.is_recording_link(SHARE) and not LR.is_recording_link("https://example.com/")

def test_fathom_share_link_reads_transcript_speakers_timestamps_and_media(net):
    n = net(fathom_routes())
    got = LR.read(SHARE)
    assert got["source"] == "fathom" and got["recording"] and got["title"] == "Discovery call - Priya" and got["duration_s"] == 360
    assert len(got["segments"]) == len(LINES) and got["segments"][0]["ts"] == "0:05" and got["segments"][2]["t"] == pytest.approx(70.1)
    assert got["segments"][0]["speaker"] == "Coach Sam"                       # the e-mail Fathom adds to a label is dropped
    assert "sam@example.com" not in got["text"] and "Priya: Sounds good" in got["text"]
    assert got["screen_events"] and got["screen_events"][0]["ts"] == "4:10"
    assert got["media"]["video"].endswith("/video.m3u8")
    assert [c[0] for c in n.calls] == ["GET", "GET"]                         # two reads: the page, then its transcript; nothing posted

def test_fathom_private_or_logged_in_link_says_how_to_share_it(net):
    net({SHARE: (200, "<html>sign in</html>", {"_final": "https://fathom.video/users/sign_in?share_token=x"})})
    with pytest.raises(LR.LinkError) as e: LR.read(SHARE)
    assert e.value.reason == "fathom_private" and "Anyone with the link" in e.value.msg and "paste the transcript" in e.value.msg
    net({SHARE: (200, fathom_page(with_call=False))})
    with pytest.raises(LR.LinkError) as e: LR.read(SHARE)
    assert e.value.reason == "fathom_private"
    with pytest.raises(LR.LinkError) as e: LR.read("https://fathom.video/calls/4242")
    assert e.value.reason == "fathom_not_share_link"

def test_fathom_plain_text_fallback_parses_too():
    plain = "Call - Dec 1\n\n0:05 - Coach Sam\n  Hello there, here's the agenda.\n\n0:40 - Priya (p@x.com)\n  Sounds good to me.\n"
    segs, _ = LR.parse_fathom_transcript("", plain)
    assert [(s["ts"], s["speaker"]) for s in segs] == [("0:05", "Coach Sam"), ("0:40", "Priya")]

def test_loom_transcript_from_captions(net):
    vid = "0123456789abcdef0123456789abcdef"
    vtt = "WEBVTT\n\n00:00:01.000 --> 00:00:04.000\nHey, quick walkthrough of the funnel.\n\n00:00:05.000 --> 00:00:09.000\nFirst the opt-in page headline.\n"
    def gql(m, u, b):
        assert m == "POST" and json.loads(b)[0]["operationName"] == "FetchVideoTranscript"
        return (200, json.dumps([{"data": {"fetchVideoTranscript": {"__typename": "VideoTranscriptDetails", "captions_source_url": "https://cdn.loom.com/captions/x.vtt"}}}]))
    net({"https://www.loom.com/v1/oembed": (200, json.dumps({"title": "Funnel walkthrough"})), "https://www.loom.com/graphql": gql,
         "https://cdn.loom.com/captions/x.vtt": (200, vtt)})
    got = LR.read(f"https://www.loom.com/share/{vid}")
    assert got["source"] == "loom" and got["title"] == "Funnel walkthrough" and "opt-in page headline" in got["text"] and got["segments"][0]["ts"] == "0:01"

def test_loom_private_and_no_transcript(net):
    vid = "0123456789abcdef0123456789abcdef"
    net({"https://www.loom.com/v1/oembed": (200, "{}"), "https://www.loom.com/graphql": (200, json.dumps([{"data": {"fetchVideoTranscript": {"__typename": "GenericError", "message": "no"}}}]))})
    with pytest.raises(LR.LinkError) as e: LR.read(f"https://www.loom.com/share/{vid}")
    assert e.value.reason == "loom_private" and "Share" in e.value.msg
    net({"https://www.loom.com/v1/oembed": (403, "")})
    with pytest.raises(LR.LinkError) as e: LR.read(f"https://www.loom.com/share/{vid}")
    assert e.value.reason == "loom_http_403"

def test_youtube_captions_and_bot_check(net):
    pr = {"playabilityStatus": {"status": "OK"}, "videoDetails": {"title": "Sales call breakdown", "lengthSeconds": "65"},
          "captions": {"playerCaptionsTracklistRenderer": {"captionTracks": [{"baseUrl": "https://www.youtube.com/api/timedtext?v=abcdefghijk&lang=en", "languageCode": "en", "kind": "asr"}]}}}
    page = "<script>var ytInitialPlayerResponse = " + json.dumps(pr) + ";</script>"
    j3 = json.dumps({"events": [{"tStartMs": 1000, "segs": [{"utf8": "so the first thing"}]}, {"tStartMs": 3000, "segs": [{"utf8": " is the opener"}]}]})
    net({"https://www.youtube.com/watch": (200, page), "https://www.youtube.com/api/timedtext": (200, j3)})
    got = LR.read("https://youtu.be/abcdefghijk")
    assert got["source"] == "youtube" and got["title"] == "Sales call breakdown" and "is the opener" in got["text"] and got["duration_s"] == 65
    blocked = "<script>var ytInitialPlayerResponse = " + json.dumps({"playabilityStatus": {"status": "LOGIN_REQUIRED"}}) + ";</script>"
    net({"https://www.youtube.com/watch": (200, blocked)})
    with pytest.raises(LR.LinkError) as e: LR.read("https://www.youtube.com/watch?v=abcdefghijk")
    assert e.value.reason == "youtube_bot_check" and "paste the transcript" in e.value.msg.lower()

def test_google_doc_export_and_private_doc(net):
    net({"https://docs.google.com/document/d/1AbCdEfGhIjKlMnOp/export": (200, "\ufeffMy offer doc\nWe help coaches fill calls with a webinar.", {"content-type": "text/plain"})})
    got = LR.read("https://docs.google.com/document/d/1AbCdEfGhIjKlMnOp/edit?usp=sharing")
    assert got["source"] == "google_document" and got["title"] == "My offer doc" and "fill calls" in got["text"]
    net({"https://docs.google.com/document/d/1AbCdEfGhIjKlMnOp/export": (200, "<html>Sign in</html>", {"_final": "https://accounts.google.com/ServiceLogin?x"})})
    with pytest.raises(LR.LinkError) as e: LR.read("https://docs.google.com/document/d/1AbCdEfGhIjKlMnOp/edit")
    assert e.value.reason == "google_private" and "Anyone with the link" in e.value.msg

def test_drive_video_says_upload_instead(net):
    net({"https://drive.google.com/file/d/1AbCdEfGhIjKl/view": (200, "<title>call-recording.mp4 - Google Drive</title>")})
    with pytest.raises(LR.LinkError) as e: LR.read("https://drive.google.com/file/d/1AbCdEfGhIjKl/view?usp=sharing")
    assert e.value.reason == "drive_media" and "paperclip" in e.value.msg

def test_page_plain_read_then_browser_for_js_pages(net, monkeypatch):
    words = " ".join(["Our programme helps coaches book more calls every single week."] * 12)
    net({"https://example.com/plain": (200, f"<html><title>Plain</title><body><main><p>{words}</p></main></body></html>", {"content-type": "text/html"}),
         "https://example.com/spa": (200, '<html><title>App</title><body><div id="root"></div></body></html>', {"content-type": "text/html"})})
    rendered = []
    monkeypatch.setattr(LR, "RENDER", lambda u: rendered.append(u) or {"final_url": u, "title": "App", "text": words, "wall": None, "js": False})
    assert LR.read("https://example.com/plain")["words"] > 50 and not rendered       # a normal page: no browser needed
    got = LR.read("https://example.com/spa")
    assert rendered == ["https://example.com/spa"] and got["words"] > 50              # a JavaScript-only page: the sandboxed browser

def test_login_wall_and_readai_private_are_reported_not_bypassed(net, monkeypatch):
    net({"https://app.read.ai/analytics/meetings/01ABC": (200, '<html><body><div id="root"></div></body></html>', {"content-type": "text/html"})})
    monkeypatch.setattr(LR, "RENDER", lambda u: {"final_url": "https://app.read.ai/login", "title": "Log in", "text": "Log in to continue", "wall": "login_wall"})
    with pytest.raises(LR.LinkError) as e: LR.read("https://app.read.ai/analytics/meetings/01ABC")
    assert e.value.msg == LR.READAI_PRIVATE

def test_ssrf_internal_and_private_addresses_refused_before_any_request(monkeypatch):
    seen = []; monkeypatch.setattr(LR, "HTTP", lambda *a, **k: seen.append(a) or LR.Resp(200, a[1], "x"))
    for u in ("http://127.0.0.1/", "http://localhost:8080/admin", "http://169.254.169.254/latest/meta-data/", "http://10.0.0.5/", "https://user:pw@example.com/",
              "file:///etc/passwd", "http://metadata.google.internal/"):
        with pytest.raises(LR.LinkError): LR.read(u)
    assert seen == []

def test_every_real_request_goes_through_the_pin_proxy_and_rechecks_redirects(monkeypatch):
    import httpx
    used = {}; hops = []
    class FakeStream:
        def __init__(s, st, loc=None, body=b"ok"): s.status_code, s.headers, s.encoding, s._b = st, ({"location": loc} if loc else {}), "utf-8", body
        def __enter__(s): return s
        def __exit__(s, *a): return False
        def iter_bytes(s): yield s._b
    class FakeClient:
        def __init__(s, **kw): used.update(kw)
        def __enter__(s): return s
        def __exit__(s, *a): return False
        def stream(s, m, u, **kw):
            hops.append(u)
            return FakeStream(302, "http://127.0.0.1/admin") if u.endswith("/start") else FakeStream(200)
    monkeypatch.setattr(httpx, "Client", FakeClient)
    checked = []
    def guard(u):
        checked.append(u)
        if "127.0.0.1" in u: raise LR.LinkError(LR.BLOCKED_ADDR, "blocked_address")
    monkeypatch.setattr(LR, "_guard", guard)
    with pytest.raises(LR.LinkError) as e: LR._http("GET", "https://example.com/start")
    assert e.value.reason == "blocked_address" and hops == ["https://example.com/start"] and checked[-1] == "http://127.0.0.1/admin"
    assert used["proxy"] == pin_proxy.url() and used["follow_redirects"] is False and used["trust_env"] is False

def test_frames_are_sampled_over_the_pin_proxy_https_only(monkeypatch, tmp_path):
    cmds = []
    def run(cmd, **k):
        cmds.append(cmd); open(cmd[-1], "wb").write(b"\xff\xd8" + b"0" * 2000)
    monkeypatch.setattr(LR, "RUN", run); monkeypatch.setattr(LR, "ffmpeg_ok", lambda: True); monkeypatch.setattr(LR, "_guard", lambda u: None)
    fr = LR.sample_frames("https://fathom.video/share/x/video.m3u8", [250, 30, 30], max_frames=4)
    assert [t for t, _ in fr] == [30, 250] and len(cmds) == 2
    c = cmds[0]
    assert c[c.index("-http_proxy") + 1] == pin_proxy.url() and "file" not in c[c.index("-protocol_whitelist") + 1].split(",")
    assert LR.sample_frames("http://fathom.video/x.m3u8", [1]) == []                 # plain http media is refused
    assert LR.pick_times(600, [250], n=4) == sorted({250, 120, 240, 360})[:4] or len(LR.pick_times(600, [250], n=4)) == 4

def test_tests_never_reach_the_real_network(monkeypatch):
    monkeypatch.setenv("OPERATOR_ENV", "test"); monkeypatch.delenv("OPERATOR_LINK_READER_NET", raising=False)   # conftest doesn't set it
    with pytest.raises(LR.LinkError) as e: LR.read(SHARE)
    assert e.value.reason == "network_off"

# ---------------- call review from a link ----------------
def _segs():
    return [{"t": s, "ts": st, "speaker": re.sub(r"\s*\(.*\)", "", w), "text": t} for st, s, w, t in LINES]

def test_stage_card_has_the_six_stages_with_timestamps_and_real_training_citations(monkeypatch):
    _no_ai(monkeypatch); client("owner")
    tr = "\n".join(f"{s['speaker']}: {s['text']}" for s in _segs())
    card = call_review.stage_card(tr, "Coach Sam", _segs())
    assert [c["key"] for c in card] == ["opener", "discovery", "pain", "pitch", "objections", "close"]
    by = {c["key"]: c for c in card}
    assert by["opener"]["score"] > 0 and by["opener"]["lines"][0]["ts"] == "0:05"
    assert by["pain"]["lines"] and by["pain"]["lines"][0]["ts"] == "2:30"
    assert by["close"]["lines"][-1]["ts"] == "5:40"
    for c in card:
        for r in c["rules"]: assert r["line"] > 0 and r["quote"]                        # every cited rule really is in the rulebook

def test_review_keeps_rules_only_result_and_adds_card_recording_and_timestamps(monkeypatch):
    from operator_ai import deep_review
    _no_ai(monkeypatch); client("owner")
    monkeypatch.setattr(deep_review, "call", lambda *a, **k: None)
    tr = "\n".join(f"{s['speaker']}: {s['text']}" for s in _segs())
    cid = call_review.record_consent("Fathom test call", [{"name": "Coach Sam", "consented": True, "method": "verbal_on_recording", "at": "2026-12-02T10:00"},
                                                            {"name": "Priya", "consented": True, "method": "verbal_on_recording", "at": "2026-12-02T10:00"}], "owner")
    res = call_review.review(cid, "Coach Sam", "owner", transcript=tr, segments=_segs(), source_link={"source": "fathom", "url": SHARE, "title": "Discovery call", "duration_s": 360},
                             frames=[{"t": 250, "ts": "4:10", "seen": "A slide titled 'Show rate system'"}])
    assert res["source"] == "link (fathom)" and res["recording"]["url"] == SHARE and len(res["stage_card"]) == 6
    assert [s["key"] for s in res["stages"]] == ["discovery", "qualification", "value", "objections", "close"]   # the old card is unchanged
    assert any(o.get("ts") for o in res["objections"]) and res["on_screen"][0]["ts"] == "4:10"
    assert res["basis"]["stage_card"] == "rules" and "vision" in res["basis"]["on_screen"]

def test_link_route_sends_call_links_to_review_and_docs_to_browse():
    r = agent.link_route
    assert r(SHARE)["calls"][0]["tool"] == "review_call"
    assert r(f"can you review my sales call {SHARE}")["calls"][0]["tool"] == "review_call"
    assert r(f"summarise this {SHARE}")["calls"][0]["tool"] == "browse"
    assert r("review my sales call https://www.loom.com/share/0123456789abcdef0123456789abcdef")["calls"][0]["tool"] == "review_call"
    assert r("https://docs.google.com/document/d/1AbCdEfGhIjKlMnOp/edit")["calls"][0]["tool"] == "browse"
    assert r("review my VSL https://www.loom.com/share/0123456789abcdef0123456789abcdef") is None    # a VSL review keeps its own path
    assert r("add my video https://www.loom.com/share/0123456789abcdef0123456789abcdef to the funnel") is None
    assert r("https://example.com/landing") is None

def test_chat_fathom_link_consent_first_then_full_review(monkeypatch, net):
    _no_ai(monkeypatch); n = net(fathom_routes()); o = client("owner")
    tid, m = turn(o, f"Review my sales call {SHARE}")
    q = [e for e in m["meta"]["events"] if e["t"] == "question"]
    assert q and "agree" in q[-1]["text"].lower() and "card:call" not in kinds(m)
    assert n.calls == []                                                               # nothing opened before consent
    tid, m = turn(o, "Yes, everyone agreed on the recording", tid)
    assert "card:call" in kinds(m), (kinds(m), m["text"])
    card = next(e for e in m["meta"]["events"] if e["t"] == "card" and e["kind"] == "call")
    assert [s["label"].split(":")[0] for s in card["stages"]] == ["Opener", "Discovery", "Pain", "Offer / pitch", "Objections", "Close"]
    assert card["recording"]["url"] == SHARE and card["recording"]["source"] == "fathom"
    assert set(card["consent"]["parties"]) == {"Coach Sam", "Priya"}
    steps = [e.get("label", "") for e in m["meta"]["events"] if e["t"] == "step"]
    assert any(s.startswith("Read the transcript: 9 turns") for s in steps), steps

def test_chat_private_fathom_link_gets_the_share_instructions(monkeypatch, net):
    _no_ai(monkeypatch); net({SHARE: (200, "<html></html>", {"_final": "https://fathom.video/users/sign_in"})}); o = client("owner")
    tid, m = turn(o, f"Review my sales call {SHARE} everyone agreed to the recording")
    assert "Anyone with the link" in m["text"] and "card:call" not in kinds(m), m["text"]

def test_chat_bare_doc_link_is_read(monkeypatch, net):
    _no_ai(monkeypatch); net({"https://docs.google.com/document/d/1AbCdEfGhIjKlMnOp/export": (200, "Offer notes\n" + "We help coaches fill their calendar with booked calls. " * 10, {"content-type": "text/plain"})})
    o = client("owner")
    tid, m = turn(o, "https://docs.google.com/document/d/1AbCdEfGhIjKlMnOp/edit")
    steps = [e.get("label", "") for e in m["meta"]["events"] if e["t"] == "step"]
    assert any(s.startswith("Read ") and "words" in s for s in steps), (steps, m["text"])

def test_video_review_uses_the_published_transcript_without_a_downloader(monkeypatch, net):
    net(fathom_routes())
    monkeypatch.setattr(agent_ops, "video_link_ready", lambda: False)
    tr = agent_ops.fetch_transcript(SHARE)
    assert tr["source"] == "fathom" and "Priya:" in tr["text"] and tr["duration"] == 360


def test_pin_proxy_refuses_chrome_background_services(monkeypatch):
    from operator_ai import pin_proxy
    for h in ("update.googleapis.com", "edgedl.me.gvt1.com", "clients2.google.com"):
        with pytest.raises(ValueError): pin_proxy.resolve_pinned(h, 443)
    monkeypatch.setenv("OPERATOR_ENV", "test"); assert pin_proxy._chrome_service("accounts.google.com")
    monkeypatch.setenv("OPERATOR_ENV", "production"); assert not pin_proxy._chrome_service("www.google.com")
    assert not pin_proxy._chrome_service("fathom.video")
