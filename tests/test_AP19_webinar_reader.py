"""CLAUDE_AUTOPILOT_TRAINING_d108d5db AP-19 (defect in the platform table): WebinarRuns.read called webinarrun.get(slug), which does
not exist (the module has load(slug) and stats(m)), so the webinar job always read nothing. It now reads each hosted webinar through
load + stats; a webinar that no longer exists is skipped, never invented."""
from fastapi import HTTPException

from operator_ai import operator_brain as B, webinarrun


def test_webinar_reader_uses_load_and_stats(monkeypatch):
    assert not hasattr(webinarrun, "get")
    metas = {"coach-webinar": {"slug": "coach-webinar", "kind": webinarrun.KIND, "copy": {"web": {"title": "How busy coaches book 5 calls"}}}}

    def _load(slug):
        if slug not in metas: raise HTTPException(404, "not found")
        return metas[slug]
    monkeypatch.setattr(webinarrun, "load", _load)
    monkeypatch.setattr(webinarrun, "stats", lambda m: {"registered": 40, "attended": 14, "show_rate": 35, "watched_replay": 6,
                                                         "offer_clicks": 5, "applied": 3, "booked": 2, "call_requests": 1})
    data = B.WebinarRuns(1, {"slugs": ["coach-webinar", "deleted-one"], "currency": "GBP"}).read(3)
    assert [v["id"] for v in data["variants"]] == ["coach-webinar"]
    v = data["variants"][0]
    assert v["name"] == "How busy coaches book 5 calls" and (v["regs"], v["attended"], v["booked"]) == (40, 14, 2)
    assert v["offer_clicks"] == 5 and v["applied"] == 3 and data["currency"] == "GBP" and data["warnings"] == []
