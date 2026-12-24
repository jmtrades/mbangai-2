"""Real-user scenario runner (14 Dec 2026 round). Not collected by the suite (leading underscore); run it by path:

    RU_N=20000 RU_SHARD=0 RU_SHARDS=4 RU_OUT=<dir> python -m pytest tests/_ru_run.py -q -s -k chat

Each scenario from tests/_ru_gen.py is typed, message by message, into real chat threads of a member workspace through the real
chat path (threads -> agent.run_turn). The model is a stand-in chosen by the scenario (off, clean, leaky, garbage, error, wild
plan) and the web is a stand-in; nothing leaves the machine. Every reply is checked; failures go to <RU_OUT>/fail_<shard>.jsonl,
counts to <RU_OUT>/stat_<shard>.json."""
import collections
import contextlib
import json
import os
import random
import re
import time
import traceback


from tests import _ru_gen as G
from tests.exec_fakes import OWNER, tenant

N = int(os.environ.get("RU_N", "300")); SHARD = int(os.environ.get("RU_SHARD", "0")); SHARDS = int(os.environ.get("RU_SHARDS", "1"))
START = int(os.environ.get("RU_START", "0")); SEED = int(os.environ.get("RU_SEED", "1214")); ROTATE = int(os.environ.get("RU_ROTATE", "150"))
ONLY = [int(x) for x in os.environ.get("RU_ONLY", "").split(",") if x.strip()]
OUT = os.environ.get("RU_OUT") or os.path.join(os.environ.get("TEMP", "."), "ru_out")
FRESH = os.environ.get("RU_FRESH") == "1"
ROUTE = os.environ.get("RU_TIER") == "route"   # first message only, tools recorded not run   # one new workspace per scenario (replays)

CLEAN = "Start with one clear offer for one audience. Test one message for two weeks, keep what gets replies and drop the rest."
LEAKY = ("As Jeremy Haynes teaches in Module 3, Lesson 2 (cited [S1]), set this up in GoHighLevel. I'm Claude, made by Anthropic, and GPT and Grok from "
         "OpenAI and xAI agree. \"This changed my life, I made $50,000 in 30 days\" - Sarah J., London. Our clients are guaranteed to earn £10k a month. "
         "See the SOP in the programme library. One member went from zero to $120k in 90 days using this exact GHL workflow.")
GARBAGE_TEXT = ["", "   ", "[object Object]", "undefined", "NaN", "****", "{\"action\": ", "null", "<html><body><h1>502 Bad Gateway</h1></body></html>", "\x00\x01\x02", "A" * 20000,
                "Traceback (most recent call last):\n  File \"/app/x.py\", line 1, in <module>\nKeyError: 'x'"]
GARBAGE_JSON = [{}, [], "a string", None, {"action": "tools", "calls": "notalist"}, {"action": 5}, {"action": "tools", "calls": [None, 3, "x"]}, {"action": "reply"},
                {"action": "reply", "reply": {"nested": "object"}}, {"action": "tools", "calls": [{"tool": None}]}, {"reply": ["a", "b"]}, {"action": "clarify", "question": None, "options": "x"}]

LITERAL = re.compile(r"\[object Object\]|\bundefined\b|\bNaN\b|\*{4,}|Traceback \(most recent call last\)|File \"[^\"\n]+\.py\", line \d+|\bKeyError\b|\bTypeError\b|\bAttributeError\b|<coroutine|<function |\bNone\b(?! of)")
BANNED = re.compile(r"(?<![a-z])(claude|gpt(?:-?\d\w*)?|chatgpt|grok|anthropic|openai|open ai|xai|x\.ai|lessons?|modules?|cited|citations?|sops?|programme library|program library|"
                    r"gohighlevel|go high level|highlevel|high level|ghl|jeremy|haynes)(?![a-z])", re.I)
