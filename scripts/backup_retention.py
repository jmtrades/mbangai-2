#!/usr/bin/env python3
"""Backup retention (domains-v1, docs/DATA_LAYER.md). Grandfather-father-son over data_*.tgz in one backup dir:
  keep the newest 20 (≈40h of 2-hourly runs), plus the newest archive of each of the last 14 days, each of the last 8 ISO weeks
  and each of the last 12 months. Everything else is deleted. --dry-run prints the plan and deletes nothing.
Never deletes the newest archive, never touches anything that isn't data_*.tgz."""
import glob, os, sys, time
KEEP_N, DAYS, WEEKS, MONTHS = 20, 14, 8, 12

def plan(files, now=None):
    now = now or time.time()
    fs = sorted(files, key=os.path.getmtime, reverse=True); keep = set(fs[:KEEP_N])
    seen = {"d": set(), "w": set(), "m": set()}
    for f in fs:
        t = os.path.getmtime(f); lt = time.localtime(t); age = (now - t) / 86400
        for k, key, lim in (("d", time.strftime("%Y-%m-%d", lt), DAYS), ("w", time.strftime("%G-%V", lt), WEEKS * 7), ("m", time.strftime("%Y-%m", lt), MONTHS * 31)):
            if age <= lim and key not in seen[k]: seen[k].add(key); keep.add(f)
    if fs: keep.add(fs[0])
    return sorted(keep), [f for f in fs if f not in keep]

if __name__ == "__main__":
    bk = sys.argv[1]; dry = "--dry-run" in sys.argv
    keep, drop = plan(glob.glob(os.path.join(bk, "data_*.tgz")))
    for f in drop:
        print(("would delete " if dry else "delete ") + os.path.basename(f))
        if not dry: os.remove(f)
    print(f"retention: keep {len(keep)}, {'would delete' if dry else 'deleted'} {len(drop)}")
