"""P9 #21: the live personalisation eval (3 contrasting DEMO members, 5 AI-written asset types each).

It switches the test workspace's business profile through members A, B and C (tests/fixtures/members3.json), writes 5 asset types
for each through the real member build path (mbang.ground -> mbang.write -> mbang.render: one model call per asset), scores them with
the SAME checks as the offline suite (evals/personal/checks.py), prints the pass count, score and actual spend, and restores the
original profile, even when a call fails.

  (default) / --estimate            print the plan and the cost estimate; makes NO model call
  --run --approved-by "<name>"      real model calls through the mandatory spend ledger (ai_ledger): needs the one-shot approval
                                    from `scripts/ai_activate.py --approver "Junior" --single-use --cap 0.80 --purpose eval-personal`
                                    (every call is bound to purpose eval-personal, member eval-personal and ONE run id; a second run is
                                    refused by the ledger). Refuses up front, at $0, when the ledger would block it.
Never run this without Junior's explicit yes."""
import argparse, json, os, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
FIXTURE = ROOT / "tests" / "fixtures" / "members3.json"
EVAL_PURPOSE, EVAL_TENANT, EVAL_MEMBER = "eval-personal", "owner", "eval-personal"   # = scripts/ai_activate.py --purpose eval-personal
CAP_USD = 0.80
ASSETS = [("hooks", "content", "Write 10 scroll-stopping hooks for my next ads"),
          ("webinar_plan", "webinar", "Plan my webinar: title, promise, three teaching points and the offer transition"),
          ("vsl_script", "vsl", "Write my VSL script"),
          ("call_script", "sales_call", "Write my sales call script with the objections my buyers raise"),
          ("offer_doc", "offer", "Write my offer document")]
MONEY = ("offer_doc",)
# Estimate inputs (stated, not measured): mbang.write prompt = skill prompt + member context + up to 8 sources
PROMPT_TOKENS, TYPICAL_COMPLETION, MAX_COMPLETION = 5000, 1400, 2600   # MAX = mbang.write max_tokens


def members():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))["members"]


def prices():
    p = json.loads((ROOT / "operator_ai" / "ai_pricing.json").read_text(encoding="utf-8"))
    from operator_ai import config
    row = p["models"].get(config.LLM_MODEL) or {}
    return config.LLM_MODEL, float(row.get("prompt", 0.00125)), float(row.get("completion", 0.0025)), bool((row.get("verification") or {}).get("verified"))


def estimate():
    model, pin, pout, verified = prices()
    calls = len(members()) * len(ASSETS)
    usd = lambda tout: PROMPT_TOKENS / 1000 * pin + tout / 1000 * pout
    typ, worst = calls * usd(TYPICAL_COMPLETION), calls * usd(MAX_COMPLETION)
    return {"plan": {"members": {k: m["label"] for k, m in members().items()}, "assets": [a for a, _, _ in ASSETS],
                     "calls": calls, "path": "mbang.ground -> mbang.write (one model call) -> mbang.render, as the member build path",
                     "checks": "evals/personal/checks.py (the offline suite's assertions)",
                     "restores": "the test workspace profile is saved first and restored at the end, even on failure"},
            "model": model, "pricing_verified": verified, "usd_per_1k_prompt": pin, "usd_per_1k_completion": pout,
            "total_usd": {"typical": round(typ, 2), "worst_case": round(worst, 2)}, "cap_usd": CAP_USD,
            "within_cap": worst <= CAP_USD}


def preflight(run_id):
    from operator_ai import ai_ledger
    return ai_ledger.block_reason(purpose=EVAL_PURPOSE, tenant=EVAL_TENANT, member=EVAL_MEMBER, run=run_id)


def spent(run_id):
    from operator_ai import ai_ledger
    return round(sum(ai_ledger._counted(r) for r in ai_ledger._state().values() if r.get("run") == run_id), 4)


