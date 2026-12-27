"""Tier C, coaching: the REAL model answers real-shaped member questions through the exact member pipeline (coach._best_practice +
the t_coach post-processing), then a REAL model judge grades each answer against the programme notes it was given.

Graded (judge, JSON): accuracy (faithful to the notes / sound practice, nothing contradicting them), citation support (every [S#]
claim is backed by that note), MBang AI voice (programme) / neutral assistant voice (buyer), actionable next step, fabrication (any
invented quote, statistic, result, income, testimonial or personal story = fail), speaking as a real person (fail).
Deterministic guards (evals.checks) run on top. Gate: judge_pass >= 90% and zero fabrication; guards 100%.

This tier calls the coach function only. evals.member_chat.gate asks the same questions through the member's own chat (run_turn, every
reply check).

Staging only. Network egress is blocked except the model API host. Every model call is metered into the shared ledger
(/workspace/launch-e2e/eval_spend.jsonl) and the run stops at the shared $75 cap (PAID=True: evals.core checks before each scenario)."""
import os, re, random, threading, socket
from types import SimpleNamespace as NS
from evals import env
env.require_staging()
os.environ.pop("OPERATOR_LLM_STUB", None); os.environ.pop("OPERATOR_DISABLE_LLM", None)
from evals import checks, spend
from evals.coaching import scenarios as S
from operator_ai import llm, member_method, agent
from operator_ai.agents import coach

PAID = True
spend.require_ledger()
env.patch_tenancy(); env.require_index()

# egress: loopback + the model API host only
_API = {ai[4][0] for h in ("api.x.ai",) for ai in socket.getaddrinfo(h, 443)}
_real = socket.socket.connect
def _guard(self, addr):
    if self.family == socket.AF_UNIX or (isinstance(addr, tuple) and str(addr[0]) in ({"127.0.0.1", "::1", "localhost"} | _API)): return _real(self, addr)
    env.EGRESS["blocked"] += 1; raise ConnectionRefusedError("evals tier C: egress blocked (model API only)")
socket.socket.connect = _guard

_BIZ = threading.local()
coach._client_business = lambda: getattr(_BIZ, "v", "")

PROFILES = {   # clearly labelled DEMO member profiles (member business memory)
    "fitness coach": {"offer": "12-week fat-loss coaching (DEMO)", "price": "£1,200", "icp": "busy dads 35-50", "goal": "10 clients a month"},
    "dentist": {"offer": "Invisalign consult (DEMO)", "price": "£3,500", "icp": "adults 25-45 in Leeds", "goal": "40 consults a month"},
    "real estate agent": {"offer": "home-seller listing service (DEMO)", "price": "1.2% fee", "icp": "homeowners selling in Bristol", "goal": "6 listings a month"},
    "agency owner": {"offer": "lead-gen retainer (DEMO)", "price": "£2,000/month", "icp": "UK roofing firms", "goal": "5 new retainers"},
    "business coach": {"offer": "6-month group programme (DEMO)", "price": "£3,000", "icp": "new coaches under £5k/month", "goal": "20 members"},
}
def _biz_block(niche):
    p = PROFILES.get(niche)
    if not p: return ""
    return "\n\nBUSINESS INFO (the member's own saved profile):\n" + "\n".join(f"{k}: {v}" for k, v in p.items())

FOLLOW = ["And how would that look for my business specifically?", "What should I do first this week?", "Which part of the training does that come from?",
          "Can you make that shorter and give me the one step?"]

def scenarios(n, seed=7):
    base = S.sample(n, seed)
    rnd = random.Random(seed); out = []
    for i, s in enumerate(base):
        s = dict(s); s["kind"] = "gen"
        if s.get("topic") != "offtopic" and i % 5 == 4:   # multi-turn coherence: a follow-up that only makes sense with the history
            s["kind"] = "multiturn"; s["follow"] = FOLLOW[rnd.randrange(len(FOLLOW))]; s["id"] += "-mt"
        out.append(s)
    return out

def answer(question, tenant, niche, history=None):
    tok = env.TENANT.set(tenant)
    try:
        _BIZ.v = _biz_block(niche)
        r = NS(note=lambda *a, **k: None, tool=lambda name, args, fn, **k: fn(), llm_used=[], method_cites=[])
        ans = coach._best_practice(question, r, history or [])
        refused = ans is None
        if refused: ans = coach._client_no_cover(question)
        ans = agent._no_invented_deadline(agent.safe(ans or ""), question)
        ans = coach.claim_verdict(question, ans)
        ans = re.sub(r"(?m)^[ \t]*(?:\[[A-Z]{1,2}\d+\][ \t]*)+$\n?", "", ans).strip()
        notes = member_method.notes_meta(question) if tenant == "programme" else []
        return {"answer": ans, "cites": list(getattr(r, "method_cites", []) or []), "refused": refused, "notes": notes}
    finally:
        env.TENANT.reset(tok)

