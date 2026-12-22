"""Write the AI spend activation record (and a verified copy of the pricing table) on the server's data disk.

Run in the Render shell, AFTER `python -m operator_ai.ai_ledger init`:

    python scripts/ai_activate.py --approver "Junior" --price-verified-by "Ramsey" --cap 5

One-shot eval approval (17 Nov): binds the SHIPPED, owner-verified pricing table byte for byte (no re-verification), a hard
total, ONE run id and an expiry; app chat/stream/vision for members stay closed:

    python scripts/ai_activate.py --approver "Junior" --single-use --cap 0.80 --expires-hours 48 --purpose eval-visual

Then run the eval in the same shell with the two env vars it prints (the run binds itself: purpose eval-visual, member
eval-visual, one run id). After that run has spent anything, or after the expiry, or once $0.80 is counted, every further
call is refused until a new record is written.

It never spends, never calls xAI, never prints a key, and never edits the ledger. It writes two files under
$OPERATOR_DATA_DIR/ai_activation/ and prints the env vars to add in Render (the server only reads the record once those
are set). Then it dry-runs ai_ledger.activation() against the new files and prints ACTIVE or the reasons it is HELD.

Rules it keeps:
  * cap_usd <= the standing lifetime limit (OPERATOR_AI_STANDING_LIFETIME_USD, default 5.00). The $40 evaluation ceiling applies only when that variable is unset or lower; a higher value (or unlimited / none, or OPERATOR_AI_SPEND_CAP_DISABLED=1) is the activation ceiling;
  * one approval per app call purpose (chat, stream, vision, probe), primary model only, any tenant/member, each with
    max_total_usd = cap (the record's cap_usd still bounds the sum across all of them);
  * the pricing verification is the named person's attestation that the primary model's price matches docs.x.ai today;
  * the record binds the ledger on THIS disk (refuses if there is none) and the candidate commit (the deployed commit by
    default; --candidate LABEL binds a fixed label instead, which you must also set as OPERATOR_AI_CANDIDATE_COMMIT).
"""
import argparse, datetime as dt, hashlib, json, math, os, shutil, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from operator_ai import ai_ledger as L, config  # noqa: E402

def _activation_write_limit():
    """Dollars a new activation may name, or None when the owner turned the ceiling off.
    $5 unless OPERATOR_AI_STANDING_LIFETIME_USD raises it. The $40 evaluation ceiling applies only when that
    variable is unset or lower; it does not clamp a higher owner-configured value."""
    life = max(5.00, float(L.standing_max_total()))
    ceiling = L.activation_cap_ceiling()
    if ceiling is None:
        return None
    return min(float(ceiling), life)


MAX_CAP = _activation_write_limit()   # B1: $5 unless Junior's OPERATOR_AI_STANDING_LIFETIME_USD raises it
PURPOSES = ("chat", "stream", "vision", "probe")
EVAL_TENANT, EVAL_MEMBER = "owner", "eval-visual"   # evals/visual/run_visual_eval.py binds every call to these
PROBE_TOTAL = 0.01                                   # the 1-token key check the first call runs, inside the run total
EVAL_RUNNER = Path(__file__).resolve().parents[1] / "evals" / "visual" / "run_visual_eval.py"
# P9 #21: each eval binds its own member id and runner (eval-visual unchanged)
EVAL_RUNNERS = {"eval-visual": EVAL_RUNNER, "eval-personal": Path(__file__).resolve().parents[1] / "evals" / "personal" / "run_personal_eval.py"}
EVAL_MEMBERS = {"eval-visual": EVAL_MEMBER, "eval-personal": "eval-personal"}


def _backup(path: Path, stamp: str):
    if path.exists():
        b = path.with_name(f"{path.stem}.{stamp}.bak{path.suffix}")
        shutil.copy2(path, b)
        print(f"kept the previous {path.name} as {b.name}")


