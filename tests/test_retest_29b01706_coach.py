"""Retest 29b01706 (20 Nov 17:30 UK): not-covered honesty (n01 / TikTok Shop), visual fallback for v12/v19/v21, A15 cut-short
build closing line and half price. No model calls."""
import types

from operator_ai import completeness as C, usage, visual_knowledge as vk
from operator_ai.agents import coach

N01 = ("General best practice for TikTok Shop ads: the Seller Centre dashboard shows your ad performance in one clean view with real-time "
       "metrics on spend, impressions, clicks, conversions, ROAS and sales tied to your shop products. On the left you'll see the Promotions "
       "tab. Check GMV Max weekly and keep 20% of budget for testing. Keep your offer simple and test one change at a time. "
       "Write hooks that name the problem in the first line. [S1]\n\n_From your playbook: Closing call; Train your team_")


def test_n01_platform_not_covered_is_short_and_invents_nothing():
    a = coach.honest_not_covered(N01, "TikTok Shop")
    assert a.startswith("The programme doesn't cover TikTok Shop")
    low = a.lower()
    for bad in ("dashboard", "seller centre", "roas", "gmv", "promotions", "on the left", "20%", "[s1]", "playbook", "closing call"):
        assert bad not in low, bad
    assert coach.NOT_COVERED_REDIRECT in a
    assert len(a.split()) < 110
    assert coach.honest_not_covered(a, "TikTok Shop") == a   # idempotent


def test_platform_answer_with_nothing_general_left_is_the_honest_line_and_redirect():
    a = coach.honest_not_covered("The TikTok Shop dashboard lists GMV, orders and affiliates at a glance.", "TikTok Shop")
    assert coach.NOT_COVERED_BP not in a
    assert a == coach.NOT_COVERED_LINE.format(what="TikTok Shop") + "\n\n" + coach.NOT_COVERED_REDIRECT


def test_generic_not_covered_keeps_general_advice():
    a = coach.honest_not_covered("Keep your offer to one clear promise and one price.", None)
    assert coach.NOT_COVERED_BP in a and "one clear promise" in a


def test_passing_mention_does_not_count_as_covering_the_platform():
    once = [{"quote": "Help centre topics: Account Review, TikTok Shop, Lead Generation, Collection Ads."}]
    twice = [{"quote": "TikTok Shop ads: link the TikTok Shop catalogue before launch."}]
    assert coach.not_covered_platform("How do I run TikTok Shop ads?", once, min_hits=2) == "TikTok Shop"
    assert coach.not_covered_platform("How do I run TikTok Shop ads?", twice, min_hits=2) is None
    assert coach.not_covered_platform("How do I run TikTok Shop ads?", once) is None   # default rule unchanged for cited passages


# ---- v12 / v19 / v21: visual-notes-only fallback ----------------------------------------------------------------------------
class _Chunk:
    def __init__(self, doc, path, text):
        self.doc_id, self.path, self.text, self.title, self.quality = doc, path, text, "High-ticket ads method", "ok"


class _Ix:
    def __init__(self, chunks): self.chunks = chunks
    def search(self, q, k=8, doc_ids=None, **kw):
        return [{"score": 10 - i, "coverage": 1.0, "chunk": c} for i, c in enumerate(self.chunks) if not doc_ids or c.doc_id in doc_ids][:k]


def test_fallback_finds_the_deck_note_and_respects_platform_and_relevance(monkeypatch):
    monkeypatch.setattr(vk, "showable", lambda w, root=None: 3)
    deck = _Chunk("d1", "kb/ads_library/mff/visual_deck1.txt", "Mini webinar deck. First slide: high-ticket offer name and bullets only, laid out clean.")
    junk = _Chunk("d2", "kb/ads_library/m48/visual_junk1.txt", "Talking head in an office with a mug.")
    tts = _Chunk("d3", "kb/ads_library/m48/visual_tts1.txt", "TikTok Ads Manager dashboard: Promotions tab and spend column.")
    lesson = _Chunk("d4", "course/transcripts/x.txt", "Offer deck first slide talk.")
    ix = _Ix([junk, deck, tts, lesson])
    vk._VIS_DOCS.clear()
    h = vk.fallback_visual_hit(ix, "How is an offer deck's first slide laid out?")
    assert h is not None and h["chunk"] is deck
    vk._VIS_DOCS.clear()
    assert vk.fallback_visual_hit(ix, "What does the TikTok Shop seller dashboard look like?") is None   # mismatch: no TikTok Shop in any note
    vk._VIS_DOCS.clear()
    assert vk.fallback_visual_hit(ix, "What colour is the sky on Mars?") is None
    monkeypatch.setattr(vk, "showable", lambda w, root=None: 0)
    vk._VIS_DOCS.clear()
    assert vk.fallback_visual_hit(ix, "How is an offer deck's first slide laid out?") is None   # no showable still -> nothing


# ---- A15 ---------------------------------------------------------------------------------------------------------------------
STORY = "Story sequence\n\nPart 1: Open on the problem.\nPart 4: The ask.\n\nIt's saved in your deliverables if you want to edit it later."


def test_cut_short_drops_every_saved_claim_and_is_detected():
    t, miss = C.honest(STORY)
    assert miss == ["Part 2", "Part 3"]
    assert "saved" not in t.lower() and C.CUT_MARK in t
    assert C.is_cut(STORY) and C.is_cut(t)
    assert not C.is_cut("Part 1: a.\nPart 2: b.\nPart 3: c.")


def test_complete_output_keeps_its_true_saved_line():
    ok = "Part 1: a.\nPart 2: b.\n\nIt's saved in your deliverables if you want to edit it later."
    t, miss = C.honest(ok)
    assert miss == [] and "saved in your deliverables" in t


def test_cut_short_turn_is_charged_half(monkeypatch):
    from operator_ai import credits
    got = {}
    monkeypatch.setattr(credits, "cost", lambda kind, qty=1: qty / 100.0)
    monkeypatch.setattr(credits, "debit", lambda kind, qty=1, detail="": got.update(qty=qty, detail=detail) or qty / 100.0)
    monkeypatch.setattr(usage, "answer_cap", lambda: 10_000)
    box = {"tokens": 2800, "calls": 1, "ref": "r1", "credits": 0, "what": "coach", "label": None, "cap": None, "closed": False, "cut_short": True}
    assert usage.settle_now(box) == 14.0
    assert got["qty"] == 1400 and "cut short: half price" in got["detail"]
    box2 = {**box, "closed": False, "cut_short": False}
    assert usage.settle_now(box2) == 28.0
