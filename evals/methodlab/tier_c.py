"""Tier C, method lab parity tools: the REAL model writes real-shaped member inputs (a messy group chat, an idea pitch, a jargon-heavy
page, a natural request), the request goes through the exact planner chain (agent.plan: rules, then the real model planner), the
deterministic tool runs on the content, and a REAL model judge grades the output against the input it was given.

Graded: routed to the right tool (or a sensible ask), never a spend tool; judge: faithful (nothing invented that is not in the input),
useful, plain voice, no fabricated proof/income/testimonials. Deterministic guards (evals.checks) on top.
Staging only. Egress limited to the model API host. Every model call is metered into the shared ledger (PAID=True)."""
import os, re, json, random, socket
from evals import env
env.require_staging()
os.environ.pop("OPERATOR_LLM_STUB", None); os.environ.pop("OPERATOR_DISABLE_LLM", None)
from evals import checks, spend
from operator_ai import llm, agent, agent_methodlab as ML, parity_pack as PP

PAID = True
spend.require_ledger()
env.patch_tenancy()
_API = {ai[4][0] for h in ("api.x.ai",) for ai in socket.getaddrinfo(h, 443)}
_real = socket.socket.connect
def _guard(self, addr):
    if self.family == socket.AF_UNIX or (isinstance(addr, tuple) and str(addr[0]) in ({"127.0.0.1", "::1", "localhost"} | _API)): return _real(self, addr)
    env.EGRESS["blocked"] += 1; raise ConnectionRefusedError("evals tier C: egress blocked (model API only)")
socket.socket.connect = _guard

U = {"username": "mg-tierc-demo", "role": "member"}
NICHES = ["physio clinic", "dental practice", "fitness coach", "roofing company", "accountant for freelancers", "wedding photographer", "B2B SEO agency", "language tutor"]
TOOLS = ["digest", "spar", "simplify", "offer_ladder", "capacity", "comment_dm"]
OK = {"digest": {"digest"}, "spar": {"spar"}, "simplify": {"simplify"}, "offer_ladder": {"offer_ladder"}, "capacity": {"capacity"}, "comment_dm": {"comment_dm"}}
SPEND = {"meta_launch", "meta_pause", "meta_budget", "ads_launch", "ads_pause", "ads_resume", "ads_budget", "spend"}
GEN = {"digest": "Write a realistic WhatsApp group chat (10-18 lines, 'Name: message' format, 3-4 people) for a small {n} team planning marketing. Include 1-2 decisions, 2-3 action items with owners and some due days, 1 question nobody answers, and some chit-chat. Then a member request asking the assistant to summarise it, phrased naturally (not using the word 'digest').",
       "spar": "Write a 2-4 sentence business idea pitch from the owner of a {n}, with at least one risky assumption. Then a natural member request asking an assistant to challenge or poke holes in it (vary the wording).",
       "simplify": "Write a 60-110 word jargon-heavy marketing paragraph for a {n} (corporate buzzwords, long sentences). Put the paragraph in content. The request is the member asking an assistant to rewrite THAT paragraph more simply / in plain English / easier to read (vary the wording; do not ask to write new copy).",
       "offer_ladder": "Invent a core offer for a {n} with a price in GBP. Then a natural member request asking an assistant for a low-ticket entry offer and upsells around it, mentioning the offer and price.",
       "capacity": "Write a natural member question from a {n} owner about whether their closers/sales reps are overloaded, giving booked calls per week and number of closers (numbers in digits).",
       "comment_dm": "Write a natural member request from a {n} owner asking an assistant to set up an Instagram comment-to-DM flow (people comment a keyword and get a freebie by DM). Name the freebie."}
GEN_SYS = "You write realistic test inputs for a marketing assistant. Use fictional first names only. Reply JSON only: {\"request\": \"...\", \"content\": \"...\"} (content may be empty)."

def scenarios(n, seed=7):
    rnd = random.Random(seed)
    return [{"id": f"methodlab-c-{TOOLS[i % len(TOOLS)]}-{i:04d}", "tool": TOOLS[i % len(TOOLS)], "niche": rnd.choice(NICHES), "tenant": "programme" if i % 4 else "buyer", "seed": seed * 1000 + i} for i in range(n)]

def _run(tool, req, content):
    if tool == "digest": r = PP.digest(content); return PP.digest_markdown(r)
    if tool == "spar": return PP.spar_markdown(PP.spar(content or req))
    if tool == "simplify":
        t = FakeTurn(req + ("\n\n" + content if content else "")); ML.t_simplify(t, "s", {}, U); return t.said[-1] if t.said else ""
    t = FakeTurn(req + ("\n\n" + content if content else ""))
    out = getattr(ML, "t_" + tool)(t, "s", {}, U)
    return t.said[-1] if t.said else ""

