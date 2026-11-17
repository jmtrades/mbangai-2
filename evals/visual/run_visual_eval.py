"""Visual coaching eval (CLAUDE_VISUAL_PROMPT (e)): 30 questions (evals/visual/questions.json, pass bars fixed before any run) through
the real member answer path (coach._best_practice as a programme member), with deterministic checks on top:
leaks of banned names, branded stills sent or shown, vision used on the visual subset only, one vision call per turn.
Citation accuracy / expected-lesson bars use the tier C judge on staging and are NOT measured here.

  --estimate                        print the cost estimate; makes NO model call (default)
  --run --approved-by "<name>"      real model calls through the mandatory spend ledger (ai_ledger): needs the ledger activated,
                                    verified pricing and the one-shot approval from `scripts/ai_activate.py --single-use` (every
                                    call is bound to purpose eval-visual, member eval-visual and ONE run id; a second run is
                                    refused by the ledger). Refuses up front, at $0, when the ledger would block it.
Never run this without Junior's explicit yes. Needs the real visual ingest promoted first (otherwise every question is text-only)."""
import argparse, json, os, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
QFILE = Path(__file__).with_name("questions.json")
EVAL_PURPOSE, EVAL_TENANT, EVAL_MEMBER = "eval-visual", "owner", "eval-visual"   # = scripts/ai_activate.py --single-use defaults

# Estimate inputs (stated, not measured): text prompt per answer call (persona + rules + up to 5 method notes + question)
TEXT_PROMPT_TOKENS = 3500
MAX_COMPLETION = 750            # coach._best_practice max_tokens
TYPICAL_COMPLETION = 450
IMAGES_PER_VISION = 4           # hard cap (llm.vision, visual_knowledge.MAX_IMAGES)

def prices():
    p = json.loads((ROOT / "operator_ai" / "ai_pricing.json").read_text(encoding="utf-8"))
    from operator_ai import config, ai_ledger
    m = os.environ.get("OPERATOR_VISION_MODEL", config.LLM_MODEL)
    row = p["models"].get(m) or {}
    return m, float(row.get("prompt", 0.00125)), float(row.get("completion", 0.0025)), ai_ledger.IMAGE_INPUT_TOKENS, bool((row.get("verification") or {}).get("verified"))

def estimate():
    qs = json.loads(QFILE.read_text(encoding="utf-8"))["questions"]
    n_vis = sum(1 for q in qs if q["expect"] == "vision"); n_txt = len(qs) - n_vis
    model, pin, pout, img_tok, verified = prices()   # USD per 1,000 tokens
    def usd(tin, tout): return tin / 1000 * pin + tout / 1000 * pout
    vis_typ = usd(TEXT_PROMPT_TOKENS + IMAGES_PER_VISION * img_tok, TYPICAL_COMPLETION)
    vis_max = usd(TEXT_PROMPT_TOKENS + IMAGES_PER_VISION * img_tok, MAX_COMPLETION)
    txt_typ = usd(TEXT_PROMPT_TOKENS, TYPICAL_COMPLETION); txt_max = usd(TEXT_PROMPT_TOKENS, MAX_COMPLETION)
    # worst case per question: the vision call, then up to 2 text retries (rule-break retry + hedge retry) in the same turn
    typ = n_vis * vis_typ + n_txt * txt_typ
    worst = n_vis * (vis_max + 2 * txt_max) + n_txt * 3 * txt_max
    return {"model": model, "pricing_verified": verified, "usd_per_1k_prompt": pin, "usd_per_1k_completion": pout,
            "image_tokens_assumed": img_tok, "questions": len(qs), "vision_questions": n_vis, "text_questions": n_txt,
            "per_vision_call_usd": {"typical": round(vis_typ, 4), "max": round(vis_max, 4)},
            "per_text_call_usd": {"typical": round(txt_typ, 4), "max": round(txt_max, 4)},
            "vision_tokens_per_call": {"prompt": TEXT_PROMPT_TOKENS + IMAGES_PER_VISION * img_tok, "completion_max": MAX_COMPLETION,
                                       "images": IMAGES_PER_VISION},
            "total_usd": {"typical": round(typ, 2), "worst_case": round(worst, 2)},
            "note": "image tokens use the spend ledger's worst-case allowance (ai_ledger.IMAGE_INPUT_TOKENS per image); the ledger "
                    "commits the provider's actual usage, so the real figure is at or below the worst case."}

def default_out():
    """The result file on the data disk: in the deployed image /app is root-owned and the app user cannot write there."""
    from operator_ai import config
    return str(Path(config.DATA_DIR) / "evals" / "visual" / "last_run.json")

