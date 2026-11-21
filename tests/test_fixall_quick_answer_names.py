"""Fix-all 81b79317 P0-6: t_quick_answer read the undefined name `ans` (NameError for every member with saved business info, after the
answer had streamed) and agentpc/recipes.py used an undefined `x` in a comprehension filter. Both are fixed; a static check keeps the
whole class (F821 undefined name, F823 local used before assignment) out of operator_ai/ and scripts/."""
import os, shutil, subprocess, sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parent.parent


class FakeTurn:
    def __init__(self, user_text, answer):
        self.user_text, self.text, self._answer, self.emitted, self.said = user_text, "", answer, [], []
    def step(self, *a, **k): pass
    def say(self, x, **k): self.said.append(x); self.text += x
    def emit(self, ev): self.emitted.append(ev)
    def stream(self, system, user, prefix="", post=None, **k):
        x = post(self._answer) if post else self._answer
        self.text += x
        return x


def _setup(monkeypatch, answer, mem_block="SAVED BUSINESS INFO (the user told you this earlier): piano lessons for adults"):
    from operator_ai import agent_plus, agent, agent_memory, llm, tenancy
    ev = [{"ref": "S1", "title": "Pricing lesson", "quote": "price on the value of the outcome, not on your hours", "file": "x", "lines": "1-2"}]
    monkeypatch.setattr(tenancy, "is_client", lambda: False)
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(agent_plus, "retrieve", lambda q: ({"ev": ev, "covered": True}, False))
    monkeypatch.setattr(agent_memory, "block", lambda u, q: mem_block)
    monkeypatch.setattr(agent_memory, "relevant", lambda u, q, **k: [{"fact": "You teach piano to adults.", "clauses": ["You teach piano to adults."]}])
    monkeypatch.setattr(agent, "append_build_offer", lambda turn, q: None)
    monkeypatch.setattr(agent, "t_coach", lambda *a, **k: pytest.fail("quick answer fell back to the coach"))
    return agent_plus


def test_quick_answer_with_member_memory_raises_nothing_and_shows_the_memory_card(monkeypatch):
    ap = _setup(monkeypatch, "From your saved business info: price your adult piano course on the outcome, not your hours [S1].")
    turn = FakeTurn("How should I price my piano course?", "")
    turn._answer = "From your saved business info: price your adult piano course on the outcome, not your hours [S1]."
    out = ap.t_quick_answer(turn, "s1", {}, {"username": "member1"})
    assert out["answered"] is True and out["tool"] == "quick_answer"
    cards = [e for e in turn.emitted if e.get("kind") == "memory"]
    assert cards and cards[0]["items"] == ["You teach piano to adults."]


def test_quick_answer_with_memory_but_no_mention_has_no_memory_card(monkeypatch):
    ap = _setup(monkeypatch, "")
    turn = FakeTurn("How should I price my piano course?", "Price on the outcome, not your hours [S1].")
    out = ap.t_quick_answer(turn, "s1", {}, {"username": "member1"})
    assert out["answered"] is True and not [e for e in turn.emitted if e.get("kind") == "memory"]


def test_recipe_summary_points_filter_uses_the_scrubbed_value():
    src = (ROOT / "operator_ai" / "agentpc" / "recipes.py").read_text(encoding="utf-8")
    assert "if str(_scrub_inject(x) or \"\").strip()" not in src and "if str(s or \"\").strip())" in src


def _linter():
    """ruff (module or on PATH), else pyflakes; None when neither is installed (nothing is downloaded or installed here)."""
    try:
        if subprocess.run([sys.executable, "-m", "ruff", "--version"], capture_output=True, timeout=60).returncode == 0:
            return "ruff", [sys.executable, "-m", "ruff"]
    except Exception: pass
    exe = shutil.which("ruff")
    if exe: return "ruff", [exe]
    try:
        if subprocess.run([sys.executable, "-m", "pyflakes", "--version"], capture_output=True, timeout=60).returncode == 0:
            return "pyflakes", [sys.executable, "-m", "pyflakes"]
    except Exception: pass
    return None, None


def test_no_undefined_names_in_operator_ai_and_scripts():
    """F821 (undefined name) and F823 (local referenced before assignment) must be 0. F811 (redefinition) is reported, not enforced."""
    kind, cmd = _linter()
    if not kind: pytest.skip("neither ruff nor pyflakes is installed in this environment (pip install ruff to enable this check)")
    paths = [str(ROOT / "operator_ai"), str(ROOT / "scripts")]
    if kind == "ruff":
        p = subprocess.run(cmd + ["check", "--select", "F821,F823", "--no-cache", "--output-format", "concise", *paths], capture_output=True, text=True, timeout=600)
        hits = [ln for ln in p.stdout.splitlines() if " F821 " in ln or " F823 " in ln]
    else:
        p = subprocess.run(cmd + paths, capture_output=True, text=True, timeout=600)
        hits = [ln for ln in p.stdout.splitlines() if "undefined name" in ln or "referenced before assignment" in ln]
    hits = [h for h in hits if "__pycache__" not in h]
    assert not hits, "\n".join(hits[:40])
