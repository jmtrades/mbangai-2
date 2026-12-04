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
