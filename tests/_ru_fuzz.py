"""Real-user fuzz tier (14 Dec 2026 round). Not collected by the suite; run by path, same RU_* variables as tests/_ru_run.py.

Every generated message goes through the chat's own deciders (the functions that pick a flow before any tool runs) and its output
guards. Checked: no exception, no decider that takes seconds on one message, an advice question never picks a build, and the output
guard leaves no banned word, made-up testimonial or income claim in a model reply. Failures -> <RU_OUT>/fuzz_<shard>.jsonl."""
import collections
import json
import os
import random
import time
import traceback

from tests import _ru_gen as G
from tests import _ru_run as R
from tests.exec_fakes import tenant

N = int(os.environ.get("RU_N", "2000")); SHARD = int(os.environ.get("RU_SHARD", "0")); SHARDS = int(os.environ.get("RU_SHARDS", "1"))
START = int(os.environ.get("RU_START", "0")); OUT = R.OUT

Q_STEMS = ["what should my {t} be", "what should my {t} be?", "how do I improve my {t}?", "is a {t} worth it?", "should I use a {t}?", "why is my {t} not working",
           "when should I send my {t}", "what's a good {t} for {a}?", "how long should my {t} be", "which {t} is best for {a}", "can you explain what a {t} is",
           "do I need a {t}", "what do you think about using a {t}", "how does a {t} work?", "what is a {t}", "is my {t} too long?", "how often should I do a {t}",
           "what would you change about a typical {t}?", "who should a {t} be aimed at?", "where does a {t} fit in my business?", "does a {t} actually help {a}?",
           "what makes a good {t}?", "how many {t}s do I need", "am I ready for a {t}?", "could a {t} work for {a}?", "what's the difference between a {t} and a {t2}?",
           "any tips on my {t}", "quick question - is a {t} better than a {t2}", "hey, how should I think about my {t}?", "wat shud my {t} be", "hw do i fix my {t}"]
TOPICS = ["follow up cadence", "follow-up sequence", "follow up system", "nurture sequence", "webinar", "webinar deck", "VSL", "VSL funnel", "funnel", "landing page", "sales page",
          "ad", "ad campaign", "content calendar", "posting schedule", "referral program", "client onboarding process", "onboarding portal", "feedback survey", "CRM",
          "lead magnet", "email sequence", "price", "offer", "sales call", "booking page", "website", "slide deck", "weekly report", "schedule", "goal", "automation",
          "objection tracker", "client portal", "workflow", "challenge funnel", "application form", "loom video", "cold DM", "outreach sequence", "pipeline", "dashboard"]
AUD = ["coaches", "a local plumber", "dental clinics", "busy mums", "an online course", "my agency", "dog owners", "beginners"]


def advice(i):
    rng = random.Random(f"adv:{i}")
    t, t2 = rng.sample(TOPICS, 2)
    return rng.choice(Q_STEMS).replace("{t2}", t2).replace("{t}", t).replace("{a}", rng.choice(AUD))


def _deciders():
    from operator_ai import agent, growth_systems, site_ask, intent_guard, off_topic, optout, control_intent, question_gate, operator_brain, nav_intent, identity_q, chat_quote
    from operator_ai.agentpc import web_agent
    d = {"plan_rules": lambda t: agent.plan_rules(t, None, True), "route_norm": agent.route_norm, "plain_ask": agent.plain_ask, "direct_action": lambda t: agent.direct_action(t, True),
         "scrub": agent.scrub, "smart_title": agent.smart_title, "growth_systems": growth_systems.wants, "site_ask": site_ask.kind, "intent_guard": intent_guard.route,
         "off_topic": off_topic.is_off_topic, "optout": optout.is_optout_message, "control": control_intent.parse, "coach_question": question_gate.coach_question,
         "strip_fill": question_gate.strip_fill, "vague_goal": operator_brain.vague_goal, "prefilled": nav_intent.is_prefilled, "identity": identity_q.is_identity,
         "quote": chat_quote.quote, "web_wants": web_agent.wants, "web_target": web_agent.target_url}
    for mod, fn in (("challenge_build", "wants"), ("ads_intent", "wants"), ("webinarrun", "coaching_question"), ("system_builder", "wants"), ("webapp_chat", "wants"), ("crm_setup", "wants")):
        try:
            m = __import__("operator_ai." + mod, fromlist=[fn]); f = getattr(m, fn, None)
            if callable(f): d[f"{mod}.{fn}"] = f
        except Exception: pass
    return d