def _write_one(skill_key, request, username):
    from operator_ai import mbang
    skill = next(s for s in mbang.SKILLS if s["key"] == skill_key)
    ctx = mbang._context(username)
    ev = mbang.ground(skill, request, ctx)
    out, ai = mbang.write(skill, request, ev, ctx)
    return mbang.render(skill, out, ev, ai) if isinstance(out, dict) else str(out or ""), ai


def _run(username="eval-personal"):
    from operator_ai import workers
    from evals.personal import checks as K
    M = members()
    saved = workers.get_profile(username)["data"]
    texts, errors = {a: {} for a, _, _ in ASSETS}, []
    try:
        for k, m in M.items():
            workers.put_profile(username, dict(m["profile"]), "eval-personal", demo=True)
            for asset, skill, req in ASSETS:
                try:
                    md, ai = _write_one(skill, req, username)
                    texts[asset][k] = md if ai else ""
                    if not ai: errors.append(f"{asset}/{k}: the model did not write it (fallback), so it is not scored as AI")
                except Exception as e:
                    texts[asset][k] = ""; errors.append(f"{asset}/{k}: {type(e).__name__}")
    finally:
        workers.put_profile(username, saved or {}, "eval-personal restore", demo=True)
    rows = []
    for asset, _, _ in ASSETS:
        got = {k: v for k, v in texts[asset].items() if v}
        fails = K.check(asset, got, M, money_assets=MONEY) if len(got) == len(M) else [f"{asset}: only {len(got)}/{len(M)} written"]
        rows.append({"asset": asset, "pass": not fails, "fails": fails})
    return {"rows": rows, "errors": errors, "texts": texts}


def run(approved_by, out_path, run_id=None):
    run_id = run_id or "personal-" + time.strftime("%Y%m%d-%H%M%S") + "-" + os.urandom(3).hex()
    est = estimate()
    if not est["within_cap"]: return {"run_id": run_id, "refused": f"not started (nothing spent): worst case ${est['total_usd']['worst_case']} is over the ${CAP_USD} cap"}
    why = preflight(run_id)
    if why: return {"run_id": run_id, "refused": f"AI spend blocked: {why}"}
    from operator_ai import ai_ledger
    os.environ.pop("OPERATOR_DISABLE_LLM", None)
    with ai_ledger.binding(purpose=EVAL_PURPOSE, tenant=EVAL_TENANT, member=EVAL_MEMBER, run=run_id):
        res = _run()
    res.update(approved_by=approved_by, run_id=run_id)
    try: res["spend_usd"] = spent(run_id)
    except Exception: res["spend_usd"] = None
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text(json.dumps(res, indent=1), encoding="utf-8")
    return res


def summary(res):
    rows = res.get("rows") or []; passed = sum(r["pass"] for r in rows)
    return {"run_id": res.get("run_id"), "passed": f"{passed}/{len(rows)}", "score": round(100 * passed / max(1, len(rows))),
            "spend_usd": res.get("spend_usd"), "verdict": "PASS" if rows and passed == len(rows) else "FAIL",
            "failing": {r["asset"]: r["fails"][:3] for r in rows if not r["pass"]}, "errors": res.get("errors")}


def default_out():
    from operator_ai import config
    return str(Path(config.DATA_DIR) / "evals" / "personal" / "last_run.json")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="store_true"); ap.add_argument("--estimate", action="store_true")
    ap.add_argument("--approved-by"); ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    if not a.run:
        print(json.dumps(estimate(), indent=1)); return 0
    if not (a.approved_by or "").strip(): ap.error("--run needs --approved-by: real model calls are spent only with Junior's explicit yes")
    res = run(a.approved_by.strip(), a.out or default_out())
    if res.get("refused"): print(res["refused"]); return 2
    sm = summary(res); print(json.dumps(sm, indent=1))
    print(f"RESULT {sm['verdict']}: {sm['passed']} asset types passed, score {sm['score']}/100, actual spend ${sm['spend_usd']}")
    return 0 if sm["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
