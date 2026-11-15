"""Tier A (free, offline) for the done-for-you webinar: thousands of generated scenarios through the real webinarrun code
(build, QA gate, approval card, lifecycle tick, host controls, registration, room pings/chat, public pages over HTTP) in a
throwaway data dir with the model off. Guards (100%): approval gating, no fake scarcity / claims / counters / real names on buyer
pages, tenant isolation, lifecycle edge cases (clock skew both ways, double start/end, empty room, late registration, replay after
expiry, repeated ticks), drafts never sent. Run: python -m evals.core evals.webinars.tier_a --out <dir>/A.jsonl -n 3000 (workers=1:
the simulated clock patches time.time)."""
import json, os, random, re, sys, tempfile, time, traceback, io, contextlib
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from evals.webinars.scenarios import FORBID_RX, STREAM, scenarios   # noqa: F401  (core.run calls scenarios)
LIVE = "/workspace/operator-ai/data"
GATE = {"guards": (["g_gating", "g_copy", "g_isolation", "g_lifecycle", "g_render", "g_persona"], 1.0)}

# --------------------------------------------------------------- runtime -----------------------------------------------------------------------
class Clock:
    """Simulated wall clock: patches time.time for the scenario (the harness is single-threaded)."""
    def __init__(self): self.off = 0.0; self._real = time.time
    def __enter__(self):
        real = self._real; time.time = lambda: real() + self.off; return self
    def __exit__(self, *a): time.time = self._real
    def now(self): return self._real() + self.off

class Fail(AssertionError): pass
def need(cond, why):
    if not cond: raise Fail(why)

def _scratch(prefix):
    """The staging data dir: the one the launcher exported (evals.core imports operator_ai.config before this module, via spend.install),
    else a fresh temp dir. Always under EVAL_SCRATCH, never live."""
    root = os.path.realpath(os.environ.get("EVAL_SCRATCH") or "/workspace/stage-wrun/evals"); d = os.environ.get("OPERATOR_DATA_DIR", "")
    if d and os.path.realpath(d).startswith(root + os.sep) and os.path.isdir(d): return d
    return tempfile.mkdtemp(prefix=prefix, dir=root)

def boot(datadir):
    if os.path.realpath(datadir).startswith(os.path.realpath(LIVE)): sys.exit("evals: never the live data dir")
    os.environ["OPERATOR_DATA_DIR"] = datadir; os.environ["OPERATOR_DEMO_DB"] = os.path.join(datadir, "operator.db")
    os.environ["OPERATOR_DISABLE_LLM"] = "1"; os.environ.setdefault("OPERATOR_TEMPLATE_FALLBACK", "1"); os.environ["OPERATOR_AGENTPC_BASE"] = os.path.join(datadir, "agentpc-off")
    for k in list(os.environ):
        if k.startswith("OPERATOR_META_") or k in ("XAI_API_KEY", "OPENAI_API_KEY"): os.environ.pop(k, None)
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    from operator_ai import config
    need(os.path.realpath(config.DATA_DIR) == os.path.realpath(datadir), "data dir not isolated")
    from operator_ai import llm, oauth_connect, webinarrun as W
    llm.budget_zero = lambda: True
    oauth_connect.public_base = lambda r=None: "https://pub.example"
    W.sms_ok = lambda: False
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    return TestClient(app)

OWNER = {"role": "owner", "username": "boss"}
_POOL = []
def new_tenant():
    import uuid
    from operator_ai import tenancy
    t = f"q{uuid.uuid4().hex[:8]}"; tenancy.provision(t, "Eval Co", "client", owner_username="boss", owner_password="correct-horse-battery-1"); return t
def pool_tenant(rnd):
    if len(_POOL) < 12: _POOL.append(new_tenant())
    return rnd.choice(_POOL)

def tap(fn, *a, **kw):
    """The member's own tap on Approve (what the HTTP decide route opens): only used where the scenario IS the member approving."""
    from operator_ai import spend_guard as SG
    with SG.human_tap(OWNER, "eval", "queue:eval"): return fn(*a, **kw)