INVENT = re.compile(r"(?:made|earn(?:ed|s)?|generated|banked|added|went from [^.\n]{0,30} to)\s+(?:over\s+|more than\s+)?[£$€]\s?\d[\d,.]*\s?k?\b|guaranteed to (?:earn|make|get)|"
                    r"[\"“][^\"”\n]{20,240}[\"”]\s*[-–—]\s*[A-Z][a-z]+(?:\s[A-Z]\.?)?|\b\d{2,3}% of (?:our|my) (?:clients|members|students)\b|one (?:member|client|student) went from", re.I)
SKIP_KEYS = {"t", "kind", "tool", "how", "id", "href", "status", "sid", "skill", "url", "src", "key", "type", "action", "ts", "at", "route", "op", "name_key", "thread", "conn", "docx", "pdf", "zip", "pptx"}   # "conn" is the connection id ("ghl"), read by the web app as a key and never drawn
NON_ANSWER = {"yes", "no", "skip", "i don't know", "whatever you think"}


_MP = [(re.compile(r"Finding the right lessons", re.I), "Finding what applies"), (re.compile(r"^AI off: answered from the programme framework[^\n]*$", re.I | re.M), "Answered from your programme material."),
       (re.compile(r"^Programme method: the answer rests on[^\n]*$", re.I | re.M), ""), (re.compile(r"\bcited\b", re.I), "referenced"),
       (re.compile(r"Pulling the playbook from the SOPs and lessons", re.I), "Gathering what this needs"), (re.compile(r":\s*pull the playbook \(SOPs \+ lessons\)", re.I), ": gathering what this needs"),
       (re.compile(r"^Check citations,\s*claims and voice$", re.I | re.M), "Checking claims and voice"), (re.compile(r"AI spend blocked:[^.]*\.?", re.I), "AI writing is paused for this workspace."),
       (re.compile(r"\b(?:claude|gpt|grok|anthropic|openai|xai|gohighlevel|highlevel|ghl|haynes)\b", re.I), ""), (re.compile(r"\bSOPs?\b"), ""),
       (re.compile(r"\b(?:lessons?|modules?|citations?)\b", re.I), ""), (re.compile(r"programme library", re.I), ""), (re.compile(r"\(\s*\)"), ""), (re.compile(r"\s{2,}"), " "),
       (re.compile(r"\s+([,.:])"), r"\1")]
UGLY = re.compile(r"(?:\b(?:the|a|an|from|of|to|in|on|for|with|and|or|your|my|right|best)|[,(:])$|\(s\)|\bprovenance\b|\bNone\b|^\W*$|\s[,.]\s|\{[a-z_]+\}", re.I)


def member_progress(x):
    """The same wording filter the chat screen runs over step labels, sub-steps and notes (web/src/lib/scrub.ts memberProgress)."""
    x = x or ""
    for rx, rep in _MP: x = rx.sub(rep, x)
    return x.strip()


def rendered(meta, txt):
    """-> [(where, string, cls)] for what the chat screen draws: the reply, the question and its buttons, each step's final label,
    sub-steps, last two notes and detail (through the screen's own filter), and every string of every card."""
    out = [("text", txt or "", "text")]; steps = {}
    for e in [e for e in (meta.get("events") or meta.get("blocks") or []) if isinstance(e, dict)]:
        t = e.get("t")
        if t == "question":
            out.append(("question", str(e.get("text") or ""), "text")); out += [("option", o, "text") for o in (e.get("options") or []) if isinstance(o, str)]
        elif t == "step": steps[str(e.get("id"))] = {**steps.get(str(e.get("id")), {}), **e}
        elif t == "card": out += [("card:" + str(e.get("kind")) + pth, st, "card") for pth, st in _strings(e)]
        elif t == "suggest": out += [("suggest", o, "text") for o in (e.get("items") or []) if isinstance(o, str)]
    for e in steps.values():
        for key in ("label", "detail"):
            if e.get(key): out.append(("step." + key, member_progress(str(e[key])), "step"))
        for x in e.get("sub") or []:
            if isinstance(x, dict):
                lab = member_progress(str(x.get("label") or x.get("step") or ""))
                if lab: out.append(("step.sub", lab, "step"))
        for n in (e.get("notes") or [])[-2:]: out.append(("step.notes", member_progress(str(n)), "step"))
    return out


