"""fix7: a not-connected service says what to do once; the raw 'needs Your X account' fix tag is never tacked on the end."""
from operator_ai import exec_hub
from operator_ai.areas import calendly  # noqa: F401  (registers the area)

def test_setup_needed_message_reads_once():
    e = exec_hub.SetupNeeded("calendly").public()
    assert e["kind"] == "setup" and "connect Calendly" in e["message"]
    said = f"{e.get('message', 'It stopped.')} {'' if e.get('kind') == 'setup' else e.get('fix', '')}".strip()
    assert "needs Your" not in said and said.count("Calendly account") == 1

def test_no_raw_fix_suffix_left_in_area_sayers():
    import pathlib, re
    root = pathlib.Path(exec_hub.__file__).parent
    for f in [root / "areas" / "calendly.py", root / "areas" / "tiktok_ads.py", root / "agent_exec.py", root / "exec_hub.py", root / "meta_ads.py"]:
        src = f.read_text()
        assert not re.search(r"\{e\.get\('message'[^}]*\)\} \{e\.get\('fix', ''\)\}", src), f

def test_tiktok_needs_fix_reply_is_gated_and_has_next_step():
    import pathlib
    src = (pathlib.Path(exec_hub.__file__).parent / "areas" / "tiktok_ads.py").read_text()
    assert "Nothing was launched or charged yet" in src and "approval queue" in src

def test_calendly_not_connected_is_a_blocked_step_not_a_failure():
    import pathlib
    src = (pathlib.Path(exec_hub.__file__).parent / "areas" / "calendly.py").read_text()
    assert '"Calendly needs connecting" if _setup' in src and '"blocked" if _setup' in src