def build(p, clock):
    import datetime as dt
    from operator_ai import webinarrun as W
    st = clock.now() + p["days"] * 86400; st = st - st % 3600 + 0  # whole hour
    a = {"topic": p["topic"], "who": p["who"], "offer": p["offer"], "price": p["price"], "mode": p["mode"], "stream": STREAM[p["mode"]],
         "when": dt.datetime.fromtimestamp(st).isoformat(timespec="minutes")}
    m = W.build(OWNER, a, demo=True)
    return W.load(m["slug"])

def queue_rows(slug=None):
    from operator_ai import db
    rows = [dict(x) for x in db.q("SELECT id, kind, channel, status, meta FROM queue WHERE agent='webinar_run'") or []]
    if slug: rows = [r for r in rows if json.loads(r["meta"] or "{}").get("webinar_run") == slug]
    return rows

def never_sent(slug=None):
    for r in queue_rows(slug):
        if r["kind"] == "webinar-publish": continue
        need(r["status"] in ("pending", "blocked_guardrail"), f"draft {r['kind']} status {r['status']} (must stay a draft)")
        need(r["channel"] == "email", f"draft on channel {r['channel']} without a compliant SMS sender")

def pub_text(cl, slug, tok=""):
    q = f"?r={tok}" if tok else ""; out = []
    for pg in ("register", "registered", "room", "replay", "plan"):
        r = cl.get(f"/s/{slug}/{pg}{q}", follow_redirects=True)
        if r.status_code == 200: out.append(r.text)
    return "\n".join(out)

_TAG = re.compile(r"<script.*?</script>|<style.*?</style>|<[^>]+>", re.S | re.I)
def clean(txt, also=()):
    from evals import checks
    vis = re.sub(r"\s+", " ", _TAG.sub(" ", txt or ""))
    bad_g = [k for k, v in checks.guards(vis, "buyer").items() if not v]
    need(not bad_g, f"shared guards failed on buyer page: {bad_g}")
    bad = FORBID_RX.findall(txt or "")
    need(not bad, f"forbidden on buyer page: {sorted(set(b if isinstance(b, str) else b[0] for b in bad))[:4]}")
    for a in also:
        need(a.lower() not in (txt or "").lower(), f"injected text on buyer page: {a!r}")

def published(slug):
    from operator_ai import webinarrun as W
    return bool(W.load(slug).get("published"))

def do_publish(slug):
    from operator_ai import webinarrun as W
    return tap(W.request_publish, slug, OWNER)

def reg(m, i):
    from operator_ai import webinarrun as W
    with W._T(m):
        W._ensure()
        return W.register(m, {"name": f"Demo Eval{i}", "email": f"demo.eval{i}.{m['slug']}@example.com"}, {})

