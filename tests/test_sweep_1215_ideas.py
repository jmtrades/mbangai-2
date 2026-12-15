"""Fix + sweep round, 15 Dec 2026, section 1 bug 3 (seen live on the owner account).

The ranked-ideas table listed "7-day reel series" four times and one row's idea was only "Fitness coach:". Now the same idea is listed
once, a row whose idea or reason is empty or cut off is left out, and long text ends on a whole word."""
import pytest
from operator_ai.roles import core, ideation as ID

U = {"username": "sweep1215-ideas", "role": "owner"}


def _idea(text, why="Cheap to test this week", t="Content", **kw):
    return {"type": t, "idea": text, "impact": kw.get("impact", 4), "confidence": 4, "ease": 4, "why": why}


def _rows(monkeypatch, ideas, ask="give me 8 ideas for a fitness coach"):
    monkeypatch.setattr(core, "ai_json", lambda *a, **k: {"ideas": ideas})
    monkeypatch.setattr(core, "memory_lines", lambda *a, **k: [])
    md, _ev, rows = ID.ideas(ask, U)
    return md, rows


def test_the_same_idea_is_listed_once(monkeypatch):
    ideas = [_idea("Before and after form check reel for squats"), _idea("Client question of the week answered on camera"),
             _idea("Myth of the week: one gym belief, tested"), _idea("Kitchen tour: five staples a coach always buys"),
             _idea("Day in the life of a new client, week one"),
             _idea("7-day reel series"), _idea("7-Day Reel Series."), _idea("6. 7-day reel series"), _idea("  7-day   reel series  ")]
    md, rows = _rows(monkeypatch, ideas)
    texts = [r[2] for r in rows]
    assert sum("reel series" in t.lower() for t in texts) == 1, texts
    assert len(texts) == len({ID.same_key(t) for t in texts}) == 6, texts
    assert md.lower().count("7-day reel series") == 1
    assert [r[0] for r in rows] == list(range(1, len(rows) + 1))          # numbered 1..n with no gaps


@pytest.mark.parametrize("bad", ["Fitness coach:", "", "   ", "Hook:", "7-day reel series for the", "Reels -", "A", "Carousel about protein and"])
def test_an_empty_or_cut_off_idea_is_left_out(monkeypatch, bad):
    good = [_idea(f"Weekly teardown number {i} of a public gym advert") for i in range(1, 7)]
    md, rows = _rows(monkeypatch, good[:3] + [_idea(bad)] + good[3:])
    texts = [r[2] for r in rows]
    assert len(rows) == 6 and all(t in [g["idea"] for g in good] for t in texts), texts
    assert "| Fitness coach: |" not in md and "|  |" not in md


def test_a_row_with_no_reason_is_left_out_and_every_cell_is_filled(monkeypatch):
    good = [_idea(f"Client story number {i} told in three short clips") for i in range(1, 7)]
    md, rows = _rows(monkeypatch, good + [_idea("Reel about the warm-up nobody does", why=""), _idea("Reel about sleep and recovery basics", why="Because of the")])
    assert len(rows) == 6
    for r in rows:
        assert all(str(c).strip() for c in r), r
    table = [ln for ln in md.splitlines() if ln.startswith("| ") and not ln.startswith("| #")]
    assert len(table) == 6 and all(all(c.strip() for c in ln.strip("|").split("|")) for ln in table), table


def test_long_text_ends_on_a_whole_word(monkeypatch):
    long = "Film a weekly series where one client explains in their own words what changed in their training routine " * 3
    md, rows = _rows(monkeypatch, [_idea(long)] + [_idea(f"Short and whole idea number {i} for the gym") for i in range(1, 6)])
    cut = [r[2] for r in rows if r[2].startswith("Film a weekly")]
    assert cut and len(cut[0]) <= 140 and long.startswith(cut[0]) and long[len(cut[0])] == " ", cut


def test_too_few_whole_ideas_falls_back_to_the_labelled_staples_without_repeats(monkeypatch):
    md, rows = _rows(monkeypatch, [_idea("7-day reel series")] * 6 + [_idea("Fitness coach:")])
    texts = [r[2] for r in rows]
    assert md.startswith("> **Template fallback") and len(texts) == len({ID.same_key(t) for t in texts}) >= 5, texts


def test_helpers():
    assert ID.whole("Fitness coach:") == "" and ID.whole("7-day reel series") == "7-day reel series"
    assert ID.whole("fits", min_words=1) == "fits" and ID.whole("", min_words=1) == ""
    assert ID.same_key("6. 7-Day Reel Series!") == ID.same_key("7-day reel series")
    assert ID.short("one two three", 9) == "one two" and ID.short("one two", 20) == "one two"
    assert [r[1] for r in ID.unique([("a", "Same idea here"), ("b", "same IDEA here."), ("c", "Another idea here")])] == ["Same idea here", "Another idea here"]