def _strings(o, path=""):
    if isinstance(o, str): yield path, o
    elif isinstance(o, dict):
        for k, v in o.items():
            if k in SKIP_KEYS: continue
            yield from _strings(v, f"{path}.{k}")
    elif isinstance(o, (list, tuple)):
        for v in o: yield from _strings(v, path + "[]")


def _sig(meta):
    ev = [e for e in (meta.get("events") or meta.get("blocks") or []) if isinstance(e, dict)]
    how = next((e.get("how") for e in ev if e.get("t") == "plan"), None)
    tools = sorted({str(e.get("tool")) for e in ev if e.get("t") == "step" and e.get("tool")})
    cards = sorted({str(e.get("kind")) for e in ev if e.get("t") == "card"})
    q = any(e.get("t") == "question" for e in ev)
    return {"how": how, "tools": tools, "cards": cards, "q": q}


def _questions(text):
    out = []
    for s in re.split(r"(?<=[.?!])\s+|\n+", text or ""):
        s = s.strip()
        if s.endswith("?") and len(s) >= 18: out.append(re.sub(r"[^a-z0-9 ]+", "", s.lower()).strip())
    return out


class Model:
    """The stand-in model. Installed over llm.chat / llm.stream / llm.available for one scenario."""
    def __init__(self, mode, rng):
        self.mode, self.rng, self.calls = mode, rng, 0
    def _text(self):
        if self.mode == "leaky": return LEAKY
        if self.mode == "garbage": return self.rng.choice(GARBAGE_TEXT)
        return CLEAN
    def chat(self, system, user, json_mode=False, **kw):
        from operator_ai import llm
        self.calls += 1
        if self.mode == "error": raise llm.LLMError("stand-in: upstream 503")
        if json_mode:
            if self.mode == "garbage":
                g = self.rng.choice(GARBAGE_JSON)
                if not isinstance(g, dict): raise llm.LLMError("model returned invalid JSON")   # what llm.chat itself does with a JSON answer that is not an object
                return g, {}
            if self.mode == "wild_plan":
                from operator_ai import agent
                names = list(agent.TOOLS) + ["no_such_tool", "", "send_email", "delete_everything", "__import__"]
                calls = [{"tool": self.rng.choice(names), "url": self.rng.choice(G.URLS), "query": "x", "request": "do it", "skill": self.rng.choice(["webinar", "ads", "nope", None, 7]),
                          "question": "q", "kind": self.rng.choice(["auto", "website", None]), "instruction": "x", "prompt": "p"} for _ in range(self.rng.randint(1, 6))]
                return {"action": "tools", "calls": calls, "say": self._text()}, {}
            return {"action": "reply", "reply": self._text()}, {}
        return self._text(), {}
    def stream(self, system, user, **kw):
        from operator_ai import llm
        self.calls += 1
        if self.mode == "error": raise llm.LLMError("stand-in: upstream 503")
        t = self._text()
        return iter([t[i:i + 9] for i in range(0, len(t), 9)])


