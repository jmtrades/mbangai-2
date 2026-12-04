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

# 4 Dec 2026 (Junior t913s5736): the founder approved ONE first-person landing line word for word. It may live only in
# lib/brand.ts as FOUNDER_HERO.intro, and only with exactly this wording; anything else naming him still fails.
FOUNDER_INTRO = '  intro: "I\'m Jo\u00ebl Mbang. We did over $30 million in webinar sales, and we have seven offers that scaled past a million dollars a month.",'

def _founder_hero(p, line):
    return p.relative_to(ROOT).as_posix() == "web/src/lib/brand.ts" and line.rstrip() == FOUNDER_INTRO

def test_founder_exception_is_exactly_one_line():
    hits = [l for l in (ROOT / "web/src/lib/brand.ts").read_text(encoding="utf-8").splitlines() if FIRST.search(l) and not ALLOWED.search(l)]
    assert hits == [FOUNDER_INTRO]

def test_no_hardcoded_first_name_in_ui_copy_or_pitch():
    bad = []
    for pat in SCAN:
        for p in ROOT.glob(pat):
            if not p.is_file() or p.suffix in (".png", ".jpg", ".svg", ".ico"): continue
            for i, line in enumerate(p.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                if FIRST.search(line) and not ALLOWED.search(line) and p.name != "name_scrub.py" and not _founder_hero(p, line): bad.append(f"{p.relative_to(ROOT)}:{i}: {line.strip()[:100]}")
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
