"""Automatic competitor-page retrieval: plain fetch first, browser fallback for thin or JavaScript pages, clean skip on bot walls."""
from operator_ai import browser_service as bs


def test_plain_page_with_enough_text_does_not_open_the_browser(monkeypatch):
    html = "Pricing for coaching programmes. " * 20
    monkeypatch.setattr(bs, "fetch", lambda *a, **k: {"url": "https://rival.example/", "final_url": "https://rival.example/",
                                                     "status": 200, "title": "Rival Coaching", "text": html, "meta": {}, "links": [], "wall": None})
    monkeypatch.setattr(bs, "read_page", lambda *a, **k: (_ for _ in ()).throw(AssertionError("browser should not run")))
    out = bs.fetch_readable("https://rival.example/")
    assert out["via"] == "plain" and "Pricing for coaching" in out["text"]


def test_javascript_shell_falls_back_to_the_browser(monkeypatch):
    monkeypatch.setattr(bs, "fetch", lambda *a, **k: {"url": "https://spa.example/", "final_url": "https://spa.example/",
                                                     "status": 200, "title": "App", "text": "You need to enable JavaScript",
                                                     "meta": {}, "links": [], "wall": None})
    monkeypatch.setattr(bs, "read_page", lambda *a, **k: {"url": "https://spa.example/", "final_url": "https://spa.example/",
                                                         "status": 200, "title": "Rival SPA", "text": "Book a call for the 12-week programme. " * 12,
                                                         "meta": {}, "links": [], "wall": None})
    out = bs.fetch_readable("https://spa.example/")
    assert out["via"] == "browser" and "12-week programme" in out["text"]


def test_bot_check_is_reported_and_never_retried_in_the_browser(monkeypatch):
    monkeypatch.setattr(bs, "fetch", lambda *a, **k: {"url": "https://walled.example/", "final_url": "https://walled.example/",
                                                     "status": 200, "title": "Just a moment...", "text": "Checking your browser before accessing",
                                                     "meta": {}, "links": [], "wall": "bot_check"})
    monkeypatch.setattr(bs, "read_page", lambda *a, **k: (_ for _ in ()).throw(AssertionError("bot checks are never bypassed")))
    out = bs.fetch_readable("https://walled.example/")
    assert out["wall"] == "bot_check" and out["via"] == "plain"


def test_busy_browser_keeps_the_plain_read(monkeypatch):
    monkeypatch.setattr(bs, "fetch", lambda *a, **k: {"url": "https://thin.example/", "final_url": "https://thin.example/",
                                                     "status": 200, "title": "Thin", "text": "short", "meta": {}, "links": [], "wall": None})
    def busy(*a, **k):
        raise bs.BrowseError("All browsers are busy right now. Try again in a minute.", "busy")
    monkeypatch.setattr(bs, "read_page", busy)
    out = bs.fetch_readable("https://thin.example/")
    assert out["via"] == "plain" and out["fallback"] == "busy" and out["text"] == "short"


def test_private_addresses_are_still_refused():
    import pytest
    with pytest.raises(bs.BrowseError):
        bs.fetch_readable("http://127.0.0.1/")