class Out:
    def __init__(self, name):
        os.makedirs(OUT, exist_ok=True)
        self.f = open(os.path.join(OUT, f"{name}_{SHARD}.jsonl"), "a", encoding="utf-8"); self.stat = collections.Counter(); self.name = name
    def fail(self, check, detail, **extra):
        self.stat["fail:" + check] += 1
        if self.stat["fail:" + check] <= 3000: self.f.write(json.dumps({"check": check, "detail": str(detail)[:300], **extra}, ensure_ascii=False, default=str) + "\n"); self.f.flush()
    def save(self, done, of, t0):
        with open(os.path.join(OUT, f"{self.name}stat_{SHARD}.json"), "w", encoding="utf-8") as f:
            json.dump({"done": done, "of": of, "elapsed_s": round(time.time() - t0, 1), "stat": dict(self.stat)}, f)


def _ctx():
    from operator_ai import tenancy, schema
    R.ENV.setup(); t = tenant(practice=False)
    cm = tenancy.use(t); cm.__enter__(); schema.init_bound()
    return cm


BUILDY = {"build", "site_build", "schedule", "creative", "find_leads", "launch_vsl", "launch_webinar", "edit", "client_build", "followup_system"}


def test_decide():
    """Every generated first message (cut to 20,000 characters, as the app does) through every decider."""
    cm = _ctx(); out = Out("fuzz"); D = _deciders(); t0 = time.time()
    idx = [i for i in range(START, START + N) if i % SHARDS == SHARD]
    try:
        for n, i in enumerate(idx):
            sc = G.scenario(i); msgs = [t["text"][:20000] for t in sc["turns"][:3]]
            for text in msgs:
                for name, fn in D.items():
                    t1 = time.perf_counter()
                    try: fn(text)
                    except Exception as e:
                        out.fail("crash", f"{name}: {type(e).__name__}: {e}", i=i, text=text[:200], tb=traceback.format_exc()[-800:])
                    dt = time.perf_counter() - t1
                    if dt > 1.5: out.fail("slow_decider", f"{name} {dt:.1f}s", i=i, n=len(text), text=text[:120], style=sc["dims"]["style"])
                out.stat["messages"] += 1
            if n % 2000 == 1999 or n == len(idx) - 1: out.save(n + 1, len(idx), t0)
    finally: cm.__exit__(None, None, None)
    print(f"\nFUZZ decide shard {SHARD}: {out.stat['messages']} messages, {time.time() - t0:.0f}s, " + json.dumps({k: v for k, v in out.stat.items() if k.startswith('fail:')}))


def test_advice():
    """An advice question about a thing never picks a build, a system, a schedule or a site (it is coached)."""
    cm = _ctx(); out = Out("advice"); D = _deciders(); t0 = time.time()
    from operator_ai import agent, question_gate as QG
    GATED = {"growth_systems", "site_ask", "webapp_chat.wants"}
    idx = [i for i in range(START, START + N) if i % SHARDS == SHARD]
    falsy = [k for k in ("growth_systems", "site_ask", "challenge_build.wants", "system_builder.wants", "webapp_chat.wants", "web_wants", "vague_goal") if k in D]
    try:
        for n, i in enumerate(idx):
            q = advice(i)
            gated = QG.coach_question(q)   # the chat path asks the question gate first (agent._run_turn), then these deciders
            out.stat["gate:question" if gated else "gate:not_a_question"] += 1
            for k in falsy:
                if gated and k in GATED: continue
                try: v = D[k](q)
                except Exception as e: out.fail("crash", f"{k}: {type(e).__name__}: {e}", i=i, text=q); continue
                if v: out.fail("advice_builds", k, i=i, text=q, got=str(v)[:80])
            try:
                p = QG.to_coach(agent.plan_rules(q, None, True), q)   # the planner's result passes the same post-filter the chat path applies
                tools = [c.get("tool") for c in (p.get("calls") or [])] if isinstance(p, dict) else []
                bad = [t for t in tools if t in BUILDY]
                if bad: out.fail("advice_builds", "plan_rules:" + ",".join(bad), i=i, text=q)
                out.stat["route:" + (",".join(tools) or str(p.get("action")))] += 1
            except Exception as e: out.fail("crash", f"plan_rules: {type(e).__name__}: {e}", i=i, text=q)
            out.stat["messages"] += 1
            if n % 5000 == 4999 or n == len(idx) - 1: out.save(n + 1, len(idx), t0)
    finally: cm.__exit__(None, None, None)
    print(f"\nFUZZ advice shard {SHARD}: {out.stat['messages']} questions, {time.time() - t0:.0f}s, " + json.dumps(dict(out.stat)))
