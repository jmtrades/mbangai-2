#!/usr/bin/env python3
"""launch48: waitlist wave plan for the 700-person launch. DRY RUN BY DEFAULT: prints the plan and changes nothing.
Each wave gets its OWN community code whose max_uses = the wave size, so a forwarded link can never admit more than that wave.
  python scripts/waves.py                       # print the plan
  python scripts/waves.py --emails waitlist.txt --wave 1          # FINAL B2 dry run: WHO wave 1 would invite (nothing written or sent)
  python scripts/waves.py --emails waitlist.txt --wave 1 --approve --ok-from-junior --data-dir /data
        # records Junior's approval of exactly that list in <data-dir>/wave_codes/wave1_invitees.csv (mode 600). Still sends nothing.
  python scripts/waves.py --create 1 --ok-from-junior --data-dir /path/to/data   # create the wave-1 code (owner's explicit OK only)
The new code is written to <data-dir>/wave_codes/wave<N>.txt (mode 600), never printed. Nothing is emailed or sent by this script, ever:
Junior sends the invites himself from his own mailbox after he approves each wave.
Email list: one address per line (or a CSV whose first column is the address); blanks, duplicates, invalid addresses and people who
already have an account are left out and listed; waves take the list in order (wave 1 = the first 50 valid, wave 2 = the next 150...)."""
import argparse, csv, io, os, re, sys
WAVES = [  # (wave, size, days valid, gate to open the next wave)
    (1, 50,  7, "pilot: 48h with no isolation/secret incident, p95 chat < 20s, AI spend/active member/day within estimate, support load OK"),
    (2, 150, 7, "24h stable: no 5xx bursts, memory headroom > 2GB, global cap < 60% of the day"),
    (3, 250, 14, "24h stable at 200 members, cost per active member within 1.5x estimate"),
    (4, 250, 14, "remaining waitlist (total 700)"),
]
EMAIL = re.compile(r"^[A-Za-z0-9._%+'-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")

def read_emails(text):
    out = []
    for row in csv.reader(io.StringIO(text or "")):
        if row and row[0].strip() and not row[0].strip().startswith("#"): out.append(row[0].strip())
    return out

def plan_emails(emails, wave, already=()):
    """FINAL B2: {"wave", "invite": [...], "skipped": {reason: [...]}, "size", "offset"} for one wave. Pure: reads nothing, writes nothing."""
    have = {a.strip().lower() for a in already if a}
    seen, valid, skipped = set(), [], {"invalid": [], "duplicate": [], "already a member": []}
    for e in emails:
        k = e.strip().lower()
        if not EMAIL.match(k): skipped["invalid"].append(e); continue
        if k in seen: skipped["duplicate"].append(e); continue
        seen.add(k)
        if k in have: skipped["already a member"].append(e); continue
        valid.append(k)
    sizes = {w: n for w, n, _, _ in WAVES}
    if wave not in sizes: raise SystemExit(f"no wave {wave}; waves are {sorted(sizes)}")
    off = sum(n for w, n, _, _ in WAVES if w < wave)
    return {"wave": wave, "size": sizes[wave], "offset": off, "invite": valid[off:off + sizes[wave]], "skipped": skipped,
            "valid_total": len(valid)}

def _members():
    try:
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from operator_ai import tenancy
        return [r["username"] for r in (tenancy.reg_exec("SELECT username FROM signups", ()) or [])]
    except Exception:
        return []

def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--create", type=int); ap.add_argument("--ok-from-junior", action="store_true"); ap.add_argument("--data-dir")
    ap.add_argument("--emails"); ap.add_argument("--wave", type=int); ap.add_argument("--approve", action="store_true")
    a = ap.parse_args(argv)
    tot = 0
    for w, n, d, gate in WAVES:
        tot += n; print(f"wave {w}: {n:>3} members (cumulative {tot:>3}), code valid {d}d, max_uses={n}. Open next wave when: {gate}")
    if a.emails:
        if a.data_dir: os.environ["OPERATOR_DATA_DIR"] = a.data_dir
        p = plan_emails(read_emails(open(a.emails, encoding="utf-8-sig").read()), a.wave or 1, _members())
        print(f"\nwave {p['wave']}: would invite {len(p['invite'])} of {p['size']} (valid addresses on the list: {p['valid_total']}, this wave starts at #{p['offset'] + 1})")
        for e in p["invite"]: print("  " + e)
        for why, xs in p["skipped"].items():
            if xs: print(f"left out ({why}): {len(xs)}: " + ", ".join(xs[:20]) + (" ..." if len(xs) > 20 else ""))
        if not a.approve: print("dry run: nothing written, nothing sent"); return 0
        if not (a.ok_from_junior and a.data_dir): sys.exit("refusing: --approve needs --ok-from-junior and an explicit --data-dir")
        out = os.path.join(a.data_dir, "wave_codes"); os.makedirs(out, mode=0o700, exist_ok=True)
        f = os.path.join(out, f"wave{p['wave']}_invitees.csv"); fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        os.write(fd, ("email,wave\n" + "".join(f"{e},{p['wave']}\n" for e in p["invite"])).encode()); os.close(fd)
        print(f"wave {p['wave']} list approved by Junior -> {f}. Nothing was sent: send the invites yourself with the wave {p['wave']} link.")
        return 0
    if a.create is None: print("dry run: no code created"); return 0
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
    return 0
if __name__ == "__main__": sys.exit(main())