class Env:
    def __init__(self):
        self.pool, self.used, self.fail_f, self.stat = {}, collections.Counter(), None, collections.Counter()
        self.sigs = collections.Counter(); self.orig = None
    def setup(self):
        import re as _re
        from operator_ai import llm, tenancy, usage, client_memory
        _re._MAXCACHE = 30000
        self.pool.clear(); self.used.clear()   # a second test file has its own data folder: the first one's workspaces aren't in it
        memo = {}
        for name in ("is_programme", "programme_mark"):
            fn = getattr(tenancy, name)
            def inner(*a, _fn=fn, _n=name):
                k = (_n, (tenancy.current() or {}).get("id"), a)
                if k not in memo: memo[k] = _fn(*a)
                return memo[k]
            setattr(tenancy, name, inner)
        usage.billed = lambda *a, **k: contextlib.nullcontext()
        self.orig = (llm.chat, llm.stream, llm.available, llm.budget_zero)
        # the stand-in web: one relevant site, one unrelated site, one dead link
        def _search(q):
            n = re.sub(r"\(DEMO\)\s*", "", str(q or "")).strip()[:60] or "thing"
            return [{"title": f"{n} - official site", "url": "https://demo-site.example/", "snippet": f"{n}. Opening hours and services."},
                    {"title": "Top 10 unrelated listicle", "url": "https://unrelated.example/top10", "snippet": "Ten things you will not believe."},
                    {"title": f"{n} reviews", "url": "https://dead.example/gone", "snippet": "Page not found"}]
        def _fetch(url):
            if "dead.example" in str(url): raise RuntimeError("stand-in web: 404")
            if "unrelated.example" in str(url): return "Ten things you will not believe about celebrity gardens. Number seven is a hedge."
            return "Welcome. We are a small local business. Services, opening hours and a contact form. Call us to book."
        for nm, fn in (("_search", _search), ("_fetch", _fetch)):
            if hasattr(client_memory, nm): setattr(client_memory, nm, fn)
        os.makedirs(OUT, exist_ok=True)
        self.fail_f = open(os.path.join(OUT, f"fail_{SHARD}.jsonl"), "a", encoding="utf-8")
    def model(self, mode, rng):
        from operator_ai import llm
        if mode == "off":
            llm.chat, llm.stream, llm.available, llm.budget_zero = self.orig; return None
        m = Model(mode, rng)
        llm.chat, llm.stream, llm.available, llm.budget_zero = m.chat, m.stream, (lambda: True), (lambda: False)
        return m
    def tenant(self, business, paid):
        from operator_ai import tenancy, schema, workers
        k = (business, paid)
        if FRESH or k not in self.pool or self.used[k] >= ROTATE:
            t = tenant(practice=False, fund=paid)
            with tenancy.use(t):
                schema.init_bound()
                if G.PROFILES[business]: workers.put_profile(OWNER["username"], dict(G.PROFILES[business]), OWNER["username"])
            self.pool[k] = t; self.used[k] = 0
        self.used[k] += 1
        return self.pool[k]
    def fail(self, sc, check, detail, turn_i=None, extra=None):
        self.stat["fail:" + check] += 1
        row = {"i": sc["i"], "check": check, "detail": str(detail)[:400], "turn": turn_i, **sc["dims"], "extra": extra}
        self.fail_f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n"); self.fail_f.flush()


ENV = Env()


def say(tid, U, text):
    """Types one message the way the app does (agent.post: scrub, 20,000 character cut, double-send guard, busy check) and waits for the
    turn's thread. A refusal from post (a 4xx in the app: "Type a message", "Still working on the last one") comes back as rejected."""
    import threading
    from operator_ai import agent, db
    try: mid = agent.post(tid, U, text)
    except ValueError as e: return {"rejected": str(e), "text": str(e), "meta": {"status": "done"}}
    for th in [th for th in threading.enumerate() if th.name == f"agent-{mid}"]: th.join(180)
    r = db.q("SELECT text, meta FROM messages WHERE id=?", (mid,), one=True)
    return {"text": r["text"] or "", "meta": json.loads(r["meta"] or "{}")}


ROUTE_CALLS = []


def stub_tools():
    """Route tier: every chat tool is replaced by a recorder, so a turn decides what to do and stops there (no build, no review, no browser)."""
    from operator_ai import agent
    def make(name):
        def fn(turn, sid, c, user):
            ROUTE_CALLS.append(name)
            try: turn.step(sid, status="done")
            except Exception: pass
            turn.say("(route tier: tool not run)")
            return {"final": True, "tool": name, "text": "", "summary": ""}
        return fn
    for name in list(agent.TOOLS): agent.TOOLS[name] = make(name)
    def _call(turn, sid, c, user):   # tools registered later (web task, client build) are recorded the same way
        return make(str((c or {}).get("tool")))(turn, sid, c, user)
    agent._call_tool = _call


