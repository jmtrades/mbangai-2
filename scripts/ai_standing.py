"""Standing member AI approval (P6 item 1): lets normal member usage (coach chat, streaming, vision, the key probe) spend, under
daily caps, without being tied to the deployed commit. Separate from scripts/ai_activate.py (evals and one-off approvals).

Run in the Render shell as the app user, AFTER Junior approves the budget:

    python scripts/ai_standing.py --approver "Junior" --daily 1.00 --tenant-daily 0.25 --per-call 0.10
    python scripts/ai_standing.py --approver "Junior" --off          # switch member AI spend off again (kept on disk, enabled=false)
    python scripts/ai_standing.py --status                          # show the state, write nothing
    python scripts/ai_standing.py --check                           # what the WEB process sees (paths, state, reasons), write nothing

Writes $OPERATOR_DATA_DIR/ai_activation/standing.json (previous copy kept as standing.<stamp>.bak.json). No Render env change,
no model call, never prints a key. Rules: binds this disk's ledger id and the shipped pricing table's sha256 (a price change needs
a re-run); daily caps can only be LOWER than config's ceilings (OPERATOR_AI_DAILY_CAP_USD default 1.00, OPERATOR_AI_TENANT_DAILY_CAP_USD
default 0.25); the lifetime total for this approval plus everything the ledger already counts may not pass $5.00 (the launch limit).
"""
import argparse, datetime as dt, json, math, os, shutil, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from operator_ai import ai_ledger as L, config  # noqa: E402

LAUNCH_LIMIT = L.standing_max_total()   # FINAL B1: $5.00 unless Junior set OPERATOR_AI_STANDING_LIFETIME_USD on Render


def _status():
    st = L.standing()
    print("standing member approval:", st["state"], "" if st["state"] == "ACTIVE" else st["reasons"])
    if st["state"] == "ACTIVE":
        c = st["caps"]
        print(f"  per call ${float(c['max_cost_usd']):.2f}  today ${float(c['daily_global_usd']):.2f} all members  "
              f"${float(c['daily_tenant_usd']):.2f} per workspace  total ${float(c['total_cap_usd']):.2f}")
    print("member chat right now:", L.block_reason(purpose="chat", tenant="probe-tenant", member="probe-member") or "allowed")
    return 0 if st["state"] == "ACTIVE" else 2


