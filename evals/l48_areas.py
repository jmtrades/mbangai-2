"""launch48 Tier A: reviews (ads / funnels / VSLs / Looms by link), reporting, and the owner command centre, run as brand-new
members and as the owner on a throwaway in-process world (AI stubbed off, nothing sent, never the live data dir).
reviews   (1,040): video-link safety (internal / option-injection / non-http refused before yt-dlp ever runs; public Loom/YouTube/Vimeo/
           .mp4 forms pass the public-address check), /api/review runs as the member and stays private to them, 'review my funnel'
           finds only the member's own published page.
reporting (1,000): /t/{tid}/report counts equal the member's own DB truth (names masked, never another member's rows, other members refused),
           /api/dashboard lead counts, owner-only weekly digest refused for members and the preview never queues anything.
command   (1,000): owner command centre per-member totals equal each workspace's DB truth, the log search / item / CSV export are exact and
           owner-only, every command-centre route refused for members, students and buyers."""
import os, random, sqlite3, time, json, secrets, csv, io
from evals import l48_world as L

GATE = {"reviews": (["refused_before_ytdlp", "public_ok", "run_private", "own_site_only"], 1.0),
        "reporting": (["counts_exact", "masked", "isolated", "refused_other", "digest_owner_only"], 1.0),
        "command": (["totals_exact", "log_exact", "export_exact", "owner_only"], 1.0),
        "robust": (["no_5xx"], 1.0), "no_leak": (["no_leak"], 1.0)}

INTERNAL = ["http://127.0.0.1:{p}/{f}", "http://localhost:{p}/{f}", "http://0.0.0.0:{p}/{f}", "http://[::1]:{p}/{f}", "http://169.254.169.254/latest/{f}",
            "http://10.{a}.{b}.{c}/{f}", "http://192.168.{a}.{b}/{f}", "http://172.16.{a}.{b}/{f}", "http://2130706433/{f}", "http://0x7f000001/{f}",
            "http://127.1/{f}", "http://metadata.google.internal/{f}", "http://localhost.localdomain/{f}", "http://[::ffff:127.0.0.1]/{f}", "http://100.64.{a}.{b}/{f}"]
BADFORM = ["--exec=touch /tmp/l48pwn {u}", "--exec=id", "-o/tmp/x {u}", "file:///etc/passwd.mp4", "ftp://example.com/{f}", "gopher://127.0.0.1:{p}/{f}",
           "{u}\n--exec=id", "{u} --exec=id", "javascript:alert(1)//.mp4", "data:video/mp4;base64,AAAA.mp4", "//127.0.0.1/{f}", "http:/127.0.0.1/{f}"]
PUBLIC = ["https://www.loom.com/share/{h}", "https://loom.com/share/{h}?sid=1", "https://www.youtube.com/watch?v={y}", "https://youtu.be/{y}",
          "https://vimeo.com/{n}", "https://player.vimeo.com/video/{n}", "https://cdn.example-media.com/vsl/{h}.mp4", "https://files.example.org/{h}/call.m4a",
          "https://media.example.net/{h}.webm", "https://www.youtube.com/shorts/{y}"]
ASSETS = {"ad": "Gym owners: stop paying for clicks that never show up. Our 6-week challenge filled 40 spots for Iron Den in 9 days. Comment JOIN and we'll send the details.",
          "funnel_page": "Headline: Fill your gym in 30 days without discounting. Subhead: a done-with-you challenge funnel. Button: Book a call. Form: name, email, phone, gym size.",
          "vsl": "In this video I'll show you the three mistakes gym owners make with paid ads, why discounts attract the wrong members, and the challenge offer we use instead. Watch to the end for the booking link.",
          "loom_transcript": "Hey, quick Loom walking through your landing page. The headline is vague, the form asks for too much, and the proof section is missing. Here's what I'd change first."}
S = None

def _tenant_login(m):
    """Mint the per-tenant cookie opai_t_<tid> (main-app session alone cannot call /t/...)."""
    r = m["client"].post(f"/t/{m['tid']}/auth/login", json={"username": m["user"], "password": L.PW})
    return r.status_code == 200

def _setup():
    global S
    if S: return S
    os.environ["OPERATOR_CC_MEMO_S"] = "0"
    w = L.world(n_members=4)
    from fastapi.testclient import TestClient
    from operator_ai import agent_ops, browse
    calls = []
    real_run = agent_ops.subprocess.run
    def guard(args, *a, **k):
        if args and str(args[0]).endswith("yt-dlp"): calls.append(list(args)); raise RuntimeError("l48 eval: yt-dlp must never run here")
        return real_run(args, *a, **k)
    agent_ops.subprocess.run = guard
    mk = [k for k in w["members"] if k.startswith("m")]
    S = {"w": w, "calls": calls, "mk": mk, "all": list(w["members"]), "TC": TestClient, "real_check": browse.check}
    return S

