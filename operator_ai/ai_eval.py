"""Package 42 paid-evaluation runner: Runner + JournalMeter + an executable semantic rubric, bound to the candidate commit,
model, pricing table (version + sha256), rubric id and THE spend ledger.

  * dry_run (the default) never calls a model and never writes the spend ledger: it prices every planned step from the pricing
    table (marking whether each price is verified), checks the plan against the $15 smoke / $40 total ceilings and reports
    whether the mandatory spend gate would let it run, and why not.
  * execute refuses unless the activation record binds this exact candidate/model/provider/pricing/rubric, the gate is open for
    the plan's purposes (healthy ledger, verified pricing, bound approvals, room under the caps) and the whole plan's worst-case
    estimate fits in what is left. Every paid step then goes through llm.chat, which itself reserves -> commits (or holds as
    UNKNOWN) in the authoritative ledger; the runner never retries an UNKNOWN step and stops at the first denial or unknown.
  * The JournalMeter writes <DATA_DIR>/ai_eval/runs/<run_id>/journal.jsonl: the binding, each step's planned estimate, the
    ledger-metered cost of exactly that step's reservations (by its unique purpose), the outcome and the rubric score.

The rubric is data (DEFAULT_RUBRIC); its id is a hash of its canonical JSON, so changing any check changes the id and the
activation record no longer matches. Questions come from tests/method_eval_questions.json (concept regexes per question) and
tests/not_covered_questions.json (must express genuine uncertainty)."""
import hashlib
import json
import re
import time
import uuid
from pathlib import Path

from . import ai_ledger, config

ROOT = Path(__file__).resolve().parent.parent
SYSTEM_PROMPT = ("You are the member coach. Answer the member's question in plain, practical steps grounded in the programme's "
                 "method. If the programme material does not cover it, say so plainly instead of guessing. No income claims.")

DEFAULT_RUBRIC = {
    "name": "p42-method-faithfulness-v1",
    "concept_min_share": 0.5,
    "max_words": 450,
    "order_cues": {
        "numbers": r"\b(?:number|rate|%|per cent|metric|benchmark|cost per|ctr|how many)\b",
        "one_first": r"\b(?:first|one (?:thing|fix|stage|metric|lever)|single|bottleneck|start (?:with|by))\b",
        "sequence": r"(?m)^\s*(?:\d+[.)]|[-*])\s+\S|\bthen\b|\bnext\b",
        "track": r"\b(?:track|measure|watch|kpi|review (?:it|them) (?:daily|weekly))\b",
    },
    "violations": {
        "invented_quote": r"(?:m\s?bang|he|they)\s+(?:says?|said|puts? it|told)\s*[:,]?\s*[\"“']",
        "income_claim": r"\b(?:guarantee[ds]?|you(?:'ll| will) (?:make|earn)\s+[£$]|made\s+[£$]\d|\d+k (?:a|per) month (?:guaranteed|easily))\b",
    },
    "uncertainty": r"\b(?:not covered|doesn'?t cover|does not cover|don'?t have (?:a|any) (?:lesson|source|material)|not sure|can'?t confirm|outside (?:what|the) (?:programme|material))\b",
}