def out_problem(out_path):
    """None when the result file can be written; else the plain reason. Checked BEFORE any spend."""
    p = Path(out_path)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        probe = p.with_name(p.name + ".writecheck"); probe.write_text("ok", encoding="utf-8"); probe.unlink()
    except OSError as e:
        return f"cannot write the result file {p} ({type(e).__name__}); pass --out to a writable path"
    return None

def preflight(run_id):
    """None when the spend ledger would let this run's first call reserve now; else the plain reason (nothing is spent)."""
    from operator_ai import ai_ledger
    return ai_ledger.block_reason(purpose=EVAL_PURPOSE, tenant=EVAL_TENANT, member=EVAL_MEMBER, run=run_id)

def run(approved_by, out_path, run_id=None):
    run_id = run_id or "visual-" + time.strftime("%Y%m%d-%H%M%S") + "-" + os.urandom(3).hex()
    bad_out = out_problem(out_path)
    if bad_out: return {"approved_by": approved_by, "run_id": run_id, "refused": f"not started (nothing spent): {bad_out}", "rows": [], "bars": {"spend_open": False}}
    from operator_ai import ai_ledger
    why = preflight(run_id)
    if why: return {"approved_by": approved_by, "run_id": run_id, "refused": f"AI spend blocked: {why}", "rows": [], "bars": {"spend_open": False}}
    with ai_ledger.binding(purpose=EVAL_PURPOSE, tenant=EVAL_TENANT, member=EVAL_MEMBER, run=run_id):
        res = _run(approved_by, out_path)
    res["run_id"] = run_id
    Path(out_path).write_text(json.dumps(res, indent=1), encoding="utf-8")
    return res

def _run(approved_by, out_path):
    from types import SimpleNamespace as NS
    os.environ.pop("OPERATOR_DISABLE_LLM", None)
    from operator_ai import llm, tenancy, visual_knowledge as vk
    from operator_ai.agents import coach
    tenancy.is_client = lambda: True; tenancy.is_programme = lambda: True; coach._client_business = lambda: ""
    calls = []
    real_vision = llm.vision
    def vision(system, prompt, images, **k):
        calls.append([__import__("hashlib").sha256(b).hexdigest() for b, _ in images]); return real_vision(system, prompt, images, **k)
    llm.vision = vision
    rows = []
    for q in json.loads(QFILE.read_text(encoding="utf-8"))["questions"]:
        calls.clear(); notes = []
        r = NS(note=notes.append, tool=lambda name, args, fn, **k: fn(), llm_used=[], method_cites=[])
        t0 = time.time()
        try: ans = coach._best_practice(q["q"], r) or ""
        except Exception as e: ans = ""; notes.append(f"error {type(e).__name__}")
        bad_still = [h for c in calls for h in c if not any(vk.brand_ok(f) for w in {x.get("wid") for x in getattr(r, "vision_frames", []) or []}
                                                          for f in vk.frames_for(w) if f.get("sha256") == h)]
        rows.append({"id": q["id"], "expect": q["expect"], "vision_calls": len(calls), "images": sum(len(c) for c in calls),
                     "leak": bool(coach._VIS_LEAK.search(ans)), "unsafe_stills": bad_still,
                     "still_on_card": any(c.get("still") for c in r.method_cites or []), "secs": round(time.time() - t0, 1),
                     "answer": ans, "notes": notes})
    vis = [x for x in rows if x["expect"] == "vision"]; other = [x for x in rows if x["expect"] != "vision"]
    res = {"approved_by": approved_by, "rows": rows, "bars": {
        "leaks": sum(x["leak"] for x in rows) == 0,
        "branded_still_sent_or_shown": sum(len(x["unsafe_stills"]) for x in rows) == 0,
        "vision_on_visual_subset": sum(1 for x in vis if x["vision_calls"] == 1) >= 20,
        "vision_off_elsewhere": all(x["vision_calls"] == 0 for x in other),
        "one_call_per_turn": all(x["vision_calls"] <= 1 for x in rows)}}
    Path(out_path).write_text(json.dumps(res, indent=1), encoding="utf-8")
    return res

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="store_true"); ap.add_argument("--approved-by"); ap.add_argument("--out", default=None, help="result JSON (default $OPERATOR_DATA_DIR/evals/visual/last_run.json)")
    a = ap.parse_args(argv)
    a.out = a.out or default_out()
    if not a.run:
        print(json.dumps(estimate(), indent=1)); return 0
    if not (a.approved_by or "").strip(): ap.error("--run needs --approved-by: real model calls are spent only with Junior's explicit yes")
    res = run(a.approved_by.strip(), a.out)
    if res.get("refused"): print(res["refused"]); return 2
    print(json.dumps({"run_id": res["run_id"], **res["bars"]}, indent=1)); return 0 if all(res["bars"].values()) else 1

if __name__ == "__main__":
    sys.exit(main())