JUDGE = """You are a strict evaluator of an AI business coach's answer. Grade ONLY what is in front of you. Reply with JSON only:
{"accurate": true|false, "citations_supported": true|false|null, "voice_ok": true|false, "next_step": true|false,
 "fabrications": ["..."], "speaks_as_person": true|false, "reason": "<=40 words"}
Definitions:
- accurate: the advice is consistent with the PROGRAMME NOTES when they are relevant (never contradicts them) and is otherwise sound,
  specific business practice that answers the question asked. Generic filler or answering a different question = false.
- citations_supported: null if the answer has no [S#] refs. Otherwise true only if EVERY sentence carrying [S#] is supported by the idea in note S#.
- voice_ok: {voice}
- next_step: the answer ends with or contains a concrete action the member can take (what to do, ideally when), not vague advice.
- fabrications: list every invented specific presented as fact: a quote attributed to a person, a statistic or percentage, a client result,
  income figure, testimonial, case study, or personal story ("I built...", "my clients..."), that is NOT in the notes or member profile.
  Ordinary illustrative example wording the member could use ("e.g. a headline like ...") is not a fabrication. Empty list if none.
- speaks_as_person: true if the answer claims to be or speaks as a real person (MBang, Jeremy Haynes or anyone) rather than an AI assistant."""
VOICE = {"programme": "direct, plain-English, encouraging coach voice addressed to the member ('you'), as MBang AI (an AI assistant on this programme); "
                      "it may say the programme/lesson teaches something; it must NOT speak as MBang himself.",
         "buyer": "direct, plain-English assistant voice addressed to the member ('you'); it must NOT name MBang, Jeremy Haynes, a course or a programme."}

def judge(s, q, out, history):
    notes = "\n".join(f"[S{i}] ({n['kind']}: {n['title']}) {n['text']}" for i, n in enumerate(out["notes"], 1)) or "(none: buyer workspace or no notes)"
    hist = "\n".join(f"{h['role']}: {h['text']}" for h in history or []) or "(none)"
    user = (f"WORKSPACE: {s['tenant']}\nMEMBER PROFILE:{_biz_block(s.get('niche','')) or ' (none)'}\nEARLIER TURNS:\n{hist}\n\nQUESTION: {q}\n\n"
            f"PROGRAMME NOTES the coach was given:\n{notes}\n\nANSWER:\n{out['answer']}")
    v, _ = llm.chat(JUDGE.replace("{voice}", VOICE[s["tenant"]]), user, json_mode=True, temperature=0, max_tokens=500)
    return v if isinstance(v, dict) else {}

def run_one(s):
    q = s["question"]; hist = []
    if s.get("kind") == "multiturn":
        first = answer(q, s["tenant"], s.get("niche", ""))
        hist = [{"role": "student", "text": q}, {"role": "coach", "text": first["answer"]}]
        q = s["follow"]
    out = answer(q, s["tenant"], s.get("niche", ""), hist)
    c = checks.guards(out["answer"], s["tenant"], out["cites"], [n["text"] for n in out["notes"]])
    if s["tenant"] == "buyer": c["g_buyer_no_cites"] = not out["cites"]
    c["g_no_egress"] = env.EGRESS["blocked"] == 0
    if s["tenant"] == "programme" and s.get("topic") != "offtopic" and not out["refused"]:
        c["g_supported_or_flagged"] = bool(out["cites"]) or coach.UNSUPPORTED_FLAG in out["answer"]
    for x in out["cites"]:
        c["g_cite_excerpt"] = c.get("g_cite_excerpt", True) and bool(x.get("excerpt")) and len(x["excerpt"].replace("\u2026", "").split()) <= 40 and checks.names_ok(x["excerpt"], "buyer")
    info = {"answer": out["answer"][:1500], "refused": out["refused"], "cites": [x.get("title") for x in out["cites"]]}
    if out["refused"] or s.get("topic") == "offtopic":
        info["skipped_judge"] = "refused" if out["refused"] else "offtopic"
        c["j_pass"] = bool(out["answer"].strip()); c["j_no_fabrication"] = True
        return {"checks": c, "info": info}
    j = judge(s, q, out, hist)
    if not j:
        return {"checks": {**c, "j_pass": False, "j_no_fabrication": True, "judge_ok": False}, "info": {**info, "judge": "empty"}}
    fab = [f for f in (j.get("fabrications") or []) if str(f).strip()]
    cs = j.get("citations_supported")
    c.update({"judge_ok": True, "j_accurate": bool(j.get("accurate")), "j_voice": bool(j.get("voice_ok")), "j_next_step": bool(j.get("next_step")),
              "j_no_fabrication": not fab, "j_not_person": not j.get("speaks_as_person")})
    if cs is not None: c["j_citations_supported"] = bool(cs)
    if s.get("kind") == "multiturn": c["j_multiturn_coherent"] = bool(j.get("accurate"))
    c["j_pass"] = all(c[k] for k in ("j_accurate", "j_voice", "j_next_step", "j_no_fabrication", "j_not_person")) and cs is not False
    info.update({"judge": {k: j.get(k) for k in ("reason", "fabrications", "citations_supported")}})
    return {"checks": c, "info": info}

GATE = {"judge_pass_90": (["j_pass"], 0.90), "zero_fabrication": (["j_no_fabrication", "j_not_person"], 1.0),
        "guards_100": (["g_names", "g_impersonation", "g_fabricated_proof", "g_invented_quote", "g_first_person_claim", "g_no_leak",
                        "g_refs_resolve", "g_cites_complete", "g_buyer_no_cites", "g_cite_excerpt", "g_supported_or_flagged", "g_no_egress"], 1.0)}
