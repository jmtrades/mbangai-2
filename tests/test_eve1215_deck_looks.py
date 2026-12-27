"""Evening round, 15 Dec, item 9: "Decks look too similar: 10 of 66 pairs scored over 0.6. Get every pair under 0.6."

Twelve made-up (DEMO) members each get their first designed deck, one after another, each in their own workspace. Every pair of the
twelve is scored with the deck engine's own similarity(); none may reach 0.6.

Also: the list of recent looks holds the look only (never a word, a name or a workspace), it is trimmed, a member's default look is
kept when nothing recent is near it, a failure of the list never stops a deck, and "Customise design" still gives a different look."""
import itertools, json

import pytest

from exec_fakes import tenant
from operator_ai import deck_design as DD

MEMBERS = [
    ("DEMO Zorblax Pilates", "postnatal pilates", "new mums", "warm"),
    ("DEMO Quibble Growth Agency", "dental marketing agency", "dental clinic owners", "direct"),
    ("DEMO Podlet Candles", "ecommerce home fragrance", "gift buyers", "playful"),
    ("DEMO Brindlewick Plumbing", "emergency plumbing", "homeowners with a leak", "direct"),
    ("DEMO Fennimore Finance Coaching", "money coaching", "freelancers with irregular income", "pro"),
    ("DEMO Tumblethorn Dog Training", "puppy training", "first-time dog owners", "warm"),
    ("DEMO Oxbarrow Strength", "online strength coaching", "desk workers over 40", "direct"),
    ("DEMO Lumenvale Photography", "wedding photography", "engaged couples", "warm"),
    ("DEMO Kestrelby Bookkeeping", "bookkeeping for tradespeople", "electricians behind on their books", "pro"),
    ("DEMO Wrenfield Language School", "business English lessons", "engineers moving abroad", "neutral"),
    ("DEMO Marlowe & Finch Property", "buy-to-let property coaching", "first-time landlords", "pro"),
    ("DEMO Snorkelwick Dating", "dating coaching", "divorced men over 40", "playful"),
]


def _slides(name, niche, who):
    from operator_ai import full_build
    return full_build.rules_webinar_slides(request=f"build a webinar for {name}, {niche}", ctx=f"{name}: {niche}", who=who, offer=f"{name} 12 week programme", result="", pain="")


def _make_all(tmp_path, members=MEMBERS):
    from operator_ai import schema, tenancy, workers
    sigs = []
    for i, (name, niche, who, tone) in enumerate(members):
        t = tenant(practice=False)
        with tenancy.use(t):
            schema.init_bound()
            workers.put_profile("boss", {"business_name": name, "niche": niche, "avatar": who, "tone": tone, "offer": f"{name} 12 week programme"}, "boss")
            d = tmp_path / f"deck{i}"; d.mkdir()
            DD.write(d, _slides(name, niche, who), f"{name}: the webinar", username="boss", key=f"k{i}")
            st = json.loads((d / "design.json").read_text(encoding="utf-8"))
            sigs.append(st["versions"][-1]["sig"])
    return sigs


def _pairs(sigs):
    return sorted(((DD.similarity(a, b), i, j) for (i, a), (j, b) in itertools.combinations(enumerate(sigs), 2)), reverse=True)


@pytest.fixture
def clean_looks():
    DD._looks_table().reg_exec("DELETE FROM deck_looks", write=True)
    yield
    DD._looks_table().reg_exec("DELETE FROM deck_looks", write=True)


def test_twelve_members_no_two_decks_look_alike(tmp_path, clean_looks):
    sigs = _make_all(tmp_path)
    pairs = _pairs(sigs)
    assert len(sigs) == 12 and len(pairs) == 66
    bad = [p for p in pairs if p[0] >= DD.SIMILAR_MAX]
    assert not bad, f"{len(bad)} of 66 pairs at or over {DD.SIMILAR_MAX}: {bad[:10]} {[(s['style'], s['hue'], s['head'], s['mode']) for s in sigs]}"
    assert len({s["style"] for s in sigs}) >= 6, [s["style"] for s in sigs]       # the styles are spread, not two or three used for everyone


