"""Identity (FINAL_SUMMARY.md Q5): the owner's name is configurable (settings.owner_display_name). No first name of anyone on
the programme team is hard-coded in the UI, the product copy or the pitch. The only allowed mentions are the scrub/guardrail
patterns that REMOVE such names, comments that explain them, and the portal URL in the corpus registry."""
import re
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
FIRST = re.compile(r"\b(?:david|dani[eë]l|jo[eë]l|juel|zach(?:ary)?|zaka)\b", re.I)
ALLOWED = re.compile(r"re\.compile|RegExp|\(\?:|\\b|^\s*(?:#|//|\*)|mykajabi\.com|\"\"\"|Bylines use", re.I)
SCAN = ["web/src/**/*.ts", "web/src/**/*.tsx", "web/index.html", "web/public/*", "operator_ai/**/*.py",
        "pitch/*.md", "pitch/*.html", "pitch/build/*.py", "docs/PITCH.md", "docs/LOOM_SCRIPT.md", "README.md"]

def test_no_hardcoded_first_name_in_ui_copy_or_pitch():
    bad = []
    for pat in SCAN:
        for p in ROOT.glob(pat):
            if not p.is_file() or p.suffix in (".png", ".jpg", ".svg", ".ico"): continue
            for i, line in enumerate(p.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                if FIRST.search(line) and not ALLOWED.search(line) and p.name != "name_scrub.py": bad.append(f"{p.relative_to(ROOT)}:{i}: {line.strip()[:100]}")
    assert not bad, "\n".join(bad)

def test_owner_display_name_is_configurable():
    from operator_ai import console, db
    db.init()
    before = console.personality()["owner_display_name"]
    try:
        assert console.set_personality({"owner_display_name": "Test Owner"}, "test")["owner_display_name"] == "Test Owner"
        assert console.owner_name() == "Test Owner"
        assert console.set_personality({"owner_display_name": ""}, "test")["owner_display_name"] == "MBang"   # brand default, never a first name
    finally:
        console.set_personality({"owner_display_name": before}, "test")
    assert not FIRST.search(console.PERSONALITY_DEFAULTS["owner_display_name"] + " " + console.PERSONALITY_DEFAULTS["assistant_name"])
