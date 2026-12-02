"""B-03 (MASTER_LAUNCH_PROMPT_20261202): the CI workflow must report every test file, and must not need the network inside the tests.

Run 46940549988 (2 Dec 2026): every pytest shard failed in ~2 minutes having run only a handful of files. Two causes:
  1. GitHub runs `run:` scripts with `bash -e`; `timeout ... pytest ...; rc=$?` ended the shard at its first failing file.
  2. the app's warm thread downloaded the local search model from huggingface.co during the tests (not cached on a fresh runner),
     and the net-block hook in tests/conftest.py failed the file at teardown.
"""
import re
from pathlib import Path

WF = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "tests.yml"


def _step(text, name):
    i = text.index(f"- name: {name}")
    j = text.find("\n      - ", i + 1)
    return text[i:j if j > 0 else len(text)]


def test_b03_shard_loop_survives_a_failing_file_under_bash_e():
    step = _step(WF.read_text(encoding="utf-8"), "pytest (one file per process, 300 s cap per file)")
    run = step[step.index("run: |"):]
    assert "|| rc=$?" in run, "the pytest call must be `... || rc=$?` so bash -e does not end the shard"
    assert not re.search(r'"\$f" > one\.txt 2>&1; rc=\$\?', run), "a plain `; rc=$?` after the pytest call ends the shard under bash -e"
    assert re.search(r"rc=0\s*\n\s*timeout 300 python -m pytest", run), "rc must be reset for every file"


def test_b03_search_model_is_fetched_and_cached_before_the_tests():
    text = WF.read_text(encoding="utf-8")
    pytest_job = text[text.index("  pytest:"):text.index("\n  web:")]
    cache = _step(pytest_job, "Cache the local search model")
    assert "actions/cache@" in cache and "path: data/models" in cache and "bge-small-en-v1.5" in cache
    fetch = _step(pytest_job, "Fetch the local search model (no-op when cached)")
    assert "embeddings" in fetch and "e.model()" in fetch
    assert pytest_job.index("Fetch the local search model") < pytest_job.index("pytest (one file per process")
    from operator_ai import embeddings
    assert embeddings.MODEL == "BAAI/bge-small-en-v1.5", "cache key names the model: change both together"
