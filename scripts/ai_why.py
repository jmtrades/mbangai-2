"""Read-only: why didn't the chat/coach call the AI? Run in the Render shell (the app's Python):

    /app/.venv/bin/python scripts/ai_why.py [--who "Owner (DEMO)"] [--runs 3]

For every database (owner, pitch DEMO, each tenant) it prints: the AI budget there (None counts as 0), the accounts whose display name
matches --who and how many live sessions each has, and the latest coach/agent runs with how they were answered (AI or rules-only,
and the reason the run recorded). Then the spend ledger: activation state, money reserved/committed and how many reservations exist.
It changes nothing and prints no keys, passwords or session tokens."""
import argparse, json, os, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def _dbs():
    from operator_ai import db
    out = [("owner (real)", Path(db.DB))]
    if db.split(): out.append(("pitch DEMO", Path(db.DEMO_DB)))
    try:
        from operator_ai import tenancy
        for t in tenancy.all_tenants():
            p = tenancy.db_path(t)
            if not any(p == q for _, q in out): out.append((f"tenant {t['id']} ({t['kind']}{', legacy' if t.get('legacy') else ''})", p))
    except Exception as e:
        print("tenants: unreadable:", type(e).__name__, e)
    return out


def _q(sql, args=()):
    from operator_ai import db
    try: return db.q(sql, args)
    except Exception: return []


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--who", default="Owner (DEMO)"); ap.add_argument("--runs", type=int, default=3)
    a = ap.parse_args(argv)
    from operator_ai import db, settings, llm
    print(f"process: OPERATOR_ENV={os.environ.get('OPERATOR_ENV') or '-'}  key set={bool(os.environ.get('XAI_API_KEY'))}  model={__import__('operator_ai.config', fromlist=['x']).LLM_MODEL}")
    for label, p in _dbs():
        if not p.exists(): print(f"\n== {label}: {p} (missing)"); continue
        with db.use(p):
            try: raw = settings.get("ai_token_budget")
            except Exception as e: raw = f"<{type(e).__name__}>"
            on = isinstance(raw, int) and raw > 0
            print(f"\n== {label}: {p}\n   ai_token_budget = {raw!r}  -> {'AI on here' if on else 'AI OFF here (None/0 = no budget)'}"
                  + ("" if on else f"; demo pass applies: {db.is_demo_db()}"))
            if label.startswith("tenant "):   # member attachment: programme lessons are used (and cited by name) only for a programme member with AI on
                tid = label.split()[1]
                try:
                    from operator_ai import tenancy, corpus
                    sg = tenancy.reg_exec("SELECT username, via, code_hint FROM signups WHERE tid=?", (tid,)) or []
                    mark = tenancy.programme_mark(tid)
                    prog = tenancy._effective_programme(tenancy.get(tid))   # the same check the coach uses: the owner's mark first, then the sign-up path
                    docs = len(corpus.tenant_documents(tid))
                    print(f"   joined via: {', '.join(sorted({str(s.get('via')) for s in sg})) or 'no signup row (made by a script/owner)'}"
                          f"; owner mark: {'none' if mark is None else ('on' if mark else 'off')} -> programme member: {prog}; own docs: {docs}")
                    print("   coach for this member: " + ("programme lessons applied and cited by name" if prog and on else
                          "programme member but AI OFF here: rules-only answers from own docs, no programme lessons" if prog else
                          "neutral (invite/buyer) workspace: own docs only, programme lessons never cited (by design)"))
                except Exception as e:
                    print("   attachment: unreadable:", type(e).__name__)
            for u in _q("SELECT id, username, role, display, demo FROM users WHERE display LIKE ? OR username LIKE ?", (f"%{a.who}%", f"%{a.who.split()[0].lower()}%")):
                n = _q("SELECT COUNT(*) n FROM sessions WHERE user_id=?", (u["id"],))
                print(f"   account: {u['username']} role={u['role']} display={u['display']!r} demo={u['demo']} sessions={n[0]['n'] if n else '?'}")
            for r in _q("SELECT id, agent, title, status, input, trace, llm, started FROM runs WHERE agent IN ('coach','agent','quick_answer') ORDER BY id DESC LIMIT ?", (a.runs,)):
                inp = json.loads(r["input"] or "{}"); tr = json.loads(r["trace"] or "{}") or {}
                notes = [str(n)[:160] for n in (tr.get("notes") or [])][-4:]
                print(f"   run #{r['id']} {time.strftime('%d %b %H:%M', time.gmtime(r['started'] or 0))}Z {r['agent']} {r['status']} ai={inp.get('ai', 'normal')!r} llm={r['llm'] or '-'}")
                print(f"      {r['title'][:90]!r}")
                for n in notes: print(f"      note: {n}")
    print("\n== spend ledger")
    try:
        from operator_ai import ai_ledger
        s = ai_ledger.summary()
        res = ai_ledger._state() if s.get("health") in (None, "ok") or True else {}
        print(f"   activation={s['activation']} health={s['health']} cap=${s['cap_usd']} committed=${s['committed_usd']} reserved=${s['reserved_usd']} "
              f"unknown=${s['unknown_usd']} remaining=${s['remaining_usd']}")
        try:
            rows = list(res.values())
            print(f"   reservations ever: {len(rows)}; by state: " + json.dumps({k: sum(1 for r in rows if r['state'] == k) for k in sorted({r['state'] for r in rows})}))
            for r in sorted(rows, key=lambda r: r.get("t", 0) or 0)[-5:]:
                print(f"   last: purpose={r.get('purpose')} state={r['state']} model={r.get('model')} tenant={r.get('tenant')}")
        except Exception as e: print("   reservations: unreadable:", type(e).__name__)
        if s.get("activation_reasons"): print("   reasons:", "; ".join(s["activation_reasons"]))
    except Exception as e:
        print("   ledger unreadable:", type(e).__name__, str(e)[:200])
    print("   app-wide block reason now:", llm.spend_block_reason() or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
