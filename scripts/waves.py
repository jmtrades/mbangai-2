#!/usr/bin/env python3
"""launch48: waitlist wave plan for the 700-person launch. DRY RUN BY DEFAULT: prints the plan and changes nothing.
Each wave gets its OWN community code whose max_uses = the wave size, so a forwarded link can never admit more than that wave.
  python scripts/waves.py                       # print the plan
  python scripts/waves.py --create 1 --ok-from-junior --data-dir /path/to/data   # create the wave-1 code (owner's explicit OK only)
The new code is written to <data-dir>/wave_codes/wave<N>.txt (mode 600), never printed. Nothing is emailed or sent: Junior shares the link himself."""
import argparse, os, sys
WAVES = [  # (wave, size, days valid, gate to open the next wave)
    (1, 50,  7, "pilot: 48h with no isolation/secret incident, p95 chat < 20s, AI spend/active member/day within estimate, support load OK"),
    (2, 150, 7, "24h stable: no 5xx bursts, memory headroom > 2GB, global cap < 60% of the day"),
    (3, 250, 14, "24h stable at 200 members, cost per active member within 1.5x estimate"),
    (4, 250, 14, "remaining waitlist (total 700)"),
]
def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--create", type=int); ap.add_argument("--ok-from-junior", action="store_true"); ap.add_argument("--data-dir")
    a = ap.parse_args()
    tot = 0
    for w, n, d, gate in WAVES:
        tot += n; print(f"wave {w}: {n:>3} members (cumulative {tot:>3}), code valid {d}d, max_uses={n}. Open next wave when: {gate}")
    if a.create is None: print("dry run: no code created"); return
    if not (a.ok_from_junior and a.data_dir): sys.exit("refusing: needs --ok-from-junior and an explicit --data-dir")
    os.environ["OPERATOR_DATA_DIR"] = a.data_dir
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from operator_ai import buyer
    w, n, d, _ = next(x for x in WAVES if x[0] == a.create)
    code = buyer.new_community_code(note=f"launch wave {w} ({n})", max_uses=n, days=d, by="waves.py")
    code = code.get("code") if isinstance(code, dict) else code
    out = os.path.join(a.data_dir, "wave_codes"); os.makedirs(out, mode=0o700, exist_ok=True)
    p = os.path.join(out, f"wave{w}.txt"); fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.write(fd, (str(code) + "\n").encode()); os.close(fd)
    print(f"wave {w} code created (max_uses={n}, {d}d) -> {p} (not printed)")
if __name__ == "__main__": main()
