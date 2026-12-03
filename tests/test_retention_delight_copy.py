"""Small, low-risk retention copy: first-win path, helpful empty states, visible loading, try-again on errors."""
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web" / "src"
read = lambda p: (WEB / p).read_text(encoding="utf-8")


def test_empty_states_offer_a_one_click_start():
    empty = read("components/ui.tsx")
    assert "action?: React.ReactNode" in empty
    assert "Try again" in empty and "onRetry" in empty
    assert "Loading your dashboard…" in empty
    d = read("views/Deliverables.tsx")
    assert "Get a first win in 10 minutes" in d and "Loading your work…" in d and "onRetry={load}" in d
    c = read("views/Credits.tsx")
    assert "see what your credits bought" in c and "Ask the coach now" in c
    s = read("views/Start.tsx")
    assert "First win in 10 minutes" in s and "Ask the coach now" in s
    a = read("App.tsx")
    assert 'work: ["deliverables"' in a
