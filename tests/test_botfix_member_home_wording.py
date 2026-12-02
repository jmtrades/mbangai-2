"""Member Home / coach card: no internal jargon ("course SOPs", "labelled demo mark", "Stock avatar") and the AI coach still says it is an AI."""
from pathlib import Path
W = Path(__file__).resolve().parents[1] / "web" / "src"

def test_no_jargon_on_member_home():
    t = (W / "views" / "Start.tsx").read_text(encoding="utf-8") + (W / "components" / "media.tsx").read_text(encoding="utf-8")
    for bad in ("course SOPs", "labelled demo mark", "Stock avatar", "Demo · AI", "Practice mode: nothing is sent. Anything addressed"):
        assert bad not in t, bad
    assert "not a real person" in t.lower() and ">AI</span>" in t and "waits for your approval" in t
