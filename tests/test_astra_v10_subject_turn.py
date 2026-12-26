from tests.opus_v8_kit import model_off, signed_up, tools_run, turn  # noqa: F401
from tests.test_astra_v10_contracts import footprint


def test_subject_turn(signed_up, monkeypatch):
    model_off(monkeypatch)
    start = footprint("member")
    _, msg = turn(signed_up, "Write 3 email subject lines for my DEMO launch")
    lines = msg["text"].strip().splitlines()
    assert len(lines) == 3 and all("DEMO launch" in s for s in lines)
    assert not {"build", "site_build"}.intersection(tools_run(msg))
    assert footprint("member") == start