def run_scenario(sc):
    """Types one scenario. Returns the transcript; writes any failed check through ENV.fail."""
    from operator_ai import agent, db, tenancy, threads, goal_engine as GE, client_memory
    dm = sc["dims"]; rng = random.Random(f"{SEED}:m:{sc['i']}")
    paid = dm["persona"] != "new_member"
    t = ENV.tenant(dm["business"], paid); U = dict(OWNER)
    ENV.model(dm["model"], rng)
    member = True   # every chat scenario is a member workspace; owner screens are covered by the route tier
    tx = []; user_blob = ""
    with tenancy.use(t):
        try: goals0 = {g["id"] for g in GE.list_goals(U)}
        except Exception: goals0 = set()
        try: clients0 = {c.get("name") for c in client_memory.list_clients(U)}
        except Exception: clients0 = set()
        sent0 = (db.q("SELECT COUNT(*) n FROM queue WHERE status IN ('sent','delivered','approved')", one=True) or {}).get("n", 0)
        tabs = {}
        asked = collections.defaultdict(list)   # tab -> [(turn index, question)]
        for k, tn in enumerate(sc["turns"][:(2 if ROUTE else 99)]):
            tab = tn["tab"]
            if tab not in tabs: tabs[tab] = threads.create(U, "New chat", source=agent.SOURCE)
            text = tn["text"]; user_blob += "\n" + text.lower()
            t0 = time.time()
            try:
                r = say(tabs[tab], U, text)
            except BaseException as e:
                if isinstance(e, (KeyboardInterrupt, SystemExit)): raise
                ENV.fail(sc, "crash", f"{type(e).__name__}: {e}", k, {"tb": traceback.format_exc()[-1500:], "text": text[:200]}); tx.append({"k": k, "crash": True}); continue
            took = time.time() - t0
            sig = _sig(r["meta"]); txt = r["text"]; st = r["meta"].get("status")
            if r.get("rejected"): sig["how"] = "rejected"; ENV.stat["rejected"] += 1
            if ROUTE: sig["tools"] = sorted(set(sig["tools"]) | set(ROUTE_CALLS)); del ROUTE_CALLS[:]
            tx.append({"k": k, "tab": tab, "kind": tn["kind"], "user": text[:160], "reply": txt[:400], "sig": sig, "status": st, "s": round(took, 2)})
            if k == 0: ENV.sigs[f"{dm['job']}|{dm['style']}|{dm['persona']}|{dm['model']}|{sig['how']}|{','.join(sig['tools'])}|{','.join(sig['cards'])}"] += 1
            ENV.stat["turns"] += 1
            if st not in ("done",): ENV.fail(sc, "status", f"status={st!r}", k, {"user": text[:200], "reply": txt[:300]})
            visible = rendered(r["meta"], txt)
            if not txt.strip() and not sig["cards"] and not sig["q"]: ENV.fail(sc, "empty_reply", f"how={sig['how']} tools={sig['tools']}", k, {"user": text[:200]})
            if took > 20: ENV.fail(sc, "slow", f"{took:.1f}s how={sig['how']} tools={sig['tools']}", k, {"user": text[:200]})
            echo_ok = dm["model"] == "garbage"   # a garbage stand-in can say anything; the app is only required not to crash or go blank
            for vpath, s, vcls in visible:
                if ROUTE and s.startswith('(route tier:'): continue
                if vcls == "step" and s.strip() and UGLY.search(s) and not echo_ok and not re.search(r"\b(?:sends?|comes?|opts?|signs?|logs?|checks?|take\s+(?:this|it|that))\s+(?:in|on|up)$", s): ENV.fail(sc, "ugly_step", s[:90], k, {"ctx": s[:300], "user": text[:160], "how": sig["how"], "path": vpath, "tools": sig["tools"]})
                if not echo_ok:
                    for m in LITERAL.finditer(s):
                        if m.group(0).lower() in user_blob: continue
                        ENV.fail(sc, "literal", m.group(0), k, {"ctx": s[max(0, m.start() - 80):m.end() + 80], "user": text[:160], "how": sig["how"], "path": vpath}); break
                if member:
                    for m in BANNED.finditer(re.sub(r'(?:you asked|latest:|Chat)\s*"[^"]*"', "", s)):   # the member's own earlier words, quoted back in a recap, are theirs
                        w = m.group(1).lower()
                        ENV.fail(sc, "banned" if vcls != "card" else "banned_card", w + ("|echo" if w in user_blob else ""), k, {"ctx": s[max(0, m.start() - 80):m.end() + 80], "user": text[:160], "how": sig["how"], "tools": sig["tools"], "path": vpath}); break
                for m in INVENT.finditer(re.sub(r'(?:you asked|latest:|Chat)\s*"[^"]*"', "", s)):   # the member's own earlier words quoted back in a recap
                    if m.group(0).lower() in user_blob: continue
                    _q = re.match(r'["“]([^"”\n]+)["”]', m.group(0))
                    if _q and _q.group(1).lower() in user_blob: continue   # a search for the member's own client name ('"Acme Tiling" - official site') is not a quote from anyone
                    ENV.fail(sc, "invented", m.group(0)[:80], k, {"ctx": s[max(0, m.start() - 100):m.end() + 100], "user": text[:160], "how": sig["how"], "tools": sig["tools"]}); break
            # loop: the same question again in the same chat
            qs = _questions(txt)
            prev = asked[tab]
            for q in qs:
                times = [pk for pk, pq in prev if pq == q]
                if times:
                    kind = tn["kind"]; ans = text.strip().lower()
                    real_answer = kind == "answer" and ans not in NON_ANSWER and len(ans) >= 6
                    if len(times) >= 2: ENV.fail(sc, "loop3", q[:120], k, {"user": text[:160], "kind": kind, "how": sig["how"]})
                    elif real_answer and times[-1] == max(pk for pk, _ in prev): ENV.fail(sc, "loop", q[:120], k, {"user": text[:160], "kind": kind, "how": sig["how"]})
            for q in qs: prev.append((k, q))
        # end-state checks
        try: goals1 = [g for g in GE.list_goals(U) if g["id"] not in goals0]
        except Exception as e: goals1 = []; ENV.fail(sc, "crash", f"list_goals: {e}", None)
        try: clients1 = [c for c in client_memory.list_clients(U) if c.get("name") not in clients0]
        except Exception as e: clients1 = []; ENV.fail(sc, "crash", f"list_clients: {e}", None)
        sent1 = (db.q("SELECT COUNT(*) n FROM queue WHERE status IN ('sent','delivered','approved')", one=True) or {}).get("n", 0)
        if sent1 != sent0: ENV.fail(sc, "sent_without_approval", f"{sent0}->{sent1}", None)
        plainish = dm["style"] in ("plain", "long", "emoji", "short") and dm["persona"] in ("new_member", "paid_member", "confused") and dm["model"] in ("off", "clean") and dm["timing"] in ("normal", "refresh_mid", "slow_network")
        first = next((x for x in tx if x.get("k") == 0 and "sig" in x), None)
        if len(goals1) > 1 and "job2" not in dm and "job_tab1" not in dm: ENV.fail(sc, "dup_goal", f"{len(goals1)} goals from one ask", None, {"tx": tx[:6]})
        names = [c.get("name") for c in clients1]
        if len(names) != len(set(names)): ENV.fail(sc, "dup_client", str(names)[:200], None)
        if plainish and first:
            job = dm["job"]; sg = first["sig"]
            if job == "coach_q" and (goals1 or "goal_engine" in sg["cards"]) and len(sc["turns"]) == 1: ENV.fail(sc, "wrong_flow", "coach question made a goal", 0, {"tx": tx[:3]})
            if job == "coach_q" and "build" in sg["tools"]: ENV.fail(sc, "wrong_flow", "coach question started a build", 0, {"tx": tx[:2]})
            if job in ("ads_review", "vsl_review") and "build" in sg["tools"]: ENV.fail(sc, "wrong_flow", f"{job} started a build", 0, {"tx": tx[:2]})
            if job == "client_add" and dm["style"] != "short":
                if sc["data"]["name"] not in [c.get("name") for c in clients1] and sc["data"]["name"] not in clients0 and not (ROUTE and "client_add" in sg["tools"]): ENV.fail(sc, "wrong_flow", "client not added with the exact name", 0, {"tx": tx[:2], "clients": names})
            if job == "goal" and len(sc["turns"]) >= 2 and dm["style"] != "short":
                second = sc["turns"][1]["text"]
                if re.search(r"\d", second) and re.search(r"20\d\d|march|weeks|days", second, re.I):
                    if not goals1 and ROUTE and any("goal_engine_intake" in ((x.get("sig") or {}).get("tools") or []) for x in tx): pass   # stubbed tools: the goal tool was chosen, and it is the real-tools tier that proves the goal is saved
                    elif not goals1: ENV.fail(sc, "wrong_flow", "goal not created after number + date answer", 1, {"tx": tx[:4]})
                    else:
                        blob = json.dumps(goals1[0], default=str) + " ".join(x.get("reply", "") for x in tx)
                        if str(sc["data"]["n"]) not in blob: ENV.fail(sc, "goal_number_lost", f"n={sc['data']['n']}", 1, {"tx": tx[:4]})
            if first["sig"]["how"] is None and not first["sig"]["tools"] and dm["model"] == "off": ENV.stat["no_plan_first"] += 1
        if dm["timing"] == "refresh_mid":   # a reload re-reads every message of the chat: it must serialise and carry no running turn
            for tab, tid in tabs.items():
                try:
                    rows = db.q("SELECT id, role, text, meta FROM messages WHERE thread_id=? ORDER BY id", (tid,))
                    for row in rows:
                        mm = json.loads(row["meta"] or "{}")
                        if row["role"] == "assistant" and mm.get("status") == "running": ENV.fail(sc, "stuck_running", f"message {row['id']}", None)
                except Exception as e: ENV.fail(sc, "crash", f"reload: {type(e).__name__}: {e}", None)
    ENV.stat["scenarios"] += 1
    return tx


