"""P8 #6: lesson titles keep their own words ("What To Do When Ads/Funnels Aren't Working Anymore" lost "Ads/Funnels" to the path
stripper), real paths still go; and course-lesson citations (VSL answers) get a timestamp from the lesson's timed KB copy when the
chunk's opening words match exactly one timed paragraph (never a guess)."""
import json
from types import SimpleNamespace as NS
from operator_ai import attribution, tools


def test_title_keeps_slash_words():
    assert attribution.clean_title("What To Do When Ads/Funnels Aren't Working Anymore") == "What To Do When Ads/Funnels Aren't Working Anymore"
    assert attribution.clean_title("DM/Email follow-up, 3:10") == "DM/Email follow-up"


def test_real_paths_still_removed():
    for t in ("VSL lesson course/transcripts/4efllssh61.txt", "VSL lesson kb/kajabi/abc.e95ade80.txt", "VSL lesson notes/vsl.md"):
        out = attribution.clean_title(t)
        assert "/" not in out and out.startswith("VSL lesson"), out


def _layout(tmp_path):
    v = tmp_path / "views" / "c1"
    (v / "course" / "transcripts").mkdir(parents=True); (v / "kb" / "kajabi").mkdir(parents=True)
    (v / "course" / "transcripts" / "abc123.txt").write_text(
        "Intro\nSo the first ten seconds of your VSL say who it is for.\nThen you name the problem.\n"
        "Now the offer: one clear call to action at the end of the video.\n", encoding="utf-8")
    (v / "kb" / "kajabi" / "abc123.e95ade80.txt").write_text(
        "Hey everyone, welcome. So the first ten seconds of your VSL say who it is for. Then you name the problem.\n"
        "Now the offer: one clear call to action at the end of the video. That's it.\n", encoding="utf-8")
    (v / "kb" / "kajabi" / "abc123.e95ade80.times.json").write_text(json.dumps([0, 724]), encoding="utf-8")
    return v / "course" / "transcripts" / "abc123.txt"


def test_course_lesson_citation_gets_the_twin_timestamp(tmp_path):
    p = _layout(tmp_path); tools._TWIN.clear()
    assert tools._ts(NS(corpus="course", path=str(p), line_start=4)) == {"at": "0:12:04"}
    assert tools._ts(NS(corpus="course", path=str(p), line_start=2)) == {"at": "0:00:00"}


def test_no_match_means_no_timestamp(tmp_path):
    p = _layout(tmp_path); tools._TWIN.clear()
    p.write_text("Totally different words that appear nowhere in the timed copy at all.\n", encoding="utf-8")
    tools._TWIN.clear()
    assert tools._ts(NS(corpus="course", path=str(p), line_start=1)) == {}
    assert tools._ts(NS(corpus="sops", path=str(p), line_start=1)) == {}


def test_member_label_carries_the_time(monkeypatch):
    monkeypatch.setattr(attribution, "_owner_view", lambda: False)
    c =attribution.member_cite({"ref": "S1", "title": "VSL structure", "kind": "lesson", "_origin": "programme", "at": "0:12:04"}, "")
    assert c["label"].startswith("Programme, ") and c["label"].endswith("0:12:04")
