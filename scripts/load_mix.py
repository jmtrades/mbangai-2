#!/usr/bin/env python3
"""The 700-member workload model. PLAN MODE by default; --run only does free read-only requests against a server on this machine.

scripts/load700.py measures read-only endpoints with no AI. This one states the whole mix the capacity plan has to survive: registered versus
active members, a burst, chat, AI turns, browser and desktop sessions, voice and video calls, websocket reconnects, flows, and what backpressure
must do. It computes what that demands, and lists what is paid. It never spends: AI, voice, video and browser steps aren't run by this script.
A funded run needs its own approval, and this script can't give that.

  python scripts/load_mix.py                         # prints the model
  python scripts/load_mix.py --members 700 --json
  python scripts/load_mix.py --run --base http://127.0.0.1:8850 --max-seconds 30
"""
from __future__ import annotations

import argparse, json, sys, time, urllib.error, urllib.request

DEFAULT = {"members": 700, "active_fraction": 0.25, "peak_concurrent_fraction": 0.08, "burst_multiplier": 3.0,
           "mix_per_active_member_per_hour": {"page_read": 60, "chat_turn_no_ai": 8, "ai_turn": 6, "browser_session": 0.3, "voice_call": 0.15, "video_call": 0.05, "websocket_reconnect": 2, "flow_event": 4},
           "minutes_each": {"browser_session": 12, "voice_call": 6, "video_call": 6},
           "unit_cost_usd": {"ai_turn": None, "voice_minute": None, "video_minute": None, "browser_minute": None},
           "abort": {"p95_ms": 2500, "error_rate": 0.02, "disk_free_mb": 2048, "max_seconds": 600}}
PAID = ("ai_turn", "voice_call", "video_call", "browser_session")


def model(cfg=None, members=None):
    c = json.loads(json.dumps(cfg or DEFAULT))
    if members: c["members"] = int(members)
    active = c["members"] * c["active_fraction"]; peak = max(1, round(c["members"] * c["peak_concurrent_fraction"])); burst = round(peak * c["burst_multiplier"])
    hourly = {k: round(active * v, 1) for k, v in c["mix_per_active_member_per_hour"].items()}
    conc = {k: round(hourly[k] * c["minutes_each"][k] / 60, 1) for k in c["minutes_each"]}
    per_s = {k: round(v / 3600, 3) for k, v in hourly.items()}
    return {"members_registered": c["members"], "members_active": round(active), "peak_concurrent": peak, "burst_concurrent": burst, "per_hour": hourly, "per_second": per_s,
            "concurrent_sessions": {"browser": conc["browser_session"], "voice": conc["voice_call"], "video": conc["video_call"]}, "websockets_open_at_peak": burst,
            "backpressure": {"ai": "queue with a visible wait, then a clear refusal; never an unmetered call", "browser": "per-host session cap; the next member waits and is told",
                             "voice_video": "per-host cap on calls; a busy call is refused before ringing", "flows": "paced by the worker lease; a backlog is reported in /ready"},
            "abort_when": c["abort"], "paid_steps": list(PAID), "paid_steps_in_a_free_run": 0, "unit_costs_known": all(v is not None for v in c["unit_cost_usd"].values()),
            "evidence": "MODEL ONLY: fractions are assumptions to be replaced with pilot data. No capacity number follows from this."}


def run_free(base, max_seconds, get=None):
    """Read-only requests against your own server, stopping at the first abort condition. Spends nothing."""
    get = get or (lambda u: urllib.request.urlopen(u, timeout=10).status)
    if not base.startswith(("http://127.0.0.1", "http://localhost")): raise SystemExit("refused: free runs only target a server on this machine")
    t0, n, bad, slow = time.monotonic(), 0, 0, []
    while time.monotonic() - t0 < max_seconds:
        s = time.monotonic()
        try: ok = get(base + "/api/health") < 500
        except (urllib.error.URLError, OSError): ok = False
        slow.append((time.monotonic() - s) * 1000); n += 1; bad += not ok
        if bad / n > DEFAULT["abort"]["error_rate"] and n >= 20: return {"aborted": "error rate", "requests": n, "errors": bad, "paid_steps_run": 0}
    slow.sort()
    return {"requests": n, "errors": bad, "p95_ms": round(slow[max(0, int(len(slow) * .95) - 1)], 1) if slow else None, "paid_steps_run": 0, "evidence": "read-only, one client: says nothing about the 700-member mix"}


def main(argv=None):
    a = argparse.ArgumentParser(); a.add_argument("--members", type=int); a.add_argument("--json", action="store_true"); a.add_argument("--run", action="store_true")
    a.add_argument("--base", default="http://127.0.0.1:8850"); a.add_argument("--max-seconds", type=int, default=30); o = a.parse_args(argv)
    out = run_free(o.base, min(o.max_seconds, DEFAULT["abort"]["max_seconds"])) if o.run else model(members=o.members)
    print(json.dumps(out, indent=None if o.json else 1)); return 0


if __name__ == "__main__": sys.exit(main())