def single_use(a, lid, cand, out, now):
    """Write a single-use, expiring eval record bound to the shipped pricing table. Returns the exit code."""
    from operator_ai import ai_eval
    purpose = a.purpose.strip()
    if not purpose or purpose == "*" or purpose in PURPOSES: sys.exit("--purpose must name the eval (e.g. eval-visual), not an app purpose or '*'")
    if not (0 < a.expires_hours <= L.SINGLE_USE_MAX_HOURS): sys.exit(f"--expires-hours must be > 0 and <= {L.SINGLE_USE_MAX_HOURS}")
    if not (0 < a.per_call <= a.cap): sys.exit("--per-call must be > 0 and <= --cap")
    runner, member = EVAL_RUNNERS.get(purpose, EVAL_RUNNER), EVAL_MEMBERS.get(purpose, EVAL_MEMBER)
    if purpose in EVAL_RUNNERS and not runner.is_file():
        sys.exit(f"refused: {runner} is not in this image, so the eval cannot run; nothing written (deploy an image with evals/)")
    os.environ.pop("OPERATOR_AI_PRICING_FILE", None)          # judge the SHIPPED table, not an older copy on the disk
    models = list(dict.fromkeys([config.LLM_MODEL, os.environ.get("OPERATOR_VISION_MODEL", "").strip() or config.LLM_MODEL]))
    for mdl in models:
        pp = L.price_problem(mdl, "tokens")
        if pp: sys.exit(f"refused: {pp[1]} (the shipped {L.PRICING_FILE.name} must have this row owner-verified)")
    used = L._dsum(L._counted_d(r) for r in L._state().values())   # lifetime reserved+committed+unknown on this ledger
    cap_total = math.ceil((float(used) + a.cap) * 100 - 1e-9) / 100
    if MAX_CAP is not None and cap_total > MAX_CAP: sys.exit(f"refused: ledger already counts ${float(used):.4f}; +${a.cap:.2f} would pass the ${MAX_CAP:.2f} limit")
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    pfile, afile = out / "pricing.json", out / "activation.json"
    _backup(pfile, stamp); _backup(afile, stamp)
    pfile.write_bytes(L.PRICING_FILE.read_bytes())               # byte-for-byte copy: same sha256 as the shipped table
    psha = hashlib.sha256(pfile.read_bytes()).hexdigest()
    pricing = json.loads(pfile.read_text(encoding="utf-8"))
    rid = f"eval1-{stamp}"
    aps = []
    for mdl in models:
        aps.append({"id": f"{rid}-{purpose}-{mdl}", "tenant": EVAL_TENANT, "member": member, "purpose": purpose,
                    "provider": L.PROVIDER, "model": mdl, "max_cost_usd": round(a.per_call, 4), "max_total_usd": round(a.cap, 2)})
    aps.append({"id": f"{rid}-probe", "tenant": EVAL_TENANT, "member": member, "purpose": L.PROBE_PURPOSE, "provider": L.PROVIDER,
                "model": config.LLM_MODEL, "max_cost_usd": PROBE_TOTAL, "max_total_usd": PROBE_TOTAL})
    expires = now + dt.timedelta(hours=a.expires_hours)
    rec = {"approver": a.approver.strip(), "approved_at": now.isoformat(timespec="seconds"), "candidate_commit": cand,
           "model": config.LLM_MODEL, "provider": L.PROVIDER, "pricing_version": pricing.get("version"), "pricing_sha256": psha,
           "rubric_id": ai_eval.rubric_id(), "cap_usd": cap_total, "ledger_id": lid,
           "max_total_usd": round(a.cap, 2), "single_use_run": True, "expires_at": expires.isoformat(timespec="seconds"),
           "note": f"one-shot eval approval: purpose {purpose}, one run, ${a.cap:.2f} total, expires {expires.isoformat(timespec='seconds')}",
           "approvals": aps}
    afile.write_text(json.dumps(rec, indent=1), encoding="utf-8")
    os.environ["OPERATOR_AI_PRICING_FILE"] = str(pfile); os.environ["OPERATOR_AI_LEDGER_ACTIVATION"] = str(afile)
    act = L.activation()
    print(f"wrote {afile}\nwrote {pfile}  (pricing {pricing.get('version')}, sha256 {psha[:12]}..., byte copy of the shipped table)")
    print(f"ledger {lid}  run total ${a.cap:.2f} (hard)  per call ${a.per_call:.2f}  single use  expires {rec['expires_at']}  candidate {cand}")
    print(f"ledger cap_usd ${cap_total:.2f} = ${float(used):.4f} already counted + ${a.cap:.2f}; models {', '.join(models)}; purpose {purpose}")
    print("dry run:", act["state"], "" if act["state"] == "ACTIVE" else act["reasons"])
    print("\nRun the eval in THIS shell (no Render env change needed):")
    print(f"  OPERATOR_AI_LEDGER_ACTIVATION={afile} OPERATOR_AI_PRICING_FILE={pfile} {sys.executable} {runner} --run --approved-by \"{a.approver.strip()}\"")
    print("  (in the Render shell prefix both commands with: setpriv --reuid=10001 --regid=10001 --clear-groups, so the ledger files stay the app user's)")
    print("Spend closes by itself after that run (single use), at the expiry, or at the run total. Members' chat stays closed:")
    print(f"  the record only approves purpose {purpose!r} for member {member!r}. Do not push to master before the run: the")
    print("  record binds this deploy's commit.")
    return 0 if act["state"] == "ACTIVE" else 2


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--approver", required=True, help="who approved this spend (e.g. Junior)")
    ap.add_argument("--price-verified-by", default="", help="who checked the model price on docs.x.ai today (not with --single-use)")
    ap.add_argument("--cap", type=float, default=None, help="total USD cap for this activation (max: OPERATOR_AI_STANDING_LIFETIME_USD, default 5.00); with --single-use, the run total")
    ap.add_argument("--single-use", action="store_true", help="one eval run only, bound to the shipped verified pricing table")
    ap.add_argument("--expires-hours", type=float, default=48.0, help="with --single-use: hours until the record expires (max 48)")
    ap.add_argument("--purpose", default="eval-visual", help="with --single-use: the eval purpose the run binds (default eval-visual)")
    ap.add_argument("--per-call", type=float, default=0.25, help="max USD for one call")
    ap.add_argument("--candidate", default="", help="fixed candidate label (also set OPERATOR_AI_CANDIDATE_COMMIT to it)")
    ap.add_argument("--expect-ledger", default="", help="refuse unless the ledger id on disk is this one")
    ap.add_argument("--backup-model", default=os.environ.get("OPERATOR_LLM_BACKUP_MODEL", "grok-4.20-0309-reasoning"), help="same-provider backup model (\"\" for none)")
    a = ap.parse_args(argv)
    if a.cap is None:
        if a.single_use: sys.exit("--single-use needs an explicit --cap (the run total, e.g. 0.80)")
        a.cap = max(5.00, float(L.standing_max_total())) if MAX_CAP is None else MAX_CAP

    if MAX_CAP is None:
        if not (a.cap > 0): sys.exit("--cap must be > 0")
    elif not (0 < a.cap <= MAX_CAP): sys.exit(f"--cap must be > 0 and <= {MAX_CAP:.2f}")
    if not (0 < a.per_call <= a.cap): sys.exit("--per-call must be > 0 and <= --cap")
    lid = L._ledger_id_on_disk()
    if not lid: sys.exit("no spend ledger on this disk: run `python -m operator_ai.ai_ledger init` first")
    if a.expect_ledger and a.expect_ledger != lid: sys.exit(f"ledger on disk is {lid}, not {a.expect_ledger}")
    h = L.health()
    if not h["ok"]: sys.exit(f"ledger unhealthy: {h['reason']}")
    model = config.LLM_MODEL
    cand = a.candidate.strip() or L.current_candidate()
    if not cand: sys.exit("candidate commit unknown: pass --candidate LABEL (and set OPERATOR_AI_CANDIDATE_COMMIT to it)")

    out = Path(config.DATA_DIR) / "ai_activation"; out.mkdir(parents=True, exist_ok=True)
    if a.single_use:
        return single_use(a, lid, cand, out, dt.datetime.now(dt.timezone.utc).replace(microsecond=0))
    if not a.price_verified_by.strip(): sys.exit("--price-verified-by is required (unless --single-use)")
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")

    pricing = json.loads(L.PRICING_FILE.read_text(encoding="utf-8"))
    models = [model] + ([a.backup_model.strip()] if a.backup_model.strip() and a.backup_model.strip() != model else [])
    for mdl in models:
        r_ = (pricing.get("models") or {}).get(mdl)
        if not r_: sys.exit(f"model {mdl!r} is not in {L.PRICING_FILE.name}")
        v_ = dict(r_.get("verification") or {})
        v_.update({"verified": True, "verified_by": a.price_verified_by.strip(), "verified_at": now,
                   "source": v_.get("source") or "https://docs.x.ai/docs/models"})
        r_["verification"] = v_
    row = pricing["models"][model]; v = row["verification"]
    pfile = out / "pricing.json"
    pfile.write_text(json.dumps(pricing, indent=1, sort_keys=True), encoding="utf-8")
    psha = hashlib.sha256(pfile.read_bytes()).hexdigest()

    from operator_ai import ai_eval
    rec = {"approver": a.approver.strip(), "approved_at": now, "candidate_commit": cand, "model": model, "provider": L.PROVIDER,
           "pricing_version": pricing.get("version"), "pricing_sha256": psha, "rubric_id": ai_eval.rubric_id(), "cap_usd": round(a.cap, 2),
           "ledger_id": lid, "note": "launch v2: app AI answers on, total spend capped at cap_usd",
           "approvals": [{"id": f"launch-v2-{p}" + ("" if mdl == model else "-backup"), "tenant": "*", "member": "*", "purpose": p,
                          "provider": L.PROVIDER, "model": mdl, "max_cost_usd": round(a.per_call, 4), "max_total_usd": round(a.cap, 2)}
                         for mdl in models for p in (PURPOSES if mdl == model else ("chat", "stream"))]}
    afile = out / "activation.json"
    afile.write_text(json.dumps(rec, indent=1), encoding="utf-8")

    os.environ["OPERATOR_AI_PRICING_FILE"] = str(pfile); os.environ["OPERATOR_AI_LEDGER_ACTIVATION"] = str(afile)
    if a.candidate.strip(): os.environ["OPERATOR_AI_CANDIDATE_COMMIT"] = a.candidate.strip()
    act = L.activation()
    print(f"wrote {afile}\nwrote {pfile}  (price for {model}: ${row.get('prompt')}/1K in, ${row.get('completion')}/1K out; verified by {v['verified_by']})")
    print(f"ledger {lid}  cap ${rec['cap_usd']:.2f} (shared by all models)  per call ${a.per_call:.2f}  candidate {cand}  models {', '.join(models)}")
    print("dry run:", act["state"], "" if act["state"] == "ACTIVE" else act["reasons"])
    print("\nAdd these in Render > mbang-ai > Environment (then the service restarts on the same commit):")
    print(f"  OPERATOR_AI_LEDGER_ACTIVATION={afile}\n  OPERATOR_AI_PRICING_FILE={pfile}")
    if a.candidate.strip(): print(f"  OPERATOR_AI_CANDIDATE_COMMIT={a.candidate.strip()}")
    else: print("  (bound to this deploy's commit: the next push to master puts the ledger back to HELD until this is re-run)")
    print("Rollback at any time: set OPERATOR_DISABLE_LLM=1, or delete OPERATOR_AI_LEDGER_ACTIVATION.")
    return 0 if act["state"] == "ACTIVE" else 2


if __name__ == "__main__":
    sys.exit(main())
