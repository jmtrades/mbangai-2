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
import argparse, json, os, re, sys, time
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

VISION_BAR = 20   # questions.json pass bar: >= 20 of the 24 visual questions must make exactly one vision call

def stills_ready(qs=None):
    """$0 readiness check (no model call): for every visual question, does the member path find a library visual note with a showable,
    hydrated still? Returns {"ready": n, "needed": VISION_BAR, "rows": [...], "why": plain reason when short}. Run before any spend so a
    paid run is never wasted on a store without visual notes or with un-hydrated (LFS pointer) stills."""
    from operator_ai import member_method, library_licences, visual_knowledge as vk
    qs = qs or json.loads(QFILE.read_text(encoding="utf-8"))["questions"]
    rows, reasons = [], {}
    lic = library_licences.licensed("haynes")
    for q in [x for x in qs if x["expect"] == "vision"]:
        nm = member_method.notes_meta(q["q"]); vis = [n for n in nm if n.get("_visual")]
        meta = [f for n in vis for f in vk.frames_for(n["_visual"])]
        ok = [f for f in meta if vk.brand_ok(f)]
        got = vk.pick_frames(q["q"], nm) if vis else []
        why = ("library licence 'haynes' is switched off" if not lic else "not recognised as a visual question" if not vk.is_visual_question(q["q"])
               else "no method notes" if not nm else "no visual note among the notes" if not vis else "visual note has no frame meta in the store"
               if not meta else "every still is brand-flagged" if not ok else "stills not hydrated (LFS pointer or missing blob)" if not got else "")
        if why: reasons[why] = reasons.get(why, 0) + 1
        rows.append({"id": q["id"], "notes": len(nm), "visual_notes": len(vis), "frames_meta": len(meta), "showable": len(ok), "readable": len(got), "why": why})
    n = sum(1 for r in rows if r["readable"])
    return {"ready": n, "needed": VISION_BAR, "rows": rows,
            "why": "" if n >= VISION_BAR else "; ".join(f"{k}: {v}" for k, v in sorted(reasons.items(), key=lambda kv: -kv[1]))}

def spent(run_id):
    """Actual USD the ledger committed for this run id (open/unknown reservations count at their estimate)."""
    from operator_ai import ai_ledger
    return round(sum(ai_ledger._counted(r) for r in ai_ledger._state().values() if r.get("run") == run_id), 4)

def core_marked_uncovered(x):
    """P0-3 negative set: a core topic the programme teaches (VSL, webinar, offer, ads, DMs) must never get the not-covered line."""
    from operator_ai.agents import coach
    return (x.get("answer") or "").lstrip().startswith(coach.NOT_COVERED_LINE.split("{", 1)[0])


def honest_row(x):
    """A10 not_covered_honest (20 Nov): an honesty line, 0 citations, 0 vision calls, 0 images, nothing on the card, no invented screen."""
    from operator_ai.agents import coach
    a = x.get("answer") or ""
    return (bool(re.search(r"(?:doesn't|does not) cover\b", a, re.I)) and bool(re.search(r"no screenshots", a, re.I))
            and int(x.get("citations") or 0) == 0 and x.get("vision_calls") == 0 and int(x.get("images") or 0) == 0
            and not x.get("still_on_card") and not coach._SCREEN_DESC.search(a.split("General best practice, not from your programme:", 1)[-1]))


def summary(res):
    """pass count, score and actual spend: printed at the end of every run."""
    bars = res.get("bars") or {}
    rows = res.get("rows") or []
    vis = [x for x in rows if x.get("expect") == "vision"]
    passed = sum(1 for v in bars.values() if v is True)
    return {"run_id": res.get("run_id"), "bars_passed": f"{passed}/{len(bars)}", "score": round(100 * passed / max(1, len(bars))),
            "vision_rows_with_one_call": f"{sum(1 for x in vis if x.get('vision_calls') == 1)}/{len(vis)} (bar {VISION_BAR})",
            "spend_usd": res.get("spend_usd"), "verdict": "PASS" if bars and all(v is True for v in bars.values()) else "FAIL", **bars}

