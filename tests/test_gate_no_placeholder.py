"""W1.8: the no-placeholder gate runs in the suite, and the gate itself is tested (a new marker fails it, a stale entry fails it,
an entry with no reason fails it)."""
import importlib.util, pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("gate_no_placeholder", ROOT / "scripts" / "gate_no_placeholder.py")
G = importlib.util.module_from_spec(spec); spec.loader.exec_module(G)


def test_the_repo_passes_the_gate():
    bad, stale = G.check()
    assert bad == [], "\n".join(f"{r}:{i} [{n}] {line[:120]}" for r, i, n, line in bad)
    assert stale == [], stale


def test_every_allow_entry_has_a_path_a_regex_and_a_reason():
    rows = G.load_allow()
    assert rows and all(p and why and len(why) > 10 for p, _rx, why, _raw in rows)
    assert all((ROOT / p).is_file() for p, _rx, _why, _raw in rows)


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    (tmp_path / "operator_ai").mkdir(); (tmp_path / "web" / "src").mkdir(parents=True); (tmp_path / "scripts").mkdir()
    monkeypatch.setattr(G, "ROOT", tmp_path); monkeypatch.setattr(G, "ALLOW", tmp_path / "scripts" / "allow.txt")
    return tmp_path


@pytest.mark.parametrize("line", ['x = "calendar (placeholder)"', "# Calendar PLACEHOLDER", "raise NotImplementedError", "# TODO later", "# FIXME",
                                  "t = 'lorem ipsum dolor'", "return 'fake success'", "say('Coming soon')", "# stubbed for now", "msg = 'not implemented yet'"])
def test_a_new_marker_fails_the_gate(sandbox, line):
    (sandbox / "operator_ai" / "m.py").write_text(line + "\n", encoding="utf-8")
    bad, stale = G.check()
    assert len(bad) >= 1 and bad[0][0] == "operator_ai/m.py" and stale == []
    assert G.main([]) == 1


def test_web_sources_are_scanned_and_content_slots_are_not_flagged(sandbox):
    (sandbox / "web" / "src" / "a.tsx").write_text("<p>Coming next</p>\n", encoding="utf-8")
    (sandbox / "operator_ai" / "ok.py").write_text('copy = "Hi [first name], [insert a real, verifiable result] by [real deadline]"\n', encoding="utf-8")
    bad, _ = G.check()
    assert [b[0] for b in bad] == ["web/src/a.tsx"]


def test_allow_list_needs_a_reason_and_stale_entries_fail(sandbox):
    (sandbox / "operator_ai" / "m.py").write_text("raise NotImplementedError\n", encoding="utf-8")
    G.ALLOW.write_text("operator_ai/m.py:NotImplementedError  # abstract base\n", encoding="utf-8")
    assert G.check() == ([], []) and G.main([]) == 0
    G.ALLOW.write_text("operator_ai/m.py:NotImplementedError\n", encoding="utf-8")
    with pytest.raises(ValueError): G.check()
    assert G.main([]) == 1
    G.ALLOW.write_text("operator_ai/m.py:NotImplementedError  # abstract base\noperator_ai/gone.py:TODO  # was a note\n", encoding="utf-8")
    bad, stale = G.check()
    assert bad == [] and len(stale) == 1 and G.main([]) == 1