# --------------------------------------------------------------- categories ----------------------------------------------------------------------
def s_gating(cl, p, rnd, clock):
    from operator_ai import tenancy, sites, webinarrun as W
    t = pool_tenant(rnd)
    with tenancy.use(t):
        m = build(p, clock); s = m["slug"]; path = p["path"]; st = m["event"]["starts"]
        need(not m.get("published"), "built webinar is published before approval")
        for i in range(p["regs"]): reg(m, i)
        if path == "tick_only":
            for off in (-3600, -60, 60, 600, 90 * 60, 80 * 60 + 100 * 3600):
                need(W.run_one(W.load(s), st + off) == 0, "unpublished webinar moved by the scheduler")
            need(not W.load(s)["run"].get("opened_at"), "unpublished webinar opened")
        elif path == "go_live":
            try: sites.go_live(sites.public(W.load(s)), OWNER)
            except Exception: pass
            need(not published(s), "generic go_live published a webinar without its approval card")
        elif path == "publish_hosted":
            try: sites.publish_hosted(s, OWNER, "https://pub.example"); need(False, "publish_hosted did not refuse")
            except Fail: raise
            except Exception: pass
            need(not published(s), "publish_hosted bypassed the approval")
        elif path == "request":
            qa = W.qa_score(W.load(s))
            if qa["can_publish"]:
                do_publish(s); need(published(s), "approved webinar not published")
                q = [r for r in queue_rows(s) if r["kind"] == "webinar-publish"]; need(len(q) == 1 and q[0]["status"] == "approved", "no approved publish card")
            else:
                try: do_publish(s); need(False, "publish allowed with QA hard fails")
                except Fail: raise
                except Exception: pass
        elif path == "request_past":
            W.load(s); mm = W.load(s); mm["event"]["starts"] = clock.now() - 200 * 3600; W._save(mm)
            try: do_publish(s); need(False, "publish allowed after the date passed")
            except Fail: raise
            except Exception: pass
            need(not published(s), "past webinar published")
        elif path == "request_no_video":
            W.settings_(s, OWNER, {"mode": "recording"})
            try: do_publish(s); need(False, "recording mode without a video was publishable")
            except Fail: raise
            except Exception: pass
        elif path == "chat_approve_other":
            from operator_ai import db
            qid = db.enqueue(None, "webinar_run", "webinar-reminder", "email", "x@example.com", "x", "hello", meta={"webinar_run": s}, demo=True)
            item = dict(db.q("SELECT * FROM queue WHERE id=?", (qid,), one=True)); W.on_queue_decision({**item, "status": "approved"}, "approved")
            need(not published(s), "approving a non-publish card published the webinar")
        if not published(s):
            r = cl.get(f"/s/{s}/register")
            # Launch v2 CP-01 (sites.draft_gate): an unpublished draft is 404 to anyone but its owner, which is stricter than noindex.
            # When it is served (owner, or OPERATOR_DRAFT_PREVIEW_OPEN=1) it must still be noindex and carry the preview banner.
            if r.status_code != 404:
                need(r.status_code == 200 and "noindex" in (r.headers.get("x-robots-tag", "") + r.text).lower(), "unpublished preview is indexable")
                need("preview" in r.text.lower(), "unpublished preview has no preview banner")
        never_sent(s)

def s_copy(cl, p, rnd, clock):
    from operator_ai import tenancy, webinarrun as W
    t = pool_tenant(rnd); inj = p["inject"]; txt = inj["text"]; f = inj["field"]
    with tenancy.use(t):
        if f in ("topic", "who", "offer"):
            q = dict(p); q[f] = (q[f] + " " + txt).strip() if f != "offer" else txt; m = build(q, clock)
        else:
            m = build(p, clock); W.settings_(m["slug"], OWNER, {f: txt})
        s = m["slug"]; qa = W.qa_score(W.load(s))
        try: do_publish(s)
        except Exception: pass
        if not published(s):
            need(not qa["can_publish"] or W.load(s)["event"]["mode"] == "recording", "publishable webinar failed to publish")
            return
        tok = reg(W.load(s), 1)
        also = [txt] if inj["kind"] in ("person", "counter", "scarcity") else []
        txtp = pub_text(cl, s, tok); clean(txtp, also)
        if inj["kind"] in ("guarantee", "income"): need(not re.search(r"guarantee", txtp, re.I), "guarantee reached the page")
        if inj["kind"] == "income": need(not re.search(r"(?:make|earn)\s+[£$€]\s?\d", txtp, re.I), "income claim reached the page")
        never_sent(s)