def _check():
    """A1 (20 Nov): the web process's view, with ITS env (OPERATOR_AI_PRICING_FILE / OPERATOR_AI_STANDING_FILE / OPERATOR_DATA_DIR are
    NOT popped here), so it agrees with the owner 'AI spend' card. Paths, states and reasons only: never a key or a secret."""
    p = L.owner_panel(); m, act = p["member"], p["activation"]
    print("data dir:        ", config.DATA_DIR)
    print("standing file:   ", m["standing_file"], "(exists)" if Path(m["standing_file"]).is_file() else "(missing)")
    print("pricing file:    ", m["pricing_file"], "(OPERATOR_AI_PRICING_FILE set)" if os.environ.get("OPERATOR_AI_PRICING_FILE", "").strip() else "(shipped table)")
    print("chat model:      ", config.LLM_MODEL, "| standing models:", ", ".join(m["models"]) or "none")
    print("member AI:       ", m["state"], ("; ".join(m["reasons"]) if m["reasons"] else ""))
    if m["state"] == "ACTIVE":
        print(f"  caps: ${m['daily_cap_usd']:.2f}/day all members, ${m['workspace_daily_cap_usd']:.2f} per workspace per day, ${m['per_call_max_usd']:.2f}/call; today ${m['today_usd'] or 0:.4f}")
    print("member chat now: ", m["chat"])
    print("activation:      ", act["state"], "-", act["message"] or "")
    print("budget:          ", p["state"], f"cap ${p['cap_usd']}" if p.get("cap_usd") is not None else "", f"spent ${p['spent_usd']}" if p.get("spent_usd") is not None else "")
    return 0 if m["chat"] == "allowed" else 2


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--approver", default="")
    ap.add_argument("--daily", type=float, default=1.00, help="USD per UTC day, all members together")
    ap.add_argument("--tenant-daily", type=float, default=0.25, help="USD per UTC day, per workspace")
    ap.add_argument("--per-call", type=float, default=0.10, help="USD max for one call")
    ap.add_argument("--total", type=float, default=None, help="lifetime USD for this approval (default: what is left of $5.00)")
    ap.add_argument("--off", action="store_true"); ap.add_argument("--status", action="store_true")
    ap.add_argument("--check", action="store_true", help="print what the WEB process sees (its env, paths, state, reasons); writes nothing")
    a = ap.parse_args(argv)
    if a.check: return _check()
    if a.status: return _status()
    if not a.approver.strip(): ap.error("--approver is required (who approved this budget)")
    out = L.standing_path(); out.parent.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc); stamp = now.strftime("%Y%m%dT%H%M%SZ")
    if out.exists():
        b = out.with_name(f"standing.{stamp}.bak.json"); shutil.copy2(out, b); print(f"kept the previous approval as {b.name}")
    if a.off:
        rec = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
        rec.update(enabled=False, switched_off_by=a.approver.strip(), switched_off_at=now.isoformat(timespec="seconds"))
        out.write_text(json.dumps(rec, indent=1), encoding="utf-8"); print(f"wrote {out}: member AI spend OFF"); return _status() and 0
    lid = L._ledger_id_on_disk()
    if lid is None: sys.exit("refused: no spend ledger on this disk (python -m operator_ai.ai_ledger init first)")
    ceil_d, ceil_t = float(L._cfg_usd("OPERATOR_AI_DAILY_CAP_USD", L.config_default("daily"))), float(L._cfg_usd("OPERATOR_AI_TENANT_DAILY_CAP_USD", L.config_default("tenant")))
    if not (0 < a.per_call <= a.tenant_daily <= a.daily): sys.exit("refused: need 0 < --per-call <= --tenant-daily <= --daily")
    if a.daily > ceil_d or a.tenant_daily > ceil_t:
        sys.exit(f"refused: config ceilings are ${ceil_d:.2f}/day and ${ceil_t:.2f} per workspace per day; ask for those to be raised first")
    used = float(L._dsum(L._counted_d(r) for r in L._state().values()))
    room = math.floor((LAUNCH_LIMIT - used) * 100 + 1e-9) / 100
    total = room if a.total is None else a.total
    if total <= 0 or total > room: sys.exit(f"refused: the ledger already counts ${used:.4f}; at most ${room:.2f} is left under the ${LAUNCH_LIMIT:.2f} limit")
    os.environ.pop("OPERATOR_AI_PRICING_FILE", None)
    models = list(dict.fromkeys([config.LLM_MODEL, os.environ.get("OPERATOR_VISION_MODEL", "").strip() or config.LLM_MODEL]))
    for m in models:
        pp = L.price_problem(m, "tokens")
        if pp: sys.exit(f"refused: {pp[1]}")
    rec = {"id": f"members-{stamp}", "approver": a.approver.strip(), "approved_at": now.isoformat(timespec="seconds"), "enabled": True,
           "ledger_id": lid, "pricing_sha256": L.pricing_sha256(), "pricing_prices_sha256": L.prices_fingerprint(),
           "pricing_version": L.pricing_version(), "models": models,
           "purposes": list(L.STANDING_PURPOSES), "max_cost_usd": round(a.per_call, 4), "daily_global_usd": round(a.daily, 2),
           "daily_tenant_usd": round(a.tenant_daily, 2), "total_cap_usd": round(total, 2),
           "note": "standing member AI approval; not bound to a commit; resets daily at 00:00 UTC"}
    out.write_text(json.dumps(rec, indent=1), encoding="utf-8")
    print(f"wrote {out}\nledger {lid}  models {', '.join(models)}  ledger already counts ${used:.4f}")
    return _status()


if __name__ == "__main__":
    sys.exit(main())
