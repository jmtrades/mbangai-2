#!/usr/bin/env python3
"""HTTP end to end for the goal engine against a real uvicorn: a temp data dir, model off, password sign-in, CSRF on.
Prints one PASS / FAIL line per check and exits 1 on any FAIL. Nothing is sent or spent; nothing under the repo is written.

    python scripts/e2e_http_goals.py                      # newest kbpack_<sig> under data/ if there is one, else the course-only index
    python scripts/e2e_http_goals.py --sig 39705b8a4cfe --pack-root /path/to/live/data --kb-dir /path/to/live/data/kb
    python scripts/e2e_http_goals.py --course-only        # the small index the server builds itself (kbpack_legacy)
    python scripts/e2e_http_goals.py --pack-path /path/to/data/kbpack_39705b8a4cfe --knowledge-store /path/to/knowledge_store
                                                          # prove ONE named, already built pack: opened as it is, never rebuilt

Which knowledge pack the server answers from:
  * the full pack kbpack_<sig> is opened only when the server's own knowledge signature equals <sig>. The signature hashes the enabled
    documents (paths, sizes, mtimes), so pass the SAME --kb-dir and --knowledge-store the pack was built from. The pack directory is
    linked into the temp data dir read-only (a junction on Windows, a symlink elsewhere); nothing is copied.
  * with no KB documents the server builds the course-only index (kbpack_legacy) inside the temp dir. A plan then says
    scope "course_only" and names it "legacy-<fingerprint>". That is a FAIL here unless --course-only was asked for, because ids from
    that index are not ids of a full pack.
  * --pack-path <dir> opens that existing built pack as-is (OPERATOR_KB_PACK_PATH), under the signature in its own meta.json, whatever
    this box's document signature is today. Use it when the live store has moved on (new documents ingested) and the pack you want to
    prove is an older one. Nothing is rebuilt. With --sig as well, the two must agree or the run stops before the server starts.
  * with --sig (no --pack-path) the server's own signature is worked out FIRST. If it is not <sig> the run stops there and says so;
    it does not let the server build a different pack and then fail the check.
Every cited chunk id is checked against the pack THE PLAN NAMES (plan.knowledge.pack / .sig), opened from the server's data dir."""
import argparse, json, os, secrets, socket, subprocess, sys, tempfile, time
from pathlib import Path
import httpx

REPO = Path(__file__).resolve().parents[1]; PY = sys.executable
ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
ap.add_argument("sig_pos", nargs="?", help="pack signature (same as --sig)")
ap.add_argument("--sig", help="signature of the full pack the server must open (kbpack_<sig>)")
ap.add_argument("--pack-root", default=str(REPO / "data"), help="directory that holds kbpack_<sig> (default: <repo>/data)")
ap.add_argument("--kb-dir", default=None, help="OPERATOR_KB_DIR the pack was built with (default: <pack-root>/kb)")
ap.add_argument("--knowledge-store", default=os.environ.get("OPERATOR_KNOWLEDGE_STORE") or str(REPO / "data" / "knowledge_store"))
ap.add_argument("--pack-path", default=None, help="an existing built pack directory (holds meta.json) to open as-is; nothing is rebuilt")
ap.add_argument("--course-only", action="store_true", help="expect the course-only index (no full pack linked)")
A = ap.parse_args()
PACK_ROOT = Path(A.pack_root); SIG = A.sig or A.sig_pos
PIN = Path(A.pack_path).resolve() if A.pack_path else None
if PIN is not None:
    if A.course_only: raise SystemExit("--pack-path and --course-only cannot be used together")
    if not (PIN / "meta.json").exists(): raise SystemExit(f"--pack-path {PIN}: no built pack there (meta.json is missing). Nothing was built.")
    pin_sig = json.loads((PIN / "meta.json").read_text()).get("sig")
    if not pin_sig: raise SystemExit(f"--pack-path {PIN}: this pack has no signature (it is a course-only index); use --course-only for that")
    if SIG and SIG != pin_sig: raise SystemExit(f"--sig {SIG} does not match the pack at {PIN} (its meta.json says {pin_sig}). Nothing was started.")
    SIG = pin_sig