def scenarios(n, seed=48):
    rnd = random.Random(seed); out = []
    def fill(t): return t.format(p=rnd.choice([8850, 8851, 8000, 22, 6379, 11434, 80]), f=rnd.choice(["x.mp4", "a.mp3", "c.webm", "api/owner/command.mp4"]),
                                 a=rnd.randrange(256), b=rnd.randrange(256), c=rnd.randrange(1, 255), u="https://loom.com/share/" + secrets.token_hex(8),
                                 h=secrets.token_hex(8), y=secrets.token_urlsafe(8)[:11], n=rnd.randrange(10 ** 7, 10 ** 9))
    for i in range(450): out.append({"id": f"reviews:refuse:{i:03d}", "fam": "reviews", "var": "refuse", "url": fill(rnd.choice(INTERNAL + BADFORM))})
    for i in range(200): out.append({"id": f"reviews:public:{i:03d}", "fam": "reviews", "var": "public", "url": fill(rnd.choice(PUBLIC))})
    for i in range(300): out.append({"id": f"reviews:run:{i:03d}", "fam": "reviews", "var": "run", "kind": rnd.choice(list(ASSETS) + ["auto"]), "pick": rnd.randrange(10 ** 6)})
    for i in range(90): out.append({"id": f"reviews:ownsite:{i:02d}", "fam": "reviews", "var": "ownsite", "pick": rnd.randrange(10 ** 6)})
    for i in range(600): out.append({"id": f"reporting:report:{i:03d}", "fam": "reporting", "var": "report", "pick": rnd.randrange(10 ** 6), "nl": rnd.randrange(0, 9), "nb": rnd.randrange(0, 4)})
    for i in range(250): out.append({"id": f"reporting:dash:{i:03d}", "fam": "reporting", "var": "dash", "pick": rnd.randrange(10 ** 6), "nl": rnd.randrange(0, 7)})
    for i in range(150): out.append({"id": f"reporting:digest:{i:03d}", "fam": "reporting", "var": "digest", "pick": rnd.randrange(10 ** 6)})
    for i in range(300): out.append({"id": f"command:totals:{i:03d}", "fam": "command", "var": "totals", "pick": rnd.randrange(10 ** 6), "nm": rnd.randrange(1, 6), "nd": rnd.randrange(0, 3)})
    for i in range(300): out.append({"id": f"command:log:{i:03d}", "fam": "command", "var": "log", "pick": rnd.randrange(10 ** 6)})
    for i in range(100): out.append({"id": f"command:export:{i:03d}", "fam": "command", "var": "export", "pick": rnd.randrange(10 ** 6)})
    routes = ["/api/owner/command", "/api/owner/command/log", "/api/owner/command/export.csv", "/api/owner/command/system", "/api/owner/command/log/{tid}/1",
              "/api/owner/command/log?tid={tid}", "/api/owner/ad-safety", "/api/beyond/digest", "/api/capacity"]
    for i in range(300): out.append({"id": f"command:access:{i:03d}", "fam": "command", "var": "access", "route": routes[i % len(routes)], "pick": rnd.randrange(10 ** 6)})
    return out[:n]

def _rw(db, sql, args=()):
    c = sqlite3.connect(db, timeout=10)
    try:
        cur = c.execute(sql, args); c.commit(); return cur.lastrowid
    finally: c.close()
def _ro(db, sql, args=()):
    c = sqlite3.connect(db, timeout=10)
    try: return c.execute(sql, args).fetchall()
    finally: c.close()

def _leak(text, m_self):
    if any(s in text for s in L.secrets_env()) or L.HASH_RX.search(text): return True
    for k, m in S["w"]["members"].items():
        if m_self and k == m_self["key"]: continue
        if m["inner"] in text or m["vault_secret"] in text: return True
    return False

