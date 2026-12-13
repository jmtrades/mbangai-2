"""K-1: one Connections page, reachable from #/connectors, #/connections, #/integrations, pinned in the sidebar; K-2/K-4/K-7 UI wiring."""
import re
from pathlib import Path
W = Path(__file__).resolve().parents[1] / "web" / "src"

def test_connections_screen_and_aliases():
    app = (W / "App.tsx").read_text(encoding="utf-8")
    assert re.search(r'key: "connections", label: "Connections", feature: "settings"', app)
    for h in ("connectors", "connect", "integrations"):
        assert re.search(rf'\b{h}: \["connections"', app), h

def test_sidebar_pins_connections():
    sh = (W / "components" / "shell.tsx").read_text(encoding="utf-8")
    pinned = sh.split("const PINNED = [", 1)[-1].split("]", 1)[0]
    assert '"connections"' in pinned and "PINNED.includes(s.key)" in sh

def test_card_uses_server_badge_and_always_relists():
    c = (W / "components" / "connections.tsx").read_text(encoding="utf-8")
    assert "Key saved, not tested" not in c and "r.badge" in c and 'finally { setBusy(""); onDone(); }' in c
    assert "c.title || c.label" in c and "groups" in c and "display_label" in c