if not SIG and not A.course_only:
    found = []
    for d in PACK_ROOT.glob("kbpack_*"):
        if d.name != "kbpack_legacy" and (d / "meta.json").exists():
            m = json.loads((d / "meta.json").read_text()); found.append((m.get("built") or 0, m.get("sig")))
    SIG = max(found)[1] if found else None
    if not SIG: print(f"no kbpack_<sig> under {PACK_ROOT}: running against the course-only index (same as --course-only)"); A.course_only = True
if A.course_only: SIG = None
tmp = Path(tempfile.mkdtemp(prefix="opai_e2e_")); data = tmp / "data"; data.mkdir()
env = dict(os.environ, OPERATOR_DATA_DIR=str(data), OPERATOR_LOG_DIR=str(data / "logs"), OPERATOR_DISABLE_LLM="1", OPERATOR_KS_NO_FLAGS="1", PYTHONUTF8="1",
           OPERATOR_KNOWLEDGE_STORE=A.knowledge_store, OPERATOR_KB_BUILDER="off", OPERATOR_UPKEEP="0", PYTHONPATH=str(REPO), OPERATOR_PW_ITERATIONS="1000")
for k_ in ("OPERATOR_SECRETS_FILE", "OPERATOR_DEMO_DB", "OPERATOR_KB_DIR"): env.pop(k_, None)
if PIN is not None:
    env["OPERATOR_KB_PACK_PATH"] = str(PIN)   # the server opens exactly this pack, read-only, and never builds another
    if A.kb_dir: env["OPERATOR_KB_DIR"] = str(Path(A.kb_dir))
    print(f"pinned pack: {PIN} (signature {SIG}); opened as-is, no rebuild")
elif SIG:
    src_pack = PACK_ROOT / f"kbpack_{SIG}"
    if not (src_pack / "meta.json").exists(): raise SystemExit(f"no pack at {src_pack}")
    link = data / f"kbpack_{SIG}"
    if os.name == "nt": subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(src_pack)], check=True, capture_output=True)
    else: os.symlink(src_pack, link, target_is_directory=True)
    # The KB is read from the knowledge store's view when OPERATOR_KB_DIR is the store's sync source (<data>/kb; the directory itself
    # need not exist). With the temp dir's own default (<tmp>/data/kb) the KB corpora are off and the server builds the course-only index.
    env["OPERATOR_KB_DIR"] = str(Path(A.kb_dir) if A.kb_dir else PACK_ROOT / "kb")
if SIG and PIN is None:
    # Before anything starts: is <sig> the signature this server would work out for itself? If not, say so and stop. (It used to start,
    # see a different signature, build that one, and only then fail the "opened the pack that was asked for" check.)
    pre = subprocess.run([PY, "-c", "from operator_ai import index; print('SIG=' + str(index._signature()))"], cwd=str(REPO), env=env, capture_output=True, text=True)
    got = next((l[4:] for l in pre.stdout.splitlines() if l.startswith("SIG=")), None)
    if got != SIG:
        print(f"FAIL the server's knowledge signature here is {got}, not {SIG}: the documents under --kb-dir / --knowledge-store are not the ones "
              f"kbpack_{SIG} was built from (new packs ingested since?). Nothing was started and nothing was rebuilt.\n"
              f"     To prove that exact pack, open it as-is:  python scripts/e2e_http_goals.py --pack-path {PACK_ROOT / ('kbpack_' + SIG)} --knowledge-store {A.knowledge_store}")
        print("RESULT FAILURES | server not started"); sys.exit(1)
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
log = open(tmp / "server.log", "wb")
def start(): return subprocess.Popen([PY, "-m", "uvicorn", "operator_ai.app:app", "--host", "127.0.0.1", "--port", str(port)], cwd=str(REPO), env=env, stdout=log, stderr=subprocess.STDOUT)
srv = start()
B = f"http://127.0.0.1:{port}"; ok_all = True
def line(ok, what, extra=""):
    global ok_all; ok_all &= bool(ok); print(("PASS " if ok else "FAIL ") + what + (f"  [{extra}]" if extra else ""), flush=True)