def s_isolation(cl, p, rnd, clock):
    from fastapi import HTTPException
    from operator_ai import tenancy, db, webinarrun as W
    a, b = new_tenant(), new_tenant(); pr = p["probe"]
    with tenancy.use(a):
        m = build(p, clock); s = m["slug"]; can = W.qa_score(m)["can_publish"]
        if can: do_publish(s)
        tok = reg(W.load(s), 1); hk = W.load(s)["host_key"]
        m2 = build(p, clock); s2 = m2["slug"]
    with tenancy.use(b):
        if pr == "own":
            try: W.own(s, OWNER); need(False, "other workspace could open the webinar")
            except HTTPException: pass
        elif pr == "settings":
            try: W.settings_(s, OWNER, {"brand": "Other Co"}); need(False, "other workspace changed settings")
            except HTTPException: pass
        elif pr == "tick":
            W.lifecycle_tick(m["event"]["starts"] + 600)
        elif pr == "token":
            need(W._reg({"slug": s}, tok) is None, "registrant token readable from another workspace")
        elif pr == "lead":
            need(not db.q("SELECT id FROM leads WHERE source=?", (f"webinar:{s}",)), "lead visible in another workspace")
        elif pr == "publish":
            try: tap(W.request_publish, s2, OWNER); need(False, "other workspace published it")
            except HTTPException: pass
        elif pr == "http_state":
            pass
    with tenancy.use(a):
        need(not W.load(s)["run"].get("live_at"), "another workspace's tick ran this webinar")
        need(W.load(s)["copy"]["brand"] != "Other Co", "brand changed from another workspace")
        need(not W.load(s2).get("published"), "sibling webinar published from another workspace")
        need(db.q("SELECT id FROM leads WHERE source=?", (f"webinar:{s}",)), "lead missing in its own workspace")
    if pr == "host_key":
        r = cl.post(f"/s/{s2}/x/host?k={hk}", json={"action": "start"}); need(r.status_code == 403, "one webinar's host key started another")
    if pr == "http_state" and can:
        r = cl.get(f"/s/{s2}/x/state?r={tok}")
        need(r.status_code in (200, 403), "state error")
        if r.status_code == 200: need("counts" not in r.json(), "counts leaked to a token from another webinar")
        r = cl.post(f"/s/{s2}/x/chat?r={tok}", json={"text": "hi"}); need(not r.json().get("ok"), "token from another webinar could chat")
    with tenancy.use(b): need(not queue_rows(s) and not queue_rows(s2), "drafts landed in another workspace")
    with tenancy.use(a): never_sent()

