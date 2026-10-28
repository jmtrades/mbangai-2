"""One pass of the Mac-captions lane (operator_ai/youtube_mac.py). Never contacts YouTube.
After each new tar: promote a new KB snapshot (kb_build.py, under the shared KB lock, nice 15 + ionice idle) and refresh the
YouTube catalogue counts (yt_tally.py). A failed promote is retried on the next run.
Usage: PYTHONPATH=. .venv/bin/python scripts/kb_youtube_mac.py   (cron: scripts/kb_youtube_mac_cron.sh)"""
import os, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from operator_ai import config, youtube_mac as Y

def _nice(cmd):
    pre = ["nice", "-n", "15"] + (["ionice", "-c3"] if subprocess.run(["which", "ionice"], capture_output=True).returncode == 0 else [])
    return pre + cmd

def promote():
    if os.environ.get("KB_AUTO_PROMOTE", "1") != "1": Y.log("promote skipped (KB_AUTO_PROMOTE=0)"); return False
    lock = Path(config.DATA_DIR) / "kb_kajabi.lock"          # shared KB lock: never two promotes at once
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    with open(Path(config.DATA_DIR) / "logs" / "kb_youtube_mac.log", "a") as lg:
        r = subprocess.run(["flock", str(lock)] + _nice([sys.executable, str(ROOT / "scripts" / "kb_build.py"), "--with-third-party"]),
                           cwd=ROOT, env=env, stdout=lg, stderr=lg)
    if r.returncode == 0: Y.mark_promoted(); Y.log("promoted new snapshot")
    else: Y.log(f"promote failed rc={r.returncode}; retry next run")
    tally()
    return r.returncode == 0

def tally():
    subprocess.run(_nice([sys.executable, str(ROOT / "scripts" / "yt_tally.py")]), cwd=ROOT, env=dict(os.environ, PYTHONPATH=str(ROOT)),
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

if __name__ == "__main__":
    if Y.pending_promote(): promote()
    res = Y.run(after_each=lambda sha, r: promote())
    if not res: Y.log(f"no new tars ({len(Y.list_tars())} in the drop folder)")