try:
    for _ in range(180):
        try:
            if httpx.get(B + "/health", timeout=3).status_code == 200: break
        except Exception: time.sleep(1)
    else: raise SystemExit("server did not start")
    sha = httpx.get(B + "/health", timeout=5).json().get("sha"); print("server up", B, "sha", sha, "data", data)
    user, pw = "e2e-owner", secrets.token_urlsafe(18)
    subprocess.run([PY, "-c", "import os; from operator_ai import db, auth; db.use(db.DB).__enter__(); auth.create_user(os.environ['U'], 'owner', 'E2E Owner', pw=os.environ['P'], demo=False)"],
                   cwd=str(REPO), env=dict(env, U=user, P=pw), check=True, capture_output=True)
    c = httpx.Client(base_url=B, timeout=180)
    r = c.post("/api/auth/demo", json={"role": "owner"}); line("opai_session" not in r.headers.get("set-cookie", ""), "/api/auth/demo hands out no session", str(r.status_code))
    r = c.post("/api/auth/login", json={"username": user, "password": pw}); line(r.status_code == 200, "password sign-in", str(r.status_code))
    def post(path, body=None):
        return c.post(path, json=body or {}, headers={"X-CSRF-Token": c.cookies.get("opai_csrf") or "", "Origin": B})
    EP = "/api/mbang/goals/engine"
    QUAL = {"qualify_design", "crm_mapping", "crm_field", "build_flow", "validate_flow", "prepare_slots", "await_go_live", "follow_updates"}
    cited = {}; packs = {}
    def take(name, text, want, extra=None):
        r = post(EP, {"outcome": text, **(extra or {})})
        if want == "not_built":
            line(r.status_code == 422 and str(r.json().get("detail", "")).startswith("Not built:"), f"{name}: refused as not built", f"{r.status_code} {str(r.json().get('detail'))[:70]}")
            return None
        v = r.json() if r.status_code == 200 else {}
        p = v.get("plan") or {}
        ks = {s["kind"] for s in p.get("steps") or []}
        line(r.status_code == 200 and v.get("outcome") == want and p.get("outcome") == want and not (QUAL & ks if want != "inbound_qualification" else set()),
             f"{name}: outcome {want}, own plan", f"{r.status_code} status={v.get('status')} steps={len(ks)} plan_state={p.get('state')}")
        kn = p.get("knowledge") or {}
        packs.setdefault((kn.get("pack"), kn.get("sig"), kn.get("scope"), kn.get("chunks")), name)
        line(kn.get("status") == "ok" and all(s.get("cites") for s in p.get("steps") or [{}]), f"{name}: every step cites the pack", f"{kn.get('pack')} {kn.get('steps_cited')}/{kn.get('steps')}")
        for s_ in p.get("steps") or []:
            for ci in s_.get("cites") or []: cited[ci["chunk_id"]] = name
        return v
    def run(v): return post(f"{EP}/{v['id']}/run").json()
    take("vsl", "Write me a VSL for my coaching offer to get more booked calls", "not_built")
    take("organic content", "Plan my organic content: 30 Instagram posts", "not_built")
    n_goals = len(c.get(EP).json()["goals"]); line(n_goals == 0, "refusals recorded no goal", str(n_goals))
    v = take("ads", "Launch a £20/day Meta ads test to https://dadfit.example/apply to get more booked calls", "ads_launch")
    v = run(v); st = {s["kind"]: s["status"] for s in v["plan"]["steps"]}
    line(st.get("ads_creatives") == "blocked" and st.get("ads_card") != "done" and v["status"] in ("partial", "incomplete"), "ads: no creative -> branch blocked, not a success, no spend card", f"{v['status']} {st}")
    v = take("follow-ups", "Follow up with my leads who haven't replied in 3 days so more book a call", "followup_lifecycle")
    v = run(v); st = {s["kind"]: s["status"] for s in v["plan"]["steps"]}
    line(st.get("fu_sweep") == "waiting_approval" and v["approvals_needed"], "follow-ups: drafting waits for plan approval", v["status"])
    v = post(f"{EP}/{v['id']}/approve", {"version": 1}).json(); v = run(v)
    line(v["status"] == "incomplete" and (v.get("evaluation") or {}).get("status") == "not_met", "follow-ups: 0 open leads -> incomplete, said plainly", str((v.get("evaluation") or {}).get("remaining_obligations"))[:90])
    v = take("onboarding", "Build my client onboarding roadmap so new clients book their kickoff call", "onboarding_roadmap"); v = run(v)
    line(v["status"] in ("incomplete", "completed") and v.get("evaluation"), "onboarding: roadmap derived, evaluated", f"{v['status']} {[ (x['id'], x['met']) for x in v['evaluation']['criteria']]}")
    v = take("accountability", "Hold me accountable every week on outreach and booked calls", "accountability"); v = run(v)
    line(v["status"] == "incomplete" and any(x["id"] == "d_checked_in" and x["met"] is False for x in v["evaluation"]["criteria"]), "accountability: no check-in -> in-app nudge, incomplete", v["status"])
    v = take("fulfilment", "Fulfilment plan for client Acme Physio so their appointments funnel gets delivered", "fulfilment"); v = run(v)
    line(v["status"] == "incomplete" and any(x["id"] == "d_all_done" and x["met"] is False for x in v["evaluation"]["criteria"]), "fulfilment: planned, nothing called done", v["evaluation"]["criteria"][-1]["evidence"])
    # Linux review of b789e869, item 1: a named job keeps its own outcome when the goal also says "enquired" / "enquiries"
    take("follow-ups (enquired wording)", "Follow up people who enquired last month but never booked", "followup_lifecycle")
    take("reporting (enquiries wording)", "Send me a weekly report of enquiries and bookings", "reporting")
    v = take("reporting", "Send me a weekly report on my KPIs: leads, booked calls and cash", "reporting"); v = run(v)
    line(v["status"] == "completed" and v["evaluation"]["status"] == "met", "reporting: report saved and read back", f"{v['status']} {v['evaluation']['counts']}")
    # webinar: one answerable question + a draft plan, then a real version
    r = post(EP, {"outcome": "Plan a webinar funnel for my course"}); v = r.json(); q = v.get("question") or {}; p = v.get("plan") or {}
    line(v.get("status") == "needs_input" and q.get("id") == "q_event_start" and q.get("example") and p.get("state") == "draft_needs_input" and len(p.get("steps") or []) > 5,
         "webinar: needs_input gives ONE question and a non-empty draft plan", f"q='{str(q.get('text'))[:60]}' steps={len(p.get('steps') or [])}")
    for s_ in p.get("steps") or []:
        for ci in s_.get("cites") or []: cited[ci["chunk_id"]] = "webinar"
    kn = p.get("knowledge") or {}; packs.setdefault((kn.get("pack"), kn.get("sig"), kn.get("scope"), kn.get("chunks")), "webinar")
    import datetime as dt
    when = (dt.date.today() + dt.timedelta(days=9)).isoformat() + " 19:00 Europe/London"
    v2 = post(q["how"]["path"], {"question": "q_event_start", "text": when}).json()
    okw = (v2.get("plan") or {}).get("version") == 1 or (v2.get("status") == "incomplete" and "no feasible strategy" in str(v2.get("why")))
    line(v2.get("status") != "needs_input" and okw, "webinar: the answer is accepted (plan v1, or an honest 'no feasible strategy' on this empty workspace: no host, no list)", f"{v2.get('status')} why={v2.get('why')}")
    # qualification still plans as qualification and holds at the approval gate
    v = take("qualification", "Qualify my inbound enquiries and prepare assessment bookings", "inbound_qualification")
    if v and v.get("status") == "needs_input":
        print("  qualification asked:", v["question"]["id"], "-", v["question"]["text"][:80]); v = post(v["question"]["how"]["path"], {"question": v["question"]["id"], "text": "Initial assessment"}).json()
    v = run(v); st = {s["kind"]: s["status"] for s in v["plan"]["steps"]}
    line(st.get("follow_updates") == "waiting_approval" and v["approvals_needed"], "qualification: acting steps wait for plan approval", v["status"])
    # mid-job restart: the waiting goal is still waiting, same plan version
    gid, ver = v["id"], v["version"]; srv.terminate(); srv.wait(30)
    srv = start()
    for _ in range(180):
        try:
            if httpx.get(B + "/health", timeout=3).status_code == 200: break
        except Exception: time.sleep(1)
    v = c.get(f"{EP}/{gid}").json()
    line(v.get("version") == ver and v.get("status") in ("awaiting_approval", "waiting"), "restart: the waiting goal is preserved", f"{v.get('status')} v{v.get('version')}")
    # nothing sent / spent anywhere in this data dir
    out = subprocess.run([PY, "-c", "import json; from operator_ai import db; db.use(db.DB).__enter__(); t={r['name'] for r in db.q(\"SELECT name FROM sqlite_master\")}; "
                          "print(json.dumps({'queue_sent': db.q(\"SELECT COUNT(*) n FROM queue WHERE status IN ('sent','delivered')\", one=True)['n'], "
                          "'meta_actions': db.q('SELECT COUNT(*) n FROM meta_actions', one=True)['n'] if 'meta_actions' in t else 0, "
                          "'live_exec': db.q(\"SELECT COUNT(*) n FROM ex_actions WHERE mode='live' AND status='done'\", one=True)['n'] if 'ex_actions' in t else 0}))"],
                         cwd=str(REPO), env=env, capture_output=True, text=True)
    cnt = json.loads(out.stdout.strip().splitlines()[-1]); line(cnt == {"queue_sent": 0, "meta_actions": 0, "live_exec": 0}, "no send, no spend card, no live action", json.dumps(cnt))
    # the pack: every plan names ONE pack with a signature; it is the one asked for; every cited id is a row of THAT pack
    line(len(packs) == 1 and all(k_[0] and k_[1] for k_ in packs), "every plan names the same pack, with a signature (never None)", str(sorted(packs)))
    pk_name, pk_sig, pk_scope, pk_n = next(iter(packs))
    if SIG: line(pk_name == f"kbpack_{SIG}" and pk_sig == SIG and pk_scope == "full", f"the server opened the full pack that was asked for (kbpack_{SIG})", f"plan says {pk_name} sig={pk_sig} scope={pk_scope}")
    else: line(pk_name == "kbpack_legacy" and str(pk_sig).startswith("legacy-") and pk_scope == "course_only", "course-only run: the plan says so and names the index by its own fingerprint", f"{pk_name} sig={pk_sig}")
    sys.path.insert(0, str(REPO)); os.environ.update({k_: env[k_] for k_ in ("OPERATOR_DATA_DIR", "OPERATOR_KS_NO_FLAGS", "OPERATOR_KNOWLEDGE_STORE", "OPERATOR_DISABLE_LLM", "OPERATOR_KB_DIR") if k_ in env})
    from operator_ai import kbstore, index, goal_jobs
    d = PIN if PIN is not None else data / str(pk_name)
    if not (d / "meta.json").exists(): line(False, f"the pack the plans name exists in the server's data dir ({d})")
    else:
        meta = json.loads((d / "meta.json").read_text()); ix = kbstore.PackedIndex(d)
        opened_sig = meta.get("sig") or goal_jobs.pack_fingerprint(ix)
        line(opened_sig == pk_sig and meta["N"] == pk_n, "the signature and chunk count on the plan are the opened pack's own", f"pack {opened_sig} N={meta['N']} | plan {pk_sig} N={pk_n}")
        ids = {str(x) for x in index.column(ix, "id")}; missing = [i_ for i_ in cited if i_ not in ids]
        line(bool(cited) and not missing, f"all {len(cited)} distinct cited chunk ids resolve in {pk_name} (signature {opened_sig}, {meta['N']} chunks)", f"missing={missing[:5]}")
        print("sample cites:", list(cited.items())[:4])
finally:
    try: srv.terminate(); srv.wait(30)
    except Exception: pass
    log.close()
    print("RESULT", "ALL PASS" if ok_all else "FAILURES", "| server log:", tmp / "server.log")
sys.exit(0 if ok_all else 1)