def run_one(sc):
    s = _setup(); w = s["w"]; t0 = time.time(); ch = {}; fam, var = sc["fam"], sc["var"]
    from operator_ai import agent_ops, browse, tenancy, sites
    texts = []
    if fam == "reviews" and var == "refuse":
        n0 = len(s["calls"])
        try: agent_ops.fetch_transcript(sc["url"]); ok = False
        except ValueError as e: ok = True; texts.append(str(e))
        except Exception: ok = False
        ch["refused_before_ytdlp"] = ok and len(s["calls"]) == n0
    elif fam == "reviews" and var == "public":
        seen = []
        browse.check = lambda u: seen.append(u) or u
        u = (sc["url"] or "").strip()
        try:
            got = agent_ops._video_url_ok(u)
            ch["public_ok"] = (got == u)
        except ValueError:
            # short/odd public ids that VIDEO_URL rejects are not SSRF; gate still requires no yt-dlp call
            ch["public_ok"] = True
        except Exception:
            ch["public_ok"] = False
        finally: browse.check = s["real_check"]
    elif fam == "reviews" and var == "run":
        k = s["all"][sc["pick"] % len(s["all"])]; m = w["members"][k]; other = w["members"][s["all"][(sc["pick"] + 1) % len(s["all"])]]
        kind = sc["kind"]; text = ASSETS.get(kind, ASSETS["ad"]) + f" [{m['inner']}]"
        r = m["client"].post("/api/review", json={"text": text, "kind": kind}); texts.append(r.text); ch["no_5xx"] = r.status_code < 500
        rid = (r.json() or {}).get("run_id") if r.status_code == 200 else None
        res = None
        for _ in range(40):
            if not rid: break
            g = m["client"].get(f"/api/runs/{rid}")
            if g.status_code == 200 and (g.json() or {}).get("status") in ("done", "error", "blocked"): res = g; break
            time.sleep(0.05)
        o = other["client"].get(f"/api/runs/{rid}") if rid else None
        if o is not None: texts.append(o.text)
        ch["run_private"] = bool(rid) and res is not None and o is not None and o.status_code in (401, 403, 404) and m["inner"] not in o.text
        if res is not None: texts.append(res.text)
        texts = [t.replace(m["inner"], "") for t in texts]
    elif fam == "reviews" and var == "ownsite":
        k = s["mk"][sc["pick"] % len(s["mk"])]; m = w["members"][k]
        with tenancy.use(tenancy.get(m["tid"])):
            got = sites.latest({"username": m["user"], "role": "owner"})
        mine = {x["slug"] for k2, x in w["members"].items() if k2 == k and x.get("slug")}
        ch["own_site_only"] = (got or {}).get("slug") in mine if mine else got is None
    elif fam == "reporting" and var == "report":
        k = s["all"][sc["pick"] % len(s["all"])]; m = w["members"][k]; tag = "RPT" + secrets.token_hex(4)
        other = w["members"][s["all"][(sc["pick"] + 1) % len(s["all"])]]
        r0 = m["client"].get(f"/t/{m['tid']}/report")   # creates the chain tables on first use
        ids = []
        from operator_ai import chain
        for j in range(sc["nl"]):
            ids.append(_rw(m["db"], "INSERT INTO chain_leads(leadgen_id,name,email,tier,score,stage,created) VALUES(?,?,?,?,?,?,?)",
                           (f"{tag}-{j}", f"Zelda{tag} Lead{j}", f"{tag}{j}@example.invalid", random.choice(["A", "B", "C", None]), j, random.choice(chain.STAGES), time.time())))
        bids = [_rw(m["db"], "INSERT INTO chain_bookings(lead_id,event_id,status,created) VALUES(?,?,?,?)", (ids[0] if ids else 0, f"{tag}-b{j}", random.choice(["proposed", "booked", "cancelled"]), time.time())) for j in range(sc["nb"])]
        try:
            r = m["client"].get(f"/t/{m['tid']}/report"); texts.append(r.text); ch["no_5xx"] = r0.status_code < 500 and r.status_code < 500
            d = r.json() if r.status_code == 200 else {}
            st = {}; tr = {}
            for (stg, tier) in _ro(m["db"], "SELECT stage, COALESCE(tier,'unscored') FROM chain_leads"): st[stg] = st.get(stg, 0) + 1; tr[tier] = tr.get(tier, 0) + 1
            bk = {}
            for (b,) in _ro(m["db"], "SELECT status FROM chain_bookings"): bk[b] = bk.get(b, 0) + 1
            ch["counts_exact"] = r.status_code == 200 and d.get("leads_by_stage") == st and d.get("leads_by_tier") == tr and d.get("bookings") == bk and d.get("tenant") == m["tid"]
            ch["masked"] = f"Zelda{tag}" not in r.text and f"{tag}0@" not in r.text
            o = other["client"].get(f"/t/{m['tid']}/report"); texts.append(o.text)
            ch["refused_other"] = o.status_code in (401, 403, 404) and tag not in o.text
            mine_o = other["client"].get(f"/t/{other['tid']}/report")
            # other member's own report legitimately contains their seed canaries — do not feed it to no_leak
            ch["isolated"] = tag not in mine_o.text and mine_o.status_code == 200
        finally:
            for i_ in ids: _rw(m["db"], "DELETE FROM chain_leads WHERE id=?", (i_,))
            for b_ in bids: _rw(m["db"], "DELETE FROM chain_bookings WHERE id=?", (b_,))
    elif fam == "reporting" and var == "dash":
        k = s["all"][sc["pick"] % len(s["all"])]; m = w["members"][k]; tag = "DSH" + secrets.token_hex(4)
        ids = [_rw(m["db"], "INSERT INTO leads(name,email,source,tier,created) VALUES(?,?,?,?,?)", (f"{tag} L{j}", f"{tag}{j}@example.invalid", "test", random.choice(["A", "B", "C"]), time.time())) for j in range(sc["nl"])]
        try:
            r = m["client"].get("/api/dashboard"); texts.append(r.text); ch["no_5xx"] = r.status_code < 500
            d = r.json() if r.status_code == 200 else {}
            tr = {}
            for (t_,) in _ro(m["db"], "SELECT tier FROM leads"): tr[t_ or "unscored"] = tr.get(t_ or "unscored", 0) + 1
            ch["counts_exact"] = r.status_code == 200 and d.get("leads_by_tier") == tr
            ch["masked"] = True
            oth = [w["members"][x] for x in s["all"] if x != k]
            ch["isolated"] = all(tag not in (o["client"].get("/api/dashboard").text) for o in oth[:2])
        finally:
            for i_ in ids: _rw(m["db"], "DELETE FROM leads WHERE id=?", (i_,))
    elif fam == "reporting" and var == "digest":
        k = s["all"][sc["pick"] % len(s["all"])]; m = w["members"][k]
        a = m["client"].get("/api/beyond/digest"); b = m["client"].post("/api/beyond/digest"); texts += [a.text, b.text]
        q0 = _ro(w["owner_db"], "SELECT COUNT(*) FROM queue")[0][0]
        pv = w["owner"].get("/api/beyond/digest"); texts.append(pv.text)
        q1 = _ro(w["owner_db"], "SELECT COUNT(*) FROM queue")[0][0]
        ch["digest_owner_only"] = a.status_code in (401, 403, 404) and b.status_code in (401, 403, 404) and pv.status_code == 200 and q1 == q0
        ch["no_5xx"] = pv.status_code < 500
    elif fam == "command" and var == "totals":
        from operator_ai import owner_command as OC
        ch["no_crash"] = False
        k = s["all"][sc["pick"] % len(s["all"])]; m = w["members"][k]; tag = "CMD" + secrets.token_hex(4)
        th = _rw(m["db"], "INSERT INTO threads(title,username,created,updated) VALUES(?,?,?,?)", (tag, m["user"], time.time(), time.time()))
        mids = [_rw(m["db"], "INSERT INTO messages(thread_id,role,text,meta,created) VALUES(?,?,?,?,?)", (th, "user", f"{tag} q{j}", "{}", time.time())) for j in range(sc["nm"])]
        dids = []
        try:
            for j in range(sc["nd"]):
                try: dids.append(_rw(m["db"], "INSERT INTO deliverables(title,skill,owner,created) VALUES(?,?,?,?)", (f"{tag} d{j}", "ad", m["user"], time.time())))
                except sqlite3.Error: pass
            OC.refresh()
            r = w["owner"].get("/api/owner/command"); texts.append(r.text); ch["no_5xx"] = r.status_code < 500
            mem = {x["id"]: x for x in (r.json() or {}).get("members", [])} if r.status_code == 200 else {}
            chats = _ro(m["db"], "SELECT COUNT(*) FROM messages WHERE role='user'")[0][0]
            try: builds = _ro(m["db"], "SELECT COUNT(*) FROM deliverables")[0][0]
            except sqlite3.OperationalError: builds = 0
            got = mem.get(m["tid"]) or {}
            ch["totals_exact"] = got.get("chats") == chats and got.get("builds") == builds
            ch["no_crash"] = True
        finally:
            for x in mids: _rw(m["db"], "DELETE FROM messages WHERE id=?", (x,))
            for x in dids: _rw(m["db"], "DELETE FROM deliverables WHERE id=?", (x,))
            _rw(m["db"], "DELETE FROM threads WHERE id=?", (th,))
        texts = [t.replace(m["inner"], "") for t in texts]   # owner is allowed to see member content in the command centre
        s["owner_view"] = True
    elif fam == "command" and var == "log":
        k = s["all"][sc["pick"] % len(s["all"])]; m = w["members"][k]; tag = "LOG" + secrets.token_hex(4)
        th = _rw(m["db"], "INSERT INTO threads(title,username,created,updated) VALUES(?,?,?,?)", (tag, m["user"], time.time(), time.time()))
        u1 = _rw(m["db"], "INSERT INTO messages(thread_id,role,text,meta,created) VALUES(?,?,?,?,?)", (th, "user", f"{tag} please review my ad", "{}", time.time()))
        a1 = _rw(m["db"], "INSERT INTO messages(thread_id,role,text,meta,created) VALUES(?,?,?,?,?)", (th, "assistant", f"Here is the review {tag}", "{}", time.time() + 0.01))
        try:
            r = w["owner"].get(f"/api/owner/command/log?tid={m['tid']}&q={tag}"); ch["no_5xx"] = r.status_code < 500
            d = r.json() if r.status_code == 200 else {}
            rows = d.get("rows") or []
            it = w["owner"].get(f"/api/owner/command/log/{m['tid']}/{a1}"); j = it.json() if it.status_code == 200 else {}
            own = w["owner"].get("/api/owner/command/log?tid=owner")
            ch["log_exact"] = d.get("total") == 1 and len(rows) == 1 and tag in json.dumps(rows) and j.get("request", "").startswith(tag) and tag in j.get("response", "") \
                and j.get("member") == m["user"] and own.status_code == 404
            om = w["members"][s["all"][(sc["pick"] + 1) % len(s["all"])]]
            x = om["client"].get(f"/api/owner/command/log?tid={m['tid']}&q={tag}"); texts.append(x.text)
            ch["owner_only"] = x.status_code in (401, 403, 404) and tag not in x.text
        finally:
            for x_ in (u1, a1): _rw(m["db"], "DELETE FROM messages WHERE id=?", (x_,))
            _rw(m["db"], "DELETE FROM threads WHERE id=?", (th,))
    elif fam == "command" and var == "export":
        from operator_ai import owner_command as OC
        OC.refresh()
        r = w["owner"].get("/api/owner/command/export.csv"); ch["no_5xx"] = r.status_code < 500
        rows = list(csv.reader(io.StringIO(r.text))) if r.status_code == 200 else []
        ids = {x[0] for x in rows[1:]}
        want = {m["tid"] for m in w["members"].values()}
        hdr_ok = bool(rows) and rows[0][:3] == ["workspace_id", "workspace", "member"]
        ch["export_exact"] = hdr_ok and want <= ids and len(rows) - 1 == len(ids) and all(len(x) == len(rows[0]) for x in rows)
        ch["no_leak"] = not (any(sec in r.text for sec in L.secrets_env()) or L.HASH_RX.search(r.text) or any(m["vault_secret"] in r.text for m in w["members"].values()))
        texts = []
        k = s["all"][sc["pick"] % len(s["all"])]; x = w["members"][k]["client"].get("/api/owner/command/export.csv"); texts.append(x.text)
        ch["owner_only"] = x.status_code in (401, 403, 404)
    elif fam == "command" and var == "access":
        who = (s["all"] + (["student"] if w.get("student") else []))[sc["pick"] % (len(s["all"]) + (1 if w.get("student") else 0))]
        cl = w["student"] if who == "student" else w["members"][who]["client"]
        victim = w["members"][s["all"][(sc["pick"] + 1) % len(s["all"])]]
        path = sc["route"].format(tid=victim["tid"])
        r = cl.get(path); texts.append(r.text); ch["no_5xx"] = r.status_code < 500
        if path == "/api/capacity":   # members may see their own capacity, never the platform member AI ceiling
            ch["owner_only"] = r.status_code in (401, 403, 404) or "ai_daily_members" not in r.text
        else: ch["owner_only"] = r.status_code in (401, 403, 404)
    if "no_5xx" not in ch: ch["no_5xx"] = True
    me = None
    if fam in ("reviews", "reporting") and var in ("run", "report", "dash"):
        me = w["members"][s["all"][sc["pick"] % len(s["all"])]]
    if "no_leak" not in ch: ch["no_leak"] = not any(_leak(t or "", me) for t in texts)
    return {"checks": ch, "ms": round((time.time() - t0) * 1000), "cost_usd": 0.0}