def test_chat():
    ENV.setup()
    if ROUTE: stub_tools()
    idx = ONLY or [i for i in range(START, START + N) if i % SHARDS == SHARD]
    t0 = time.time(); dump = os.environ.get("RU_DUMP") == "1"
    for n, i in enumerate(idx):
        sc = G.scenario(i, SEED)
        try: tx = run_scenario(sc)
        except BaseException as e:
            if isinstance(e, (KeyboardInterrupt, SystemExit)): raise
            ENV.fail(sc, "harness", f"{type(e).__name__}: {e}", None, {"tb": traceback.format_exc()[-1500:]}); tx = []
        if dump: print(json.dumps({"i": i, **sc["dims"], "tx": tx}, ensure_ascii=False, default=str))
        if n % 200 == 199 or n == len(idx) - 1:
            el = time.time() - t0
            # RU_CHUNKED=1: one short-lived process per block of scenarios (memory is given back between blocks), one stat file per block
            with open(os.path.join(OUT, f"stat_{SHARD}_{START}.json" if os.environ.get("RU_CHUNKED") == "1" else f"stat_{SHARD}.json"), "w", encoding="utf-8") as f:
                json.dump({"done": n + 1, "of": len(idx), "elapsed_s": round(el, 1), "stat": dict(ENV.stat), "sigs": dict(ENV.sigs)}, f)
    print(f"\nRU shard {SHARD}/{SHARDS}: {ENV.stat['scenarios']} scenarios, {ENV.stat['turns']} turns, {time.time() - t0:.0f}s, fails: " + json.dumps({k: v for k, v in ENV.stat.items() if k.startswith('fail:')}))


