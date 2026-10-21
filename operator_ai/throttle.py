"""Python side of scripts/throttle.sh: long loops (ingest items, podcast episodes) call wait() between items so they pause
while free memory is below ~2 GB or the 1-minute load is high (1.5 x CPUs). Never raises; returns seconds waited."""
import os, sys, time

MIN_FREE_MB = int(os.environ.get("THROTTLE_MIN_FREE_MB", "2048"))
MAX_LOAD = float(os.environ.get("THROTTLE_MAX_LOAD", str((os.cpu_count() or 4) * 1.5)))

def free_mb():
    try:
        for line in open("/proc/meminfo"):
            if line.startswith("MemAvailable:"): return int(line.split()[1]) // 1024
    except OSError: pass
    return 1 << 20

def load1():
    try: return os.getloadavg()[0]
    except OSError: return 0.0

def wait(max_s=0, step=30, log=sys.stderr):
    waited = 0
    while free_mb() < MIN_FREE_MB or load1() > MAX_LOAD:
        if waited % 300 == 0: print(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} throttle: waiting (free {free_mb()} MB, load {load1():.1f})", file=log, flush=True)
        if max_s and waited >= max_s: break
        time.sleep(step); waited += step
    return waited
