"""Reusable scenario-eval harness (coach1). See /workspace/launch-e2e/EVALS.md.
core.py      generic runner (JSONL checkpoint + resume, low concurrency) and report
checks.py    deterministic checks shared by every area (names, impersonation, fabricated proof, quotes, refs, copying)
<area>/      scenarios.py (generator), tier_a.py / tier_b.py / tier_c.py (run_one + score per tier)"""

import os as _os
if _os.name == "nt" and not _os.environ.get("SYSTEMROOT"):
    # Windows: a harness started with a minimal POSIX-style env (PATH/HOME only, as tests/test_webinarrun_evals.py and run_eval.sh do)
    # has no SystemRoot, and Winsock cannot load its providers (WinError 10106 on the first socket/asyncio import). Restore it from
    # the OS before anything imports socket. No effect on Linux.
    try:
        import ctypes as _ct
        _b = _ct.create_unicode_buffer(260); _ct.windll.kernel32.GetSystemWindowsDirectoryW(_b, 260)
        if _b.value: _os.environ["SYSTEMROOT"] = _b.value
    except Exception: pass