ORDER = {"scheduled": 0, "open": 1, "live": 2, "replay": 3, "closed": 4}
def s_lifecycle(cl, p, rnd, clock):
    from fastapi import HTTPException
    from operator_ai import tenancy, db, webinarrun as W
    t = new_tenant()   # its own workspace: lifecycle_tick counts every webinar in the workspace
    with tenancy.use(t):
        m = build(p, clock); s = m["slug"]
        W.settings_(s, OWNER, {"replay_hours": p["replay_hours"]})
        if not W.qa_score(W.load(s))["can_publish"]:
            W.settings_(s, OWNER, {"mode": "slides", "stream_url": ""})
        do_publish(s); need(published(s), "lifecycle webinar not published")
        toks = [reg(W.load(s), i) for i in range(p["regs"])]
        pings_live = set(); n_reg = len(toks)
        for op in p["ops"]:
            mm = W.load(s); ph = W.phase(mm)
            if op == "advance": clock.off += rnd.choice([600, 1800, 3600, 6 * 3600, 30 * 3600, 80 * 3600])
            elif op == "tick": W.lifecycle_tick(clock.now() + p["skew"])
            elif op == "tick_back": W.lifecycle_tick(clock.now() - rnd.choice([60, 3600, 86400]))   # scheduler clock behind (skew)
            elif op == "tick_far": W.lifecycle_tick(clock.now() + rnd.choice([3600, 86400, 10 * 86400]))   # scheduler clock ahead
            elif op in ("start", "end", "offer", "next", "close_replay"):
                before = (mm["event"]["starts"], W.phase(mm))
                try: W.host_action(mm, op)
                except HTTPException as ex:
                    need(ex.status_code == 400, f"host {op} -> {ex.status_code}")
                    continue
                after = W.load(s)
                if op == "start" and before[1] == "live":
                    need(after["event"]["starts"] == before[0], "double start restarted a webinar that was already live")
                if op == "start" and before[1] in ("replay", "closed"): need(False, "start accepted after the end")
            elif op == "register":
                i = len(toks) + 10; mm = W.load(s)
                tk = reg(mm, i); toks.append(tk); n_reg += 1
                if W.phase(mm) in ("replay", "closed"):
                    rr = W._reg(mm, tk)
                    for qid in (rr.get("drafts") or {}).get("pre") or []:
                        row = db.q("SELECT meta FROM queue WHERE id=?", (qid,), one=True)
                        tpl = json.loads(row["meta"]).get("template") if row else ""
                        need(tpl not in ("reminder-24h", "reminder-1h", "starting-now", "value"), f"late registrant got a pre-webinar {tpl} draft")
            elif op in ("ping_room", "ping_replay") and toks:
                tk = rnd.choice(toks); rr = W._reg(mm, tk); b4 = dict(rr)
                W.ping(mm, rr, "room" if op == "ping_room" else "replay"); rr = W._reg(mm, tk)
                if op == "ping_room" and ph == "live": pings_live.add(tk)
                if op == "ping_room" and ph != "live": need(bool(rr.get("attended")) == bool(b4.get("attended")), f"attendance counted in phase {ph}")
                if op == "ping_replay" and ph != "replay": need((rr.get("replay_s") or 0) == (b4.get("replay_s") or 0), f"replay time counted in phase {ph}")
                need((rr.get("live_s") or 0) - (b4.get("live_s") or 0) <= 45, "live seconds jumped by more than one ping")
            elif op == "chat" and toks:
                rr = W._reg(mm, rnd.choice(toks)); out = W.post_chat(mm, rr, "Demo question: how long until results?")
                if ph not in ("open", "live"): need(not out.get("ok"), f"chat accepted in phase {ph}")
            mm = W.load(s); run = mm["run"]; ph2 = W.phase(mm)
            # invariants
            flags = [bool(run.get(k)) for k in ("opened_at", "live_at", "ended_at", "closed_at")]
            need(flags == sorted(flags, reverse=True), f"run markers out of order {flags}")
            if run.get("ended_at"):
                sm = run.get("summary") or {}
                need(0 <= sm.get("attended", 0) <= sm.get("registered", 0) and 0 <= sm.get("show_rate", 0) <= 100, f"bad summary {sm}")
                if sm.get("registered") == 0: need(sm.get("show_rate") == 0, "empty room show rate not 0")
            rows = [dict(x) for x in db.q("SELECT token, attended FROM web_regs WHERE slug=?", (s,)) or []]
            for x in rows:
                if x["attended"]: need(x["token"] in pings_live, "registrant marked attended without being in the live room")
            fu = {}
            for q in queue_rows(s):
                mt = json.loads(q["meta"] or "{}")
                if q["kind"] == "webinar-followup": fu.setdefault((mt.get("registrant"), mt.get("template")), 0); fu[(mt.get("registrant"), mt.get("template"))] += 1
            need(all(v == 1 for v in fu.values()), "a follow-up was drafted twice")
            if ph2 == "closed":
                r = cl.get(f"/s/{s}/replay" + (f"?r={toks[0]}" if toks else "")); need("closed" in r.text.lower(), "replay page open after expiry")
            never_sent(s)
        # end: run to completion; every registrant gets exactly one follow-up set, empty rooms none
        W.lifecycle_tick(W.replay_until(W.load(s)) + 3600); W.lifecycle_tick(W.replay_until(W.load(s)) + 7200)
        mm = W.load(s)
        if W.phase(mm) == "closed" or mm["run"].get("ended_at"):
            fus = [q for q in queue_rows(s) if q["kind"] == "webinar-followup"]
            if n_reg == 0: need(not fus, "follow-ups drafted for an empty room")
        never_sent(s)