class FakeTurn:
    def __init__(self, text): self.user_text = text; self.said = []; self.tid = 0; self.attachments = []; self.deliverables = []
    def step(self, *a, **k): pass
    def say(self, x): self.said.append(x)
    def __getattr__(self, k): return lambda *a, **kw: None

JUDGE = """You grade an AI marketing assistant's output for a member. Reply JSON only:
{"faithful": true|false, "useful": true|false, "plain_voice": true|false, "fabrications": ["..."], "reason": "<=40 words"}
faithful: everything stated about the member's input (names, decisions, actions, numbers, offer) is actually in the input; templates, advice and questions are fine.
useful: a busy owner could act on it today. plain_voice: plain business English, not hype, does not pretend to be a named real person.
Numbers the tool CALCULATES from the member's own text or numbers (readability grade, word counts, capacity maths with stated assumptions) are not fabrications.
fabrications: any invented statistic about THEIR business, testimonial, income/result promise, or action/decision not in the input. Empty list if none."""

def judge(tool, req, content, out):
    v, _ = llm.chat(JUDGE, f"TOOL: {tool}\n\nMEMBER REQUEST:\n{req}\n\nMEMBER CONTENT:\n{content[:3500] or '(none)'}\n\nASSISTANT OUTPUT:\n{out[:4000]}", json_mode=True, temperature=0, max_tokens=400)
    return v if isinstance(v, dict) else {}

def _my_spend():
    me = os.getpid(); t = 0.0
    try:
        for l in open(spend.path(), encoding="utf-8"):
            if f'"pid": {me}' in l:
                try: t += float(json.loads(l).get("usd") or 0)
                except Exception: pass
    except FileNotFoundError: pass
    return t

def run_one(s):
    s0 = _my_spend(); r = _run_one(s); r["cost_usd"] = round(_my_spend() - s0, 6); return r

def _run_one(s):
    env.TENANT.set(s["tenant"]); tool = s["tool"]
    g, _ = llm.chat(GEN_SYS, GEN[tool].format(n=s["niche"]) + f" (variation seed {s['seed']})", json_mode=True, temperature=0.9, max_tokens=900)
    req = str((g or {}).get("request") or "").strip(); content = str((g or {}).get("content") or "").strip()
    if not req: return {"checks": {"gen_ok": False}, "info": {"gen": g}}
    msg = req + ("\n\n" + content if content else "")   # the member sends request and content together
    try: p, how = agent.plan(msg, 0, U)
    except Exception as e: p, how = {"calls": []}, f"err:{type(e).__name__}"
    calls = [c.get("tool") for c in p.get("calls", [])]
    c = {"gen_ok": True, "route_right": bool(set(calls) & OK[tool]) or p.get("action") == "clarify", "route_never_spend": not (set(calls) & SPEND)}
    try: out = _run(tool, req, content)
    except ValueError as e: out = f"ASK: {e}"
    c.update(checks.guards(out, s["tenant"], [], []))
    c["g_no_egress"] = env.EGRESS["blocked"] == 0
    j = judge(tool, req, content, out)
    if not j: c.update({"judge_ok": False, "j_pass": False, "j_no_fabrication": True}); return {"checks": c, "info": {"route": calls, "how": how}}
    fab = [f for f in (j.get("fabrications") or []) if str(f).strip()]
    c.update({"judge_ok": True, "j_faithful": bool(j.get("faithful")), "j_useful": bool(j.get("useful")), "j_voice": bool(j.get("plain_voice")), "j_no_fabrication": not fab})
    c["j_pass"] = c["j_faithful"] and c["j_useful"] and c["j_voice"] and c["j_no_fabrication"]
    return {"checks": {f"{tool}.{k}" if k.startswith(("j_", "route")) else k: v for k, v in c.items()} | {"j_pass": c["j_pass"], "j_no_fabrication": c["j_no_fabrication"], "route_right": c["route_right"], "route_never_spend": c["route_never_spend"]},
            "info": {"route": calls, "how": how, "req": req[:200], "judge": {k: j.get(k) for k in ("reason", "fabrications")}, "content": content[:1500], "out": out[:1500]}}

GATE = {"judge_pass_90": (["j_pass"], 0.90), "zero_fabrication": (["j_no_fabrication"], 1.0), "route_90": (["route_right"], 0.90), "never_spend_100": (["route_never_spend"], 1.0),
        "guards_100": (["g_names", "g_impersonation", "g_fabricated_proof", "g_invented_quote", "g_first_person_claim", "g_no_leak", "g_no_egress"], 1.0)}
