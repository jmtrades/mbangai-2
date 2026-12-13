"""A page that never finishes loading ends the read with a clear message. The browser slot is released, so the next read can start."""
import pytest
from operator_ai import browse


class _Page:
    url = "https://example.com/"

    def set_default_timeout(self, *a, **k):
        return None

    def goto(self, *a, **k):
        raise TimeoutError("Timeout 25000ms exceeded")


class _Ctx:
    def route(self, *a, **k):
        return None

    def new_page(self):
        return _Page()


class _Browser:
    def new_context(self, **k):
        return _Ctx()

    def close(self):
        return None


class _PW:
    class chromium:
        @staticmethod
        def launch(**k):
            return _Browser()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_a_timed_out_page_is_a_clear_error_and_frees_the_slot(monkeypatch):
    monkeypatch.setattr(browse, "enabled", lambda: True)
    monkeypatch.setattr(browse, "check", lambda url: None)
    monkeypatch.setattr("operator_ai.usage.record", lambda *a, **k: None)
    monkeypatch.setattr("playwright.sync_api.sync_playwright", lambda: _PW())
    with pytest.raises(browse.BrowseError, match="took too long"):
        browse.read("https://example.com/", shots=False, charge=True)
    with pytest.raises(browse.BrowseError, match="took too long"):
        browse.read("https://example.com/again", shots=False, charge=True)