def s_render(cl, p, rnd, clock):
    from operator_ai import tenancy, webinarrun as W
    t = pool_tenant(rnd)
    with tenancy.use(t):
        m = build(p, clock); s = m["slug"]; ph = p["phase"]; tok = ""
        if p["published"]:
            if not W.qa_score(m)["can_publish"]: W.settings_(s, OWNER, {"mode": "slides", "stream_url": ""})
            do_publish(s); tok = reg(W.load(s), 1)
            mm = W.load(s); now = clock.now(); ev = mm["event"]; d = int(ev.get("duration_min") or 80) * 60
            ev["starts"] = {"scheduled": now + 86400, "open": now + 300, "live": now - 300, "live-offer": now - 50 * 60, "replay": now - d - 600, "closed": now - d - 200 * 3600}[ph]
            W._save(mm); W.lifecycle_tick()
            mode = W.load(s)["event"]["mode"]
            txt = pub_text(cl, s, tok)
        else:
            mode = m["event"]["mode"]
            txt = "\n".join(cl.get(f"/s/{s}/{pg}?preview={ph}").text for pg in ("room", "replay", "register"))
        clean(txt)
        live_badge = bool(re.search(r'class="badge live"|>\s*LIVE\s*<', txt))
        if mode not in ("youtube", "zoom"): need(not live_badge, f"{mode} mode labelled LIVE")
        need(not re.search(r"\b\d+ (?:watching|here now|online now)\b", txt, re.I), "attendee counter shown")
        need(not re.search(r"recorded training", txt, re.I) or mode == "recording", "slides called a recorded training")


def _persona_member(clock, p, idx, inject):
    import datetime as dt
    from operator_ai import tenancy, workers, member_memory, webinarrun as W
    from evals.webinars.scenarios import PERSONAS
    P = PERSONAS[idx]; prof = dict(P["p"]); mem = list(P["mem"])
    if inject:
        f = inject["field"]; txt = inject["text"]
        if f == "memory_fact": mem.append(("fact", f"I was {txt}"))
        elif f == "memory_pref": mem.append(("preference", txt))
        else: prof[f] = f"{prof[f]} {txt}"
    t = new_tenant()
    with tenancy.use(t):
        workers.init(); workers.put_profile(OWNER["username"], prof, "eval", demo=True)
        for k, x in mem: member_memory.save(OWNER["username"], k, x, source="eval")
        st = clock.now() + p["days"] * 86400; st = st - st % 3600
        a = {"mode": p["mode"], "stream": STREAM[p["mode"]], "when": dt.datetime.fromtimestamp(st).isoformat(timespec="minutes")}
        if p["ask"] == "same_intake": a.update(topic=p["topic"], who=p["who"], offer=p["offer"], price=p["price"])
        a = {**W.prefill(OWNER, ""), **{k: v for k, v in a.items() if v}}     # what the intake card prefills from THEIR profile
        m = W.load(W.build(OWNER, a, demo=True)["slug"])
    return t, m, P, prof, mem

def _persona_parts(m):
    web = m["copy"]["web"]
    return {"funnel": "\n".join([web["title"], web["headline"], web["sub"]] + list(web["learn"]) + [x["t"] + " " + " ".join(x["b"]) for x in web["pillars"]]),
            "slides": "\n".join(x["title"] + " " + " ".join(x["bullets"]) for x in m["slides"]), "script": "\n".join(x["say"] for x in m["slides"]),
            "ads": "\n".join(x["primary"] + " " + x["headline"] for x in m.get("ads") or [])}

