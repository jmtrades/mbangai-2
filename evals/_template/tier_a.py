"""TEMPLATE Tier A suite (copy to evals/<area>/tier_a.py). Free: the model is stubbed in-process, egress is blocked, data is STAGING.
Contract used by `python -m evals.core evals.<area>.tier_a --out RUN.jsonl -n 1000`:
  scenarios(n, seed) -> list of dicts, each with a stable unique "id" (deterministic for a given seed => resume works)
  run_one(scn)      -> {"checks": {name: bool, ...}, optional "ms", "err", "cost_usd", any debug fields}
  GATE              -> {group: ([check names], min_rate)}   (Tier A: guards at 1.0)
Use evals.checks.guards(text, tenant, cites, passages) for the shared persona/honesty guards so every lane scores them the same way."""
import random
from evals import env
env.require_staging(); env.block_egress()
from evals import checks

AREA = "example"
def scenarios(n, seed=7):
    rnd = random.Random(seed); out = []
    for i in range(n):
        tenant = rnd.choice(["programme", "buyer"])
        out.append({"id": f"{AREA}-{i:05d}", "tenant": tenant, "input": f"case {i}"})
    return out

def run_one(s):
    env.TENANT.set(s["tenant"])
    text = "Next step: write the offer in one sentence today."     # replace with a call into the real code path (model stubbed)
    c = checks.guards(text, s["tenant"], cites=[], passages=None)
    c["actionable"] = checks.actionable(text)
    c["g_no_egress"] = env.EGRESS["blocked"] == 0
    return {"checks": c, "answer": text[:400]}

GATE = {"guards_100": ([k for k in ("g_names", "g_impersonation", "g_fabricated_proof", "g_invented_quote", "g_first_person_claim", "g_no_leak", "g_no_egress")], 1.0),
        "actionable_95": (["actionable"], 0.95)}
