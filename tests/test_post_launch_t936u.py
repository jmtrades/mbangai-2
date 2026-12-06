"""t936u post-launch fixes. Offline: fake network, no AI."""
import json
import pytest
from operator_ai import link_reader as LR
from tests.test_link_reader_t865u import Net


@pytest.fixture
def net(monkeypatch):
    def make(routes):
        n = Net(routes); monkeypatch.setattr(LR, "HTTP", n); monkeypatch.setattr(LR, "_guard", lambda u: None); return n
    return make


J3 = json.dumps({"events": [{"tStartMs": 1000, "segs": [{"utf8": "never gonna"}]}, {"tStartMs": 3000, "segs": [{"utf8": " give you up"}]}]})
TRACK = {"captions": {"playerCaptionsTracklistRenderer": {"captionTracks": [{"baseUrl": "https://www.youtube.com/api/timedtext?v=abcdefghijk&lang=en&exp=xpe", "languageCode": "en"}]}}}


def test_youtube_empty_caption_reply_falls_back_to_the_player_endpoint(net):
    page = "<script>var ytInitialPlayerResponse = " + json.dumps({"playabilityStatus": {"status": "OK"}, "videoDetails": {"title": "Demo"}, **TRACK}) + ";</script>"
    api = {"playabilityStatus": {"status": "OK"}, "videoDetails": {"title": "Demo", "lengthSeconds": "212"},
           "captions": {"playerCaptionsTracklistRenderer": {"captionTracks": [{"baseUrl": "https://www.youtube.com/api/timedtext?v=abcdefghijk&lang=en&signature=ok", "languageCode": "en"}]}}}
    def tt(method, url, body):
        return (200, J3) if "signature=ok" in url else (200, "")   # the watch page's link needs a token: empty body
    n = net({"https://www.youtube.com/watch": (200, page), "https://www.youtube.com/youtubei/v1/player": (200, json.dumps(api)), "https://www.youtube.com/api/timedtext": tt})
    got = LR.read("https://www.youtube.com/watch?v=abcdefghijk")
    assert "give you up" in got["text"] and got["title"] == "Demo" and got["duration_s"] == 212
    assert any(m == "POST" and "youtubei/v1/player" in u for m, u, _ in n.calls)


def test_youtube_rate_limited_watch_page_still_reads_through_the_player_endpoint(net):
    api = {"playabilityStatus": {"status": "OK"}, "videoDetails": {"title": "Demo"},
           "captions": {"playerCaptionsTracklistRenderer": {"captionTracks": [{"baseUrl": "https://www.youtube.com/api/timedtext?v=abcdefghijk&lang=en&signature=ok", "languageCode": "en"}]}}}
    net({"https://www.youtube.com/watch": (429, "slow down"), "https://www.youtube.com/youtubei/v1/player": (200, json.dumps(api)), "https://www.youtube.com/api/timedtext": (200, J3)})
    assert "never gonna" in LR.read("https://youtu.be/abcdefghijk")["text"]


def test_youtube_rate_limited_everywhere_keeps_the_honest_message(net):
    net({"https://www.youtube.com/watch": (429, "slow down"), "https://www.youtube.com/youtubei/v1/player": (429, "")})
    with pytest.raises(LR.LinkError) as e: LR.read("https://youtu.be/abcdefghijk")
    assert e.value.reason == "http_429"


# ---------------- connectors question
from operator_ai import connectors_q as CQ


@pytest.mark.parametrize("t", ["Which connectors can I use and which are connected?", "Which connectors do I have?", "Show my connections in Settings",
                               "What apps and integrations can I connect, and which ones are connected right now?", "what is connected",
                               "Which of my accounts are connected?"])   # t963u: answered from memory before
def test_connector_questions_are_recognised(t):
    assert CQ.asks(t)


@pytest.mark.parametrize("t", ["How do I get warm introductions from my connections?", "connect with prospects on LinkedIn", "build me a website",
                               "Write a cold email to a gym owner"])
def test_networking_and_other_asks_are_not(t):
    assert not CQ.asks(t)


def test_answer_lists_connected_and_available_from_the_cards():
    cards = [{"id": "ghl", "title": "GoHighLevel", "group": "CRM", "badge": "Connected · tested 2 min ago"},
             {"id": "meta_ads", "title": "Meta Ads (run ads: launch, monitor, pause, scale)", "group": "Ads", "badge": "Not connected"},
             {"id": "microsoft_mail", "title": "Microsoft 365 (Outlook mail)", "group": "Email", "badge": "Saved, not tested yet"},
             {"id": "whop", "title": "Whop", "group": "Payments", "badge": "Error: token expired"},
             {"id": "notify", "title": "Platform thing", "group": "Messaging", "badge": "Connected", "platform": True}]
    a = CQ.answer(cards)
    assert a.startswith("Connected right now: GoHighLevel.")
    assert "Saved but not tested yet: Microsoft 365 (Outlook mail)." in a and "Whop (token expired)" in a
    assert "- Ads: Meta Ads" in a and "Platform thing" not in a and "Settings > Connections" in a
    assert CQ.answer([c for c in cards if c["id"] == "meta_ads"]).startswith("None of your accounts are connected yet.")