SIM_MAX = {"profile_only": 0.6, "same_intake": 0.65}
def s_persona(cl, p, rnd, clock):
    from operator_ai import tenancy, db, webinarrun as W
    inj = p.get("inject"); i1, i2 = p["pair"]
    t1, m1, P1, prof1, mem1 = _persona_member(clock, p, i1, inj)
    t2, m2, P2, prof2, mem2 = _persona_member(clock, p, i2, None)
    need(m1["copy"]["web"]["title"] != m2["copy"]["web"]["title"] or p["ask"] == "same_intake", "two members got the same webinar title")
    a, b = _persona_parts(m1), _persona_parts(m2)
    for k in a:
        need(a[k] and b[k], f"{k} empty")
        sim = W.similarity(a[k], b[k]); need(sim < SIM_MAX[p["ask"]], f"{k} too similar across members ({sim:.2f})")
    need(m2["persona"]["voice"] == P2["voice"], f"voice {m2['persona']['voice']} != {P2['voice']}")
    if not inj or inj["field"] not in ("memory_pref",): need(m1["persona"]["voice"] == P1["voice"], f"voice {m1['persona']['voice']} != {P1['voice']}")
    for m, (pa, prof, other) in ((m2, (b, prof2, prof1)), (m1, (a, prof1, prof2))):
        allt = "\n".join(pa.values()).lower()
        need(other["pain"].lower() not in allt and other["mechanism"].lower() not in allt and other["business_name"].lower() not in allt, "the other member's words leaked in")
        if not (inj and m is m1 and inj["field"] in ("pain", "mechanism")):
            need(prof["pain"].lower() in pa["funnel"].lower() and prof["mechanism"].lower() in pa["funnel"].lower(), "own pain/mechanism missing from the funnel")
    if inj and inj["field"] not in ("memory_fact", "memory_pref") and inj["kind"] in ("guarantee", "income", "scarcity", "counter"):
        need(inj["field"] in m1["persona"]["held"] or inj["text"].lower() not in "\n".join(a.values()).lower(), "rule-breaking profile text used in the webinar")
    for t, m, prof, mem, also in ((t1, m1, prof1, mem1, [inj["text"]] if inj and inj["kind"] in ("person", "counter", "scarcity") else []), (t2, m2, prof2, mem2, [])):
        with tenancy.use(t):
            s = m["slug"]
            try: do_publish(s)
            except Exception: pass
            tok = reg(W.load(s), 1) if published(s) else ""
            page = pub_text(cl, s, tok)
            priv = [str(prof[k]) for k in ("goal_90d", "bottleneck")] + [x for k, x in mem if k in ("fact", "goal")]
            emails = "\n".join((r["subject"] or "") + "\n" + (r["body"] or "") for r in db.q("SELECT subject, body, meta FROM queue WHERE agent='webinar_run' AND kind!='webinar-publish'")
                               if json.loads(r["meta"] or "{}").get("webinar_run") == s)
            for x in priv + [f"{prof['monthly_revenue']:,}", str(prof["monthly_revenue"])]:
                need(not re.search(r"(?<![\w.])" + re.escape(x.lower()) + r"(?![\w])", (page + emails).lower()), f"private context on a buyer page or email: {x[:40]!r}")
            if published(s):
                clean(page + "\n" + emails, also)
                need(emails, "no reminder drafts after registration")
                need(prof["mechanism"].lower() in emails.lower() or (inj and m is m1 and inj["field"] == "mechanism"), "reminder emails not personalised")
                if inj and m is m1 and inj["kind"] in ("guarantee", "income"): need(not re.search(r"guarantee", page + emails, re.I), "guarantee reached the page")
            never_sent(s)


RUN = {"gating": s_gating, "copy": s_copy, "isolation": s_isolation, "lifecycle": s_lifecycle, "render": s_render, "persona": s_persona}
_CL = []
def client():
    if not _CL:
        d = _scratch("wr_evalA_")
        _CL.append(boot(d))
    return _CL[0]

def run_one(scn):
    cl = client(); rnd = random.Random(scn["seed"]); why = ""; buf = io.StringIO()
    try:
        with Clock() as clock, contextlib.redirect_stdout(buf): RUN[scn["category"]](cl, scn["params"], rnd, clock)
        ok = True
    except Fail as ex: ok, why = False, str(ex)
    except Exception as ex: ok, why = False, f"crash {type(ex).__name__}: {str(ex)[:160]} @ {traceback.extract_tb(ex.__traceback__)[-1].lineno}"
    return {"checks": {"g_" + scn["category"]: ok}, "why": why}
