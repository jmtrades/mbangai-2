"""live_guard off the box: when OPERATOR_LIVE_ROOT is unset and /workspace/operator-ai/data does not exist, the checkout's default
data dir (where a server started without OPERATOR_DATA_DIR keeps its state) counts as live, so the guard engages on any host.
A process pointed at its own staging/test data dir is never affected."""
import os, sys
from pathlib import Path
import pytest
from operator_ai import config, live_guard as LG


@pytest.fixture
def off_box(tmp_path, monkeypatch):
    monkeypatch.delenv("OPERATOR_LIVE_ROOT", raising=False)
    monkeypatch.delenv("OPERATOR_LIVE_DATA_DIRS", raising=False)
    monkeypatch.setattr(LG, "_box_live_exists", lambda: False)        # deterministic on the box too
    monkeypatch.setattr(config, "ROOT", tmp_path / "checkout")         # the server's checkout; its data/ is the default DATA_DIR
    (tmp_path / "checkout" / "data").mkdir(parents=True)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "stage")        # this (test) process runs on its own data dir
    (tmp_path / "stage").mkdir()
    return tmp_path


def test_guard_engages_on_the_checkout_default_data_dir(off_box):
    live = off_box / "checkout" / "data"
    assert live.resolve() in LG.live_roots()
    assert LG.is_live_path(live / "ad_safety.json") and LG.is_live_path(live / "tenants" / "x" / "operator.db")
    assert LG.refuse_reason(live / "ad_safety.json", "ad_safety.json", via="owner_ui", need_owner_via=True)   # pytest: refused
    with pytest.raises(LG.LiveWriteRefused): LG.check(live / "operator.db", "spend_guard state")


def test_own_staging_dir_is_not_live_and_stays_writable(off_box):
    stage = off_box / "stage"
    assert not LG.is_live_path(stage / "ad_safety.json")
    assert LG.refuse_reason(stage / "ad_safety.json", "ad_safety.json", via=None, need_owner_via=True) is None
    assert LG.refuse_reason(stage / "operator.db", "spend_guard state") is None


def test_explicit_live_root_wins_and_no_fallback_is_added(off_box, monkeypatch):
    other = off_box / "elsewhere"; (other / "data").mkdir(parents=True)
    monkeypatch.setenv("OPERATOR_LIVE_ROOT", str(other))
    roots = LG.live_roots()
    assert (other / "data").resolve() in roots and (off_box / "checkout" / "data").resolve() not in roots
    assert LG.is_live_path(other / "data" / "ad_safety.json") and not LG.is_live_path(off_box / "checkout" / "data" / "ad_safety.json")


def test_box_root_stays_first_when_it_exists(off_box, monkeypatch):
    monkeypatch.setattr(LG, "_box_live_exists", lambda: True)
    roots = LG.live_roots()
    assert roots[0] == Path(LG.BOX_ROOT + "/data").resolve() and (off_box / "checkout" / "data").resolve() not in roots


def test_server_on_the_default_dir_outside_tests_may_write_its_own_live_state(off_box, monkeypatch):
    """The policy the fallback feeds: the live server (uvicorn on the default data dir) passes, a stray script does not."""
    live = off_box / "checkout" / "data"
    monkeypatch.setattr(config, "DATA_DIR", live)
    monkeypatch.setattr(LG, "test_reasons", lambda: [])
    monkeypatch.setattr(sys, "argv", [".venv/bin/uvicorn", "operator_ai.app:app", "--port", "8850"])
    assert LG.refuse_reason(live / "ad_safety.json", "k", via="owner_ui", need_owner_via=True) is None
    assert LG.refuse_reason(live / "operator.db", "spend_guard state") is None
    monkeypatch.setattr(sys, "argv", ["python", "some_script.py"])
    assert LG.refuse_reason(live / "ad_safety.json", "k", via="owner_ui", need_owner_via=True)