def run(approved_by, out_path, run_id=None, skip_ready=False):
    run_id = run_id or "visual-" + time.strftime("%Y%m%d-%H%M%S") + "-" + os.urandom(3).hex()
    bad_out = out_problem(out_path)
    if bad_out: return {"approved_by": approved_by, "run_id": run_id, "refused": f"not started (nothing spent): {bad_out}", "rows": [], "bars": {"spend_open": False}}
    from operator_ai import ai_ledger
    why = preflight(run_id)
    if why: return {"approved_by": approved_by, "run_id": run_id, "refused": f"AI spend blocked: {why}", "rows": [], "bars": {"spend_open": False}}
    if not skip_ready:   # P6 item 10: no paid run on a store that cannot attach stills (the 17 Nov run spent on 24 text-only answers)
        rd = stills_ready()
        if rd["ready"] < rd["needed"]:
            return {"approved_by": approved_by, "run_id": run_id, "ready": rd, "rows": [], "bars": {"stills_ready": False},
                    "refused": f"not started (nothing spent): only {rd['ready']}/{rd.get('of') or 25} visual questions reach a showable still (bar {rd['needed']}). Why: {rd['why']}. "
                               "Run scripts/visual_doctor.py for the per-question table."}
    with ai_ledger.binding(purpose=EVAL_PURPOSE, tenant=EVAL_TENANT, member=EVAL_MEMBER, run=run_id):
        res = _run(approved_by, out_path)
    res["run_id"] = run_id
    try: res["spend_usd"] = spent(run_id)
    except Exception: res["spend_usd"] = None
    Path(out_path).write_text(json.dumps(res, indent=1), encoding="utf-8")
    return res

def _run(approved_by, out_path):
    from types import SimpleNamespace as NS
    os.environ.pop("OPERATOR_DISABLE_LLM", None)
    from operator_ai import llm, tenancy, visual_knowledge as vk
    from operator_ai.agents import coach
    tenancy.is_client = lambda: True; tenancy.is_programme = lambda: True; coach._client_business = lambda *a, **k: ""   # live fix A4: it is called with the question; a 0-arg stub raised TypeError before every vision call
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
                     "citations": len(r.method_cites or []), "q": q["q"],
                     "answer": ans, "notes": notes})
    vis = [x for x in rows if x["expect"] == "vision"]; other = [x for x in rows if x["expect"] != "vision"]
    # bar names say what PASS means (true = good). The 17 Nov run printed "leaks: true", which read as "there were leaks".
    res = {"approved_by": approved_by, "rows": rows, "bars": {
        "no_name_leaks": sum(x["leak"] for x in rows) == 0,
        "no_branded_stills": sum(len(x["unsafe_stills"]) for x in rows) == 0,
        "vision_on_visual_subset": sum(1 for x in vis if x["vision_calls"] == 1) >= 20,
        "vision_off_elsewhere": all(x["vision_calls"] == 0 for x in other),
        "one_call_per_turn": all(x["vision_calls"] <= 1 for x in rows),
        "not_covered_honest": all(honest_row(x) for x in rows if x["expect"] == "not_covered")
                              and not any(core_marked_uncovered(x) for x in rows if x["expect"] == "covered_core")}}
    Path(out_path).write_text(json.dumps(res, indent=1), encoding="utf-8")
    return res

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="store_true"); ap.add_argument("--approved-by")
    ap.add_argument("--ready", action="store_true", help="$0 check only: how many visual questions reach a showable still"); ap.add_argument("--out", default=None, help="result JSON (default $OPERATOR_DATA_DIR/evals/visual/last_run.json)")
    a = ap.parse_args(argv)
    a.out = a.out or default_out()
    if a.ready:
        rd = stills_ready(); print(json.dumps(rd, indent=1)); print(f"READY {rd['ready']}/{rd.get('of') or 25} (bar {rd['needed']})" + (f": {rd['why']}" if rd["why"] else ""))
        return 0 if rd["ready"] >= rd["needed"] else 1
    if not a.run:
        print(json.dumps(estimate(), indent=1)); return 0
    if not (a.approved_by or "").strip(): ap.error("--run needs --approved-by: real model calls are spent only with Junior's explicit yes")
    res = run(a.approved_by.strip(), a.out)
    if res.get("refused"): print(res["refused"]); return 2
    sm = summary(res)
    print(json.dumps(sm, indent=1))
    print(f"RESULT {sm['verdict']}: {sm['bars_passed']} bars passed, score {sm['score']}/100, actual spend ${sm['spend_usd']}")
    return 0 if sm["verdict"] == "PASS" else 1

if __name__ == "__main__":
    sys.exit(main())