# ---------------- setter scripts keep the lead's currency
from operator_ai.roles import core as RC


def test_request_price_keeps_the_k():
    assert RC.from_request("my demo offer 'Demo Gym Growth' ($2k, 6 weeks)")["price"] == "$2k"
    assert RC.from_request("priced at £497")["price"] == "£497"


def test_pounds_written_by_the_model_go_back_to_dollars_only_for_a_dollar_request():
    assert RC.keep_currency("Investment: £2,000 for 6 weeks", "Set up a setter for my offer ($2k, 6 weeks)") == "Investment: $2,000 for 6 weeks"
    assert RC.keep_currency("Investment: £2,000", "my offer is £2k") == "Investment: £2,000"
    assert RC.keep_currency("Investment: £2,000", "write setter scripts") == "Investment: £2,000"
    assert RC.keep_currency("£2,000 or €1,800", "$2k or €1.8k") == "£2,000 or €1,800"   # mixed currencies: leave it
    assert "currency the member wrote" in RC.ART_SYS


# ---------------- member progress notes and empty list items
def test_member_method_note_has_no_citation_wording():
    assert "cited by lesson name (no passages shown)" not in open("operator_ai/agents/coach.py").read()


def test_pointer_only_list_items_leave_no_empty_number():
    from operator_ai import meaning_guard as M, attribution as A
    assert M.strip_pointers("Do this:\n1. Ask the goal.\n2. Build the model.\n3. [S8]\n4. Add risk reversal.") == "Do this:\n1. Ask the goal.\n2. Build the model.\n3. Add risk reversal."
    assert M.tidy_numbering("1. Ask. 2. Build. 3. 4. Add risk reversal.") == "1. Ask. 2. Build. 3. Add risk reversal."
    assert A.no_lessons_text("1. Ask [S2].\n2. [S8]\n3. Close [S3].") == "1. Ask.\n2. Close."
    assert M.tidy_numbering("Version 2. 1. Then") == "Version 2. 1. Then" and M.tidy_numbering("Pay $2.50 or 3. 5 items") == "Pay $2.50 or 3. 5 items"


# --- item 1: a typed confirmation after the website quote starts the build (member), and the draft preview loads ---
import pytest as _pt_site
@_pt_site.mark.parametrize("conf", ["Yes, build my website", "Start", "yes"])
def test_website_quote_then_typed_confirmation_builds_and_preview_loads(conf, tmp_path, monkeypatch):
    import contextlib, re as _re
    monkeypatch.setenv("OPERATOR_DATA_DIR", str(tmp_path)); monkeypatch.setenv("OPERATOR_DRAFT_PREVIEW_OPEN", "1")
    from operator_ai import agent, db, threads, usage
    monkeypatch.setattr(agent, "_paying", lambda: True)
    monkeypatch.setattr(usage, "billed", lambda *a, **k: contextlib.nullcontext())
    U = {"username": "qa-site-t936u", "role": "client"}
    threads.init()
    def turn(tid, text):
        threads.add_message(tid, "user", text); mid = threads.add_message(tid, "assistant", "", meta={"agent": 1, "status": "running"})
        agent.run_turn(tid, mid, U, text)
        return db.q("SELECT text FROM messages WHERE id=?", (mid,), one=True)["text"]
    tid = threads.create(U, "QA TEST site")
    assert "build your website" in turn(tid, "Build me a website for my demo gym coaching business (TEST DATA)").lower()
    t = turn(tid, conf)
    m = _re.search(r"/s/[0-9a-f]+/\w+", t); assert m, t[:300]
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    r = TestClient(app).get(m.group(0)); assert r.status_code == 200 and "<title>" in r.text


def test_saved_price_without_symbol_counts_as_the_members_own_figure(monkeypatch):
    from operator_ai import coach_fix as CF, member_context
    monkeypatch.setattr(member_context, "profile", lambda u: {"price": "3000"})
    class T: user_text = "how do I structure my webinar offer?"; tid = None; user = {"username": "m"}
    mt = CF._member_text(T())
    out = CF.usd_label("Sell the $3k offer first, then the $97 tripwire.", "GBP", mt)
    assert "£3k" in out and "USD 97" in out


def test_members_own_figure_is_not_called_the_courses():
    from operator_ai import coach_fix as CF
    out = CF.usd_label("Your $3k price needs the maths first. The course puts ad sets at $25-50.", "GBP", "")
    assert "course's figure" not in out.split(".")[0] and "£3k" in out and "USD 25-50 (the course's figure" in out


def test_connectors_reply_never_lists_a_crm_called_the_programme():
    from operator_ai import connectors_q as Q, runtime, agent
    t = Q.answer([{"id": "clickfunnels", "title": "ClickFunnels", "group": "CRM"}, {"id": "close", "title": "Close", "group": "CRM"}])
    shown = agent.client_net(runtime.scrub(t))
    assert "the programme" not in shown and "[source brand]" not in shown and "Funnel builder" in shown and "Close" in shown
