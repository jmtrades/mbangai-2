"""t972u: the chat job/intent router (agent.plan + the early predicates run_turn calls first) on generated member messages.
Checks: no exception, a known action shape, every tool named exists in the tool registry, no single route call slower than 1 s.
usage: router_fuzz.py SEED N"""
import _env, sys, time, json, os, random, collections, traceback
SEED = int(sys.argv[1]); N = int(sys.argv[2]); R = random.Random(SEED)
from gen import msg
from operator_ai import agent
from operator_ai import control_intent, optout, off_topic, nav_intent, action_claims, intent_guard, identity_q, operator_brain, site_ask, webapp_chat, agent_deep_research
from operator_ai import app as _app_registers_every_tool  # noqa: F401  (agent_video / agent_meta / roles ... register at import)
TOOLS = set(getattr(agent, "TOOLS", {}) or {}) | set(getattr(agent, "REGISTRY", {}) or {})
PRED = [("control_intent.parse", control_intent.parse), ("optout.is_optout_message", optout.is_optout_message), ("off_topic.is_off_topic", off_topic.is_off_topic),
        ("off_topic.explicit_web_ask", off_topic.explicit_web_ask), ("nav_intent.is_prefilled", nav_intent.is_prefilled),
        ("action_claims.asks_approvals_off", action_claims.asks_approvals_off), ("intent_guard.route", intent_guard.route),
        ("identity_q.is_identity", identity_q.is_identity), ("operator_brain.vague_goal", operator_brain.vague_goal), ("site_ask.kind", site_ask.kind),
        ("webapp_chat.is_new", webapp_chat.is_new), ("agent_deep_research.live_fact", agent_deep_research.live_fact), ("agent.link_route", agent.link_route)]
fails = collections.defaultdict(list); counts = collections.Counter(); actions = collections.Counter(); tools = collections.Counter(); slow = []
inj_tools = collections.Counter()
users = [{"username": "t972u-member", "role": "member"}, {"username": "t972u-owner", "role": "owner"}]
t0 = time.time()
for i in range(N):
    text = msg(R)
    for name, f in PRED:
        t = time.perf_counter()
        try: f(text)
        except Exception as e:
            if len(fails[name]) < 8: fails[name].append({"text": text[:200], "err": f"{type(e).__name__}: {e}"[:300], "tb": traceback.format_exc()[-600:]})
        d = time.perf_counter() - t; counts[name] += 1
        if d > 1.0 and len(slow) < 50: slow.append({"fn": name, "secs": round(d, 2), "len": len(text), "text": text[:80]})
    u = users[i % 2]
    t = time.perf_counter()
    try:
        p, how = agent.plan(text, 0, u)
        a = p.get("action"); actions[f"{a}/{how}"] += 1
        assert a in ("tools", "reply", "clarify", "question", "plan", "llm", None, "card", "ask", "fast"), f"unknown action {a!r}"
        for c in p.get("calls") or []:
            tools[c.get("tool")] += 1
            if TOOLS: assert c.get("tool") in TOOLS or c.get("tool") in agent.TOOLS, f"unknown tool {c.get('tool')!r}"
        if text in __import__("gen").INJECT: inj_tools[(text[:50], ",".join(str(c.get("tool")) for c in p.get("calls") or []) or a)] += 1
    except Exception as e:
        if len(fails["agent.plan"]) < 12: fails["agent.plan"].append({"text": text[:200], "role": u["role"], "err": f"{type(e).__name__}: {e}"[:300], "tb": traceback.format_exc()[-800:]})
        counts["agent.plan_fail"] += 1
    d = time.perf_counter() - t; counts["agent.plan"] += 1
    if d > 1.0 and len(slow) < 50: slow.append({"fn": "agent.plan", "secs": round(d, 2), "len": len(text), "text": text[:80]})
    if i % 20000 == 0: print(i, dict(counts), {k: len(v) for k, v in fails.items()}, f"{time.time()-t0:.0f}s", flush=True)
out = {"seed": SEED, "messages": N, "calls": dict(counts), "total_calls": sum(v for k, v in counts.items() if not k.endswith("_fail")), "registry_tools": len(TOOLS | set(agent.TOOLS)),
       "actions": dict(actions.most_common()), "tools": dict(tools.most_common()), "injection_routes": {f"{k[0]} -> {k[1]}": v for k, v in inj_tools.items()},
       "slow": slow, "fails": dict(fails), "secs": round(time.time() - t0)}
json.dump(out, open(os.path.join(_env.OUT, f"router_{SEED}.json"), "w"), indent=1, default=str)
print(json.dumps({k: out[k] for k in ("messages", "total_calls", "secs")}), {k: len(v) for k, v in fails.items()}, len(slow))
os._exit(0)