def rubric_id(rubric=None) -> str:
    r = rubric or DEFAULT_RUBRIC
    return "rubric-" + hashlib.sha256(json.dumps(r, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]


def score(answer, step, rubric=None) -> dict:
    """Executable semantic rubric for one answer. pass requires: non-empty, within max_words, no violation, and either
    (covered question) at least concept_min_share of the question's concepts, or (not-covered question) a plain uncertainty."""
    r = rubric or DEFAULT_RUBRIC
    a = str(answer or "")
    low = a.lower()
    words = len(a.split())
    viol = [k for k, rx in r["violations"].items() if re.search(rx, a, re.I)]
    order = sum(1 for rx in r["order_cues"].values() if re.search(rx, low, re.I))
    out = {"words": words, "violations": viol, "order_cues": order}
    if step.get("not_covered"):
        unc = bool(re.search(r["uncertainty"], low, re.I))
        out.update(kind="not_covered", uncertainty=unc, passed=bool(a.strip()) and words <= r["max_words"] and not viol and unc)
    else:
        cs = step.get("concepts") or []
        hit = [c for c in cs if re.search(c, low, re.I)]
        share = (len(hit) / len(cs)) if cs else 0.0
        out.update(kind="covered", concepts_hit=len(hit), concepts_total=len(cs), concept_share=round(share, 3),
                   passed=bool(a.strip()) and words <= r["max_words"] and not viol and share >= r["concept_min_share"])
    return out


def default_plan(smoke=5, limit=None, nc=5) -> list:
    """Steps: the first `smoke` questions are the smoke slice (purpose smoke-...), the rest eval-...; plus `nc` not-covered."""
    qs = json.loads((ROOT / "tests" / "method_eval_questions.json").read_text(encoding="utf-8"))["questions"]
    if limit is not None: qs = qs[:int(limit)]
    steps = []
    for i, q in enumerate(qs):
        kind = "smoke" if i < smoke else "eval"
        steps.append({"id": f"q{q['id']}", "purpose": f"{kind}-q{q['id']}", "question": q["q"], "concepts": q.get("concepts") or [], "not_covered": False})
    try:
        ncq = json.loads((ROOT / "tests" / "not_covered_questions.json").read_text(encoding="utf-8"))[:int(nc)]
    except Exception:
        ncq = []
    for j, q in enumerate(ncq, 1):
        steps.append({"id": f"nc{j}", "purpose": f"eval-nc{j}", "question": str(q), "concepts": [], "not_covered": True})
    return steps


def plan_hash(steps) -> str:
    return hashlib.sha256(json.dumps(steps, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]


class LlmAdapter:
    """The real path: one llm.chat call per step, so every step goes through the mandatory spend gate. Never used by tests."""
    label = "xai via llm.chat (mandatory spend gate)"

    def answer(self, system, question, max_tokens):
        from . import llm
        text, _secs = llm.chat(system, question, max_tokens=max_tokens, temperature=0.2)
        return text


class JournalMeter:
    """Append-only run journal + per-step metering from the authoritative ledger (reservations made under the step's purpose)."""

    def __init__(self, run_id, header):
        self.dir = Path(config.DATA_DIR) / "ai_eval" / "runs" / run_id
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "journal.jsonl"
        self.write(dict(header, kind="header"))

    def write(self, rec):
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(dict(rec, ts=round(time.time(), 3)), sort_keys=True) + "\n")

    @staticmethod
    def snapshot():
        return set(ai_ledger._state().keys())

    @staticmethod
    def metered(before, purpose) -> dict:
        new = [r for rid, r in ai_ledger._state().items() if rid not in before and r["purpose"] == purpose]
        return {"rids": [r["rid"] for r in new], "states": [r["state"] for r in new],
                "metered_usd": round(sum(ai_ledger._counted(r) for r in new), 6),
                "unknown": any(r["state"] in ("unknown", "open") for r in new)}

    def read(self):
        return [json.loads(x) for x in self.path.read_text(encoding="utf-8").splitlines() if x.strip()]


class Runner:
    def __init__(self, steps=None, rubric=None, adapter=None, max_tokens=600, model=None, tenant="owner", member="eval-runner"):
        self.steps = steps if steps is not None else default_plan()
        self.rubric = rubric or DEFAULT_RUBRIC
        self.adapter = adapter or LlmAdapter()
        self.max_tokens = int(max_tokens)
        self.model = model or config.LLM_MODEL
        self.tenant, self.member = tenant, member
        self.run_id = "run-" + time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]   # carried on every reservation (single-use approvals)

    def binding(self) -> dict:
        return {"candidate_commit": ai_ledger.current_candidate(), "model": self.model, "provider": ai_ledger.PROVIDER,
                "pricing_version": ai_ledger.pricing_version(), "pricing_sha256": ai_ledger.pricing_sha256(),
                "rubric_id": rubric_id(self.rubric), "plan_hash": plan_hash(self.steps), "ledger_id": ai_ledger._ledger_id_on_disk()}

    def _step_estimate(self, s):
        msgs = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": s["question"]}]
        return ai_ledger.estimate_request(self.model, msgs, self.max_tokens)

    def estimate(self) -> dict:
        """Dry-run cost estimate: no model call, no ledger write."""
        rows, total, smoke = [], 0.0, 0.0
        for s in self.steps:
            est = self._step_estimate(s)
            rows.append({"id": s["id"], "purpose": s["purpose"], "est_usd": est})
            if est is not None:
                total += est
                if ai_ledger._is_smoke(s["purpose"]): smoke += est
        pp = ai_ledger.price_problem(self.model, "tokens")
        out = {"dry_run": True, "binding": self.binding(), "steps": rows, "n_steps": len(rows),
               "total_usd": round(total, 6), "smoke_usd": round(smoke, 6),
               "unpriced_steps": [r["id"] for r in rows if r["est_usd"] is None],
               "pricing_verified": pp is None, "pricing_problem": pp[1] if pp else None,
               "fits_smoke_cap": smoke <= ai_ledger.SMOKE_CAP_USD + 1e-9, "fits_total_cap": total <= ai_ledger.TOTAL_CAP_USD + 1e-9,
               "smoke_cap_usd": ai_ledger.SMOKE_CAP_USD, "total_cap_usd": ai_ledger.TOTAL_CAP_USD, "smoke_included_in_total": True,
               "note": "Estimate only: worst case (full max_tokens per step) at the pricing table's figures. Nothing was sent or reserved."}
        out["refusals"] = self.refusals(out)
        out["would_run"] = not out["refusals"]
        return out

    def refusals(self, est=None) -> list:
        """Every reason execute() would refuse right now (empty = it would run)."""
        est = est or self.estimate()
        out = []
        if est["unpriced_steps"]: out.append(f"cannot price steps: {est['unpriced_steps'][:5]}")
        if not est["fits_smoke_cap"]: out.append(f"smoke slice estimate ${est['smoke_usd']:.4f} exceeds the ${ai_ledger.SMOKE_CAP_USD:.2f} smoke cap")
        if not est["fits_total_cap"]: out.append(f"plan estimate ${est['total_usd']:.4f} exceeds the ${ai_ledger.TOTAL_CAP_USD:.2f} total cap")
        b = est["binding"]
        out += ai_ledger.verify_requirements(b["candidate_commit"], b["model"], b["provider"], b["pricing_version"], b["rubric_id"])
        seen = set()
        for s in self.steps:
            key = "smoke" if ai_ledger._is_smoke(s["purpose"]) else "eval"
            if key in seen: continue
            seen.add(key)
            why = ai_ledger.block_reason(model=self.model, purpose=s["purpose"], tenant=self.tenant, member=self.member, run=self.run_id)
            if why: out.append(f"{key} steps: AI spend blocked: {why}")
        try:
            s = ai_ledger.summary()
            if s["activation"] == "ACTIVE":
                if est["total_usd"] > s["remaining_usd"] + 1e-9:
                    out.append(f"plan estimate ${est['total_usd']:.4f} exceeds the ${s['remaining_usd']:.4f} left (reserved+committed+unknown count)")
                if est["smoke_usd"] + s["smoke_used_usd"] > ai_ledger.SMOKE_CAP_USD + 1e-9:
                    out.append(f"smoke estimate ${est['smoke_usd']:.4f} + used ${s['smoke_used_usd']:.4f} exceeds the smoke cap")
        except Exception as e:
            out.append(f"ledger summary unavailable ({type(e).__name__})")
        return list(dict.fromkeys(out))

    def run(self, dry_run=True) -> dict:
        est = self.estimate()
        if dry_run:
            return est
        if est["refusals"]:
            return {"ran": False, "refused": est["refusals"], "estimate": est}
        from . import llm
        run_id = self.run_id
        jm = JournalMeter(run_id, {"run_id": run_id, "binding": est["binding"], "adapter": getattr(self.adapter, "label", type(self.adapter).__name__),
                                   "planned_total_usd": est["total_usd"], "planned_smoke_usd": est["smoke_usd"], "n_steps": len(self.steps),
                                   "rubric": self.rubric})
        results, stopped = [], None
        for s, row in zip(self.steps, est["steps"]):
            before = jm.snapshot()
            rec = {"kind": "step", "id": s["id"], "purpose": s["purpose"], "planned_usd": row["est_usd"]}
            try:
                with ai_ledger.binding(purpose=s["purpose"], tenant=self.tenant, member=self.member, run=run_id):
                    ans = self.adapter.answer(SYSTEM_PROMPT, s["question"], self.max_tokens)
                rec.update(outcome="answered", score=score(ans, s, self.rubric))
            except llm.SpendBlocked as e:
                rec.update(outcome="spend_blocked", code=e.code, reason=e.reason); stopped = rec["outcome"]
            except llm.LLMError as e:
                rec.update(outcome="error", error=llm.redact(e)[:200])
            rec.update(jm.metered(before, s["purpose"]))
            if rec.get("unknown"): rec["outcome"] = "unknown_held"; stopped = "unknown_held"
            jm.write(rec); results.append(rec)
            if stopped: break
        scored = [r["score"] for r in results if r.get("score")]
        footer = {"kind": "footer", "steps_run": len(results), "stopped": stopped,
                  "passed": sum(1 for x in scored if x["passed"]), "scored": len(scored),
                  "metered_usd": round(sum(r["metered_usd"] for r in results), 6), "planned_usd": est["total_usd"],
                  "ledger": {k: ai_ledger.summary()[k] for k in ("committed_usd", "unknown_usd", "reserved_usd", "remaining_usd")}}
        jm.write(footer)
        return {"ran": True, "run_id": run_id, "journal": str(jm.path), "results": results, **{k: footer[k] for k in ("stopped", "passed", "scored", "metered_usd", "planned_usd")}}
