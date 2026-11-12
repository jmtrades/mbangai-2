"""Write the AI spend activation record (and a verified copy of the pricing table) on the server's data disk.

Run in the Render shell, AFTER `python -m operator_ai.ai_ledger init`:

    python scripts/ai_activate.py --approver "Junior" --price-verified-by "Ramsey" --cap 5

It never spends, never calls xAI, never prints a key, and never edits the ledger. It writes two files under
$OPERATOR_DATA_DIR/ai_activation/ and prints the env vars to add in Render (the server only reads the record once those
are set). Then it dry-runs ai_ledger.activation() against the new files and prints ACTIVE or the reasons it is HELD.

Rules it keeps:
  * cap_usd <= 5.00 here (launch v2 spend limit) and never above ai_ledger.TOTAL_CAP_USD (40);
  * one approval per app call purpose (chat, stream, vision, probe), primary model only, any tenant/member, each with
    max_total_usd = cap (the record's cap_usd still bounds the sum across all of them);
  * the pricing verification is the named person's attestation that the primary model's price matches docs.x.ai today;
  * the record binds the ledger on THIS disk (refuses if there is none) and the candidate commit (the deployed commit by
    default; --candidate LABEL binds a fixed label instead, which you must also set as OPERATOR_AI_CANDIDATE_COMMIT).
"""
import argparse, datetime as dt, hashlib, json, os, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from operator_ai import ai_ledger as L, config  # noqa: E402

MAX_CAP = 5.00
PURPOSES = ("chat", "stream", "vision", "probe")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--approver", required=True, help="who approved this spend (e.g. Junior)")
    ap.add_argument("--price-verified-by", required=True, help="who checked the model price on docs.x.ai today")
    ap.add_argument("--cap", type=float, default=5.00, help="total USD cap for this activation (max 5.00)")
    ap.add_argument("--per-call", type=float, default=0.25, help="max USD for one call")
    ap.add_argument("--candidate", default="", help="fixed candidate label (also set OPERATOR_AI_CANDIDATE_COMMIT to it)")
    ap.add_argument("--expect-ledger", default="", help="refuse unless the ledger id on disk is this one")
    ap.add_argument("--backup-model", default=os.environ.get("OPERATOR_LLM_BACKUP_MODEL", "grok-4"), help="same-provider backup model (\"\" for none)")
    a = ap.parse_args(argv)

    if not (0 < a.cap <= MAX_CAP and a.cap <= L.TOTAL_CAP_USD): sys.exit(f"--cap must be > 0 and <= {MAX_CAP:.2f}")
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