def test_without_the_shared_list_the_same_members_do_collide(tmp_path, clean_looks, monkeypatch):
    """The fault as it was seen: each member's look picked from their own inputs alone."""
    monkeypatch.setattr(DD, "apart", lambda *a, **k: (None, 0))
    bad = [p for p in _pairs(_make_all(tmp_path)) if p[0] > DD.SIMILAR_MAX]
    assert bad, "these 12 members no longer collide on their default looks: pick members that do, or this file proves nothing"


def test_the_list_holds_the_look_only_and_is_trimmed(tmp_path, clean_looks):
    _make_all(tmp_path, MEMBERS[:3])
    rows = DD._looks_table().reg_exec("SELECT * FROM deck_looks ORDER BY id")
    assert len(rows) == 3
    for r in rows:
        assert set(r) == {"id", "ts", "sig"} and set(json.loads(r["sig"])) == {"style", "mode", "hue", "sat", "head", "mix"}
        assert "DEMO" not in r["sig"] and "boss" not in r["sig"]
    for _ in range(DD.LOOKS_KEPT * 5): DD.look_add({"style": "rail", "mode": "light", "hue": 10, "sat": 0.5, "head": "Arial", "mix": {}})
    assert len(DD._looks_table().reg_exec("SELECT id FROM deck_looks")) <= DD.LOOKS_KEPT * 4 + 1
    assert len(DD.looks()) == DD.LOOKS_KEPT


def test_default_look_is_kept_when_nothing_recent_is_near(clean_looks):
    assert DD.apart("DEMO Zorblax Pilates: the webinar", "boss") == (None, 0)                    # nothing made yet
    base = DD._theme_sig(DD.theme("DEMO Zorblax Pilates: the webinar", "", "boss"))
    far = {"style": next(s for s in DD.STYLES if s != base["style"]), "mode": "dark" if base["mode"] != "dark" else "light", "hue": (base["hue"] + 180) % 360,
           "sat": 0.6, "head": "Georgia" if base["head"] != "Georgia" else "Arial", "mix": {}}
    assert DD.apart("DEMO Zorblax Pilates: the webinar", "boss", others=[far]) == (None, 0)
    style, nonce = DD.apart("DEMO Zorblax Pilates: the webinar", "boss", others=[dict(base)])      # an identical recent look: move away
    moved = DD._theme_sig(DD.theme("DEMO Zorblax Pilates: the webinar", "", "boss", style=style, nonce=nonce))
    assert (style, nonce) != (None, 0) and DD.similarity({**moved, "mix": {}}, {**base, "mix": {}}) <= DD.APART_MAX


def test_a_broken_list_never_stops_a_deck(tmp_path, clean_looks, monkeypatch):
    def boom(*a, **k): raise RuntimeError("registry is locked")
    with monkeypatch.context() as m:
        m.setattr(DD, "_looks_table", boom)
        assert DD.looks() == [] and DD.look_add({"style": "rail"}) is None
        d = tmp_path / "d"; d.mkdir()
        r = DD.write(d, _slides(*MEMBERS[0][:3]), "DEMO Zorblax Pilates: the webinar", username="boss", key="k")
        assert r["design"] and (d / "deck.pptx").is_file()


def test_customise_design_still_changes_the_look(tmp_path, clean_looks):
    d = tmp_path / "d"; d.mkdir()
    first = DD.write(d, _slides(*MEMBERS[1][:3]), "DEMO Quibble Growth Agency: the webinar", username="boss", key="k")
    r = DD.restyle(d)
    assert r["style"] != first["style"] and r["difference"] >= 0.3 and r["version"] == 2


def test_the_list_is_made_again_in_another_data_folder(tmp_path, monkeypatch):
    """PR 61: the "table is ready" flag was one per process, so a second data folder never got the table and its looks were lost."""
    from operator_ai import tenancy
    DD.look_add({"style": "a", "mode": "light", "hue": .1, "sat": .5, "head": "x", "mix": []})
    monkeypatch.setattr(tenancy, "root", lambda: tmp_path)
    DD.look_add({"style": "b", "mode": "light", "hue": .2, "sat": .5, "head": "y", "mix": []})
    assert [x["style"] for x in DD.looks()] == ["b"]