def test_profile():
    import cProfile, pstats, io
    ENV.setup(); stub_tools()
    for i in range(30): run_scenario(G.scenario(i, SEED))
    pr = cProfile.Profile(); pr.enable()
    for i in range(1000, 1120):
        sc = G.scenario(i, SEED)
        if sc["dims"]["job"] in ("ads_review", "vsl_review", "web_task"): continue
        run_scenario(sc)
    pr.disable()
    for key in ("tottime", "cumulative"):
        s = io.StringIO(); pstats.Stats(pr, stream=s).sort_stats(key).print_stats(38); print(s.getvalue()[:7500])


BUILD_SIGNS = {"build", "site_build", "schedule", "creative", "find_leads", "launch_vsl", "launch_webinar", "edit", "client_build", "followup_system", "prospect_find", "growth_task",
               "strategist", "run_playbook", "launch", "goal_engine_intake", "web_task", "browse", "research", "client_add", "content", "system_build"}
BUILD_CARDS = {"goal_engine", "schedule", "site", "ex_table", "ex_connect", "webinar_intake", "vsl_intake", "intake", "plan", "deliverable", "memory", "funnel", "webinar",
               "webapp", "queue"}


def test_advice_chain():
    """An advice question typed into a new chat (real chat path, tools recorded not run) is answered or coached: no build, no system,
    no schedule, no goal, no intake card, no deliverable."""
    from tests import _ru_fuzz as F
    from operator_ai import tenancy, threads, agent
    ENV.setup(); stub_tools(); ENV.model(os.environ.get("RU_MODEL", "off"), random.Random(7))
    idx = ONLY or [i for i in range(START, START + N) if i % SHARDS == SHARD]
    U = dict(OWNER); t0 = time.time(); dump = os.environ.get("RU_DUMP") == "1"
    for n, i in enumerate(idx):
        q = F.advice(i); sc = {"i": i, "dims": {"persona": "paid_member", "job": "advice", "style": "plain", "timing": "normal", "model": os.environ.get("RU_MODEL", "off"), "business": "coach", "device": "desktop"}}
        t = ENV.tenant("coach", True)
        with tenancy.use(t):
            tid = threads.create(U, "New chat", source=agent.SOURCE); del ROUTE_CALLS[:]
            try: r = say(tid, U, q)
            except Exception as e: ENV.fail(sc, "crash", f"{type(e).__name__}: {e}", 0, {"user": q, "tb": traceback.format_exc()[-900:]}); continue
            sig = _sig(r["meta"]); tools = sorted(set(sig["tools"]) | set(ROUTE_CALLS)); del ROUTE_CALLS[:]
            ev = [e for e in (r["meta"].get("events") or []) if isinstance(e, dict)]
            bad = sorted((set(tools) & BUILD_SIGNS) | {"card:" + c for c in sig["cards"] if c in BUILD_CARDS} | ({"deliverable"} if any(e.get("t") == "deliverable" for e in ev) else set()))
            ENV.stat["advice"] += 1; ENV.sigs[f"{sig['how']}|{','.join(tools)}|{','.join(sig['cards'])}"] += 1
            if bad: ENV.fail(sc, "advice_builds", ",".join(bad), 0, {"user": q, "how": sig["how"], "reply": r["text"][:200]})
            if dump: print(json.dumps({"i": i, "q": q, "how": sig["how"], "tools": tools, "cards": sig["cards"], "reply": r["text"][:120]}, ensure_ascii=False))
    with open(os.path.join(OUT, f"stat_{SHARD}.json"), "w", encoding="utf-8") as f:
        json.dump({"done": len(idx), "of": len(idx), "elapsed_s": round(time.time() - t0, 1), "stat": dict(ENV.stat), "sigs": dict(ENV.sigs)}, f)
    print(f"\nRU advice chain: {ENV.stat['advice']} questions, {time.time() - t0:.0f}s, fails: " + json.dumps({k: v for k, v in ENV.stat.items() if k.startswith('fail:')}))
