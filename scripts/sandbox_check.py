#!/usr/bin/env python3
"""S15: the sandbox wiring check, for Junior's tester. Never run in CI; it talks to the REAL GoHighLevel sandbox sub-account.

    OPERATOR_TEST_GHL_LOCATION_ID=<sandbox location id> \\
    OPERATOR_TEST_GHL_TOKEN_FILE=/path/to/token.txt \\
    [OPERATOR_TEST_GHL_CALENDAR_ID=...] [OPERATOR_TEST_GHL_PIPELINE_ID=...] \\
    [OPERATOR_TEST_GOOGLE_ADS_LOGIN_CUSTOMER_ID=...] \\
    python scripts/sandbox_check.py [--data-dir DIR] [--only step,step]

What it does, in order (each step prints PASS / FAIL / SKIPPED with the API read-back it is based on):

    location   read-only GET /locations/{id}. ABORTS unless the id that comes back is the allowlisted sandbox, and HARD-ABORTS
               (before any request) if the id is a production location (test_accounts.GHL_NEVER, e.g. Alderstone Systems).
    guard      offline: the app's guard refuses the production location everywhere. That id is never sent anywhere.
    label      "add test+N@example.invalid to GHL tagged MBANG-TEST" in chat; GET /contacts/{id} shows the tag.
    book       one MBANG-TEST booking on the test calendar with notify = false; GET /calendars/events shows it; reports toNotify.
    chat       read-only pipeline / free slots / weekly report turns, compared with the API.
    followups  the follow-up sweep in chat: drafts appear for MBANG-TEST contacts only; nothing is sent.
    fields     only non-standard custom fields are created (MBANG-TEST-safe names); a standard name is never POSTed; read back.
    note       an MBANG-TEST note through an approved card; GET /contacts/{id}/notes shows it.
    gads       Google Ads connection check (client account, test account). SKIPPED until the Google Ads card has consent.

Rules it keeps (R1, R2, R3, R7): everything goes through the app's own HTTP API as the real owner of a workspace labelled
"MBang TEST workspace" (a fresh data directory unless --data-dir is given); every record it makes carries the MBANG-TEST tag / name
prefix and a test+N@example.invalid address with no phone; it approves ONLY internal CRM cards and non-notifying bookings, REJECTS
every SMS / message / workflow-enrolment / notifying-booking card and every email draft, and never deletes anything. The token is
read from the file, stored only in that workspace's encrypted vault, and never printed (output is redacted as a second line of defence)."""
import argparse, json, os, re, secrets, sys, tempfile, time

A = "/api/mbang/agent"
WORKSPACE = "MBang TEST workspace"
TAG = "MBANG-TEST"
STEPS = ("guard", "label", "book", "chat", "followups", "fields", "note", "gads")
INTERNAL_OPS = {"upsert_contact", "tag", "note", "opportunity", "pipeline"}          # ghl_full ops that reach nobody
INTERNAL_ACTIONS = {"create_contact", "add_note", "move_stage"}                      # ghl adapter actions that reach nobody
PERSON_OPS = {"message", "enroll"}


class Abort(Exception):
    def __init__(self, msg, code=2): super().__init__(msg); self.code = code


class Check:
    """One run. `client` is a signed-in REAL-owner HTTP client for the app (requests-style: .get/.post returning .status_code/.json())."""

    def __init__(self, client, env=None, out=print, sleep=time.sleep):
        self.c, self.env, self._out, self.sleep = client, dict(env if env is not None else os.environ), out, sleep
        self.rows, self.token, self.loc, self.n = [], "", "", int(time.time()) % 100000
        self.decisions = {"approved": [], "rejected": []}

    # ---------------------------------------------------------------- output (never a secret)
    def say(self, text):
        t = str(text)
        if self.token: t = t.replace(self.token, "[token]")
        self._out(re.sub(r"(?i)(bearer\s+)[A-Za-z0-9._\-]+", r"\1[token]", t))

    def row(self, step, result, evidence): self.rows.append((step, result, str(evidence)[:400])); self.say(f"  {step:<10} {result:<8} {str(evidence)[:400]}")

    def table(self):
        self.say("\n" + "=" * 100); self.say(f"{'step':<10} {'result':<8} evidence"); self.say("-" * 100)
        for s, r, e in self.rows: self.say(f"{s:<10} {r:<8} {e}")
        self.say("=" * 100)
        self.say(f"cards approved (internal CRM / non-notifying booking only): {len(self.decisions['approved'])}; cards rejected (anything that reaches a person): {len(self.decisions['rejected'])}; nothing was deleted.")

    # ---------------------------------------------------------------- guarded read-backs straight from the API (evidence)
    def api(self, method, path, params=None, body=None):
        from operator_ai.live import ghl_http
        return ghl_http.call(method, path, token=self.token, location_id=self.loc, params=params, json=body, where="sandbox_check")

    # ---------------------------------------------------------------- the app
    def turn(self, text, wait=180):
        r = self.c.post(f"{A}/threads", json={"text": text})
        if r.status_code != 200: raise RuntimeError(f"chat refused the turn: HTTP {r.status_code}")
        j = r.json(); tid, mid = j["id"], j["message_id"]
        for _ in range(wait * 5):
            m = self.c.get(f"{A}/threads/{tid}/messages/{mid}").json()
            if (m.get("meta") or {}).get("status") != "running": return m
            self.sleep(0.2)
        raise RuntimeError("the chat turn did not finish")

    def queue(self):
        r = self.c.get("/api/queue", params={"limit": 500})
        j = r.json() if r.status_code == 200 else []
        rows = j if isinstance(j, list) else (j.get("items") or j.get("queue") or [])
        for q in rows:
            if isinstance(q.get("meta"), str):
                try: q["meta"] = json.loads(q["meta"] or "{}")
                except ValueError: q["meta"] = {}
        return [q for q in rows if q.get("status") in ("pending", "blocked_guardrail")]

    def classify(self, q):
        """'internal' (may be approved here), 'person' (always rejected here) or 'other' (left alone: not this script's to decide)."""
        from operator_ai import booking_notify as BN
        meta = q.get("meta") or {}; kind = str(q.get("kind") or "")
        if meta.get("ex_action"):
            from operator_ai import exec_hub as hub
            a = hub.public(meta["ex_action"]) or {}
            if a.get("area") != "ghl_full": return "person" if (a.get("summary") or {}).get("gate") in ("send", "spend", "post", "publish") else "other"
            op, p = a.get("op"), a.get("payload") or {}
            if op in PERSON_OPS: return "person"
            if op == "book": return "person" if BN.resolve(p.get("notify")) else "internal"
            return "internal" if op in INTERNAL_OPS else "person"
        if kind == "ghl-change":
            act = meta.get("ghl_action") or {}
            if act.get("action") == "book": return "person" if (meta.get("notify") or meta.get("prospect_facing")) else "internal"
            return "internal" if act.get("action") in INTERNAL_ACTIONS else "person"
        if kind == "goal-external-change": return "internal"        # a custom-field change on the CRM
        if meta.get("prospect_facing") or q.get("channel") in ("email", "sms", "whatsapp") or "follow-up" in kind: return "person"
        return "other"

    def decide_all(self, approve_internal=True):
        """Approve internal CRM cards and non-notifying bookings; reject everything that reaches a person. Returns what it did."""
        done = []
        for q in self.queue():
            cls = self.classify(q)
            if cls == "other": continue
            decision = "approved" if (cls == "internal" and approve_internal and q.get("status") == "pending") else "rejected"
            r = self.c.post(f"/api/queue/{q['id']}/decide", json={"decision": decision, "note": f"sandbox_check: {cls}"})
            ok = r.status_code == 200
            self.decisions[decision].append({"id": q["id"], "kind": q.get("kind"), "class": cls, "ok": ok})
            done.append((q["id"], cls, decision, r.json() if ok else {"http": r.status_code}))
        return done

    # ---------------------------------------------------------------- step 0: the location (read-only)
    def location(self):
        from operator_ai import test_accounts as TA
        self.loc = (self.env.get("OPERATOR_TEST_GHL_LOCATION_ID") or "").strip()
        if not self.loc: raise Abort("OPERATOR_TEST_GHL_LOCATION_ID is not set: nothing was requested.")
        if self.loc in TA.GHL_NEVER: raise Abort("That location id is a PRODUCTION location (Alderstone Systems). Hard abort: nothing was requested.", 3)
        if (not TA.in_scope() or self.loc not in TA.ghl_allowed() or TA.ghl_location_reason(self.loc)
                or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", self.loc)):
            raise Abort("Only the approved sandbox can be checked.")
        path = (self.env.get("OPERATOR_TEST_GHL_TOKEN_FILE") or "").strip()
        if not path or not os.path.isfile(path): raise Abort("OPERATOR_TEST_GHL_TOKEN_FILE does not point at a file: nothing was requested.")
        with open(path, "r", encoding="utf-8") as f: self.token = f.read().strip()
        if not self.token: raise Abort("The token file is empty: nothing was requested.")
        code, j = self.api("GET", f"/locations/{self.loc}")
        got = str((j.get("location") or {}).get("id") or "")
        if code != 200 or got != self.loc or got in TA.GHL_NEVER:
            raise Abort(f"GET /locations/<sandbox> answered HTTP {code} with id {'<none>' if not got else ('the sandbox id' if got == self.loc else 'a DIFFERENT id')}: aborted before anything else.")
        self.location_name = (j.get("location") or {}).get("name") or ""
        self.row("location", "PASS", f"GET /locations/{self.loc} -> 200, id matches the allowlisted sandbox, name '{self.location_name}'")

    def connect(self):
        values = {"private_token": self.token, "location_id": self.loc}
        for k, e in (("calendar_id", "OPERATOR_TEST_GHL_CALENDAR_ID"), ("pipeline_id", "OPERATOR_TEST_GHL_PIPELINE_ID")):
            if (self.env.get(e) or "").strip(): values[k] = self.env[e].strip()
        r = self.c.post("/api/owner/connections/ghl", json={"values": values})
        if r.status_code != 200: raise Abort(f"the app refused to save the GoHighLevel card (HTTP {r.status_code}): aborted.")
        self.c.post("/api/owner/connections/ghl_full", json={"values": {"token": self.token, "location_id": self.loc}})   # same card after S9; harmless before it
        from operator_ai import settings, db
        with db.use(db.DB):
            settings.put("live_ghl_enabled", True, "sandbox_check"); settings.put("ex_live_ghl_full", True, "sandbox_check")
            settings.put("workspace_label", WORKSPACE, "sandbox_check")
        t = self.c.post("/api/owner/connections/ghl/test").json()
        if not t.get("ok"): raise Abort(f"the card's Test did not pass ({t.get('message')}): aborted.")

    # ---------------------------------------------------------------- the steps
    def step_guard(self):
        from operator_ai import test_accounts as TA
        from operator_ai.live import ghl_http
        bad = sorted(TA.GHL_NEVER)[0]; refused = []
        for u, params, body in ((ghl_http.url(f"/locations/{bad}"), None, None), (ghl_http.url("/contacts/"), {"locationId": bad}, None), (ghl_http.url("/contacts/upsert"), None, {"locationId": bad})):
            refused.append(ghl_http.reason(u, params, body, self.loc) is not None)
        r = self.c.post("/api/owner/connections/ghl", json={"values": {"private_token": "pit-TEST-NOT-REAL-fake", "location_id": bad}})
        saved = r.status_code == 200
        ok = all(refused) and not saved
        self.row("guard", "PASS" if ok else "FAIL", f"offline: path / query / body naming the production location refused={refused}; card save HTTP {r.status_code} (must not be 200); that id was never sent")

    def step_label(self):
        email = f"test+{self.n}@example.invalid"
        m = self.turn(f"add {email} to GHL tagged {TAG}"); self.decide_all()
        cid = None
        for _ in range(24):      # search is eventually consistent (seen > 15 s on the sandbox): find the id once, then read back BY ID
            code, j = self.api("POST", "/contacts/search", body={"locationId": self.loc, "pageLimit": 20, "page": 1, "query": email})
            hit = [c for c in (j.get("contacts") or []) if (c.get("email") or "").lower() == email]
            if hit: cid = hit[0]["id"]; break
            self.sleep(1.5)
        if not cid: return self.row("label", "FAIL", f"no contact with {email} after the chat turn (reply: {str(m.get('text'))[:120]!r})")
        code, j = self.api("GET", f"/contacts/{cid}"); tags = [str(t).lower() for t in (j.get("contact") or {}).get("tags") or []]
        self.contact_id, self.contact_email = cid, email
        self.row("label", "PASS" if TAG.lower() in tags else "FAIL", f"GET /contacts/{cid} -> {code}, tags={tags} (want {TAG.lower()}); email {email}, no phone")

    def step_book(self):
        if not getattr(self, "contact_id", None): return self.row("book", "SKIPPED", "no MBANG-TEST contact from the label step")
        before = {q["id"] for q in self.queue()}
        m = self.turn(f"Book {self.contact_email} for a strategy call titled '{TAG} strategy call' in the next free slot on my GHL calendar. Prepare it for my approval.")
        new = [q for q in self.queue() if q["id"] not in before and (q.get("meta") or {}).get("ex_action")]
        if len(new) != 1: return self.row("book", "FAIL", f"expected exactly one booking card, got {len(new)} (reply: {str(m.get('text'))[:160]!r})")
        from operator_ai import exec_hub as hub
        a = hub.public(new[0]["meta"]["ex_action"]); p = a["payload"]
        truthful = "Nobody is notified" in (new[0].get("body") or "")
        if p.get("notify") is not False or not truthful:
            self.decide_all(approve_internal=False)
            return self.row("book", "FAIL", f"the card is not a non-notifying booking (notify={p.get('notify')!r}, says 'Nobody is notified'={truthful}); rejected, nothing booked")
        if not str(p.get("title") or "").startswith(TAG):
            self.decide_all(approve_internal=False)
            return self.row("book", "FAIL", f"the booking title {p.get('title')!r} doesn't start {TAG}; rejected, nothing booked")
        self.decide_all()
        # P-3: the approved booking runs in the background. Wait for the ACTION to finish (up to 15 s), then read back by the id it returned.
        xid = new[0]["meta"]["ex_action"]; a = hub.public(xid) or {}
        for _ in range(30):
            if a.get("status") in ("done", "failed", "refused", "unknown", "expired", "cancelled"): break
            self.sleep(0.5); a = hub.public(xid) or {}
        appt = (a.get("result") or {}).get("appointment_id")
        if a.get("status") != "done" or not appt:
            return self.row("book", "FAIL", f"the approved booking did not finish within 15 s (status {a.get('status')!r}, appointment id {appt!r})")
        code, j = self.api("GET", f"/calendars/events/appointments/{appt}")
        ev = j.get("appointment") or j.get("event") or j
        ok = code == 200 and ev.get("contactId") == self.contact_id and str(ev.get("title") or "").startswith(TAG)
        self.row("book", "PASS" if ok else "FAIL", f"action {xid} done; GET /calendars/events/appointments/{appt} -> {code}, contact matches={ev.get('contactId') == self.contact_id}, "
                                                   f"title={ev.get('title')!r}; toNotify sent = false; card said 'Nobody is notified'")

    def step_chat(self):
        code, pj = self.api("GET", "/opportunities/pipelines", params={"locationId": self.loc})
        code2, oj = self.api("GET", "/opportunities/search", params={"location_id": self.loc, "status": "open", "limit": 100})
        want = []
        for p in pj.get("pipelines") or []:
            for st in p.get("stages") or []:
                want.append(f"{st['name']} {len([o for o in (oj.get('opportunities') or []) if o.get('pipelineStageId') == st['id']])}")
        a = self.turn("What's in my GoHighLevel pipeline right now? Show deals by stage."); ta = str(a.get("text") or "")
        miss = [w for w in want if w not in ta]
        b = self.turn("What free slots do I have on my GHL calendar this week?"); tb = str(b.get("text") or "")
        e = self.turn("Give me this week's pipeline report from GoHighLevel."); te = str(e.get("text") or "")
        ok = not miss and "From your CRM" in ta and "isn't connected" not in tb and "From your CRM" in tb and "From your CRM" in te
        self.decide_all(approve_internal=False)      # read-only turns: nothing they could have queued is approved
        self.row("chat", "PASS" if ok else "FAIL", f"pipeline reply vs API stage counts {want}: missing {miss}; slots reply names the source={'From your CRM' in tb}; report names the source={'From your CRM' in te}")

    def step_followups(self):
        """P-1: make one contact that qualifies (MBANG-TEST name, example.invalid, tagged needs-follow-up, no phone), run the follow-up
        sweep from chat, and require exactly one pending draft for it that greets it by its real first name. Every draft is rejected."""
        email, first = f"test+{self.n}fu@example.invalid", "Priya"
        code, j = self.api("POST", "/contacts/", body={"locationId": self.loc, "firstName": f"{TAG} {first}", "email": email, "tags": [TAG, "needs-follow-up"]})
        cid = ((j or {}).get("contact") or {}).get("id")
        if code not in (200, 201) or not cid: return self.row("followups", "FAIL", f"couldn't create the qualifying {TAG} contact (HTTP {code})")
        before = {q["id"] for q in self.queue()}
        m = self.turn("Draft follow-ups for GHL contacts who enquired but haven't booked. Don't send anything.")
        new = [q for q in self.queue() if q["id"] not in before and (q.get("meta") or {}).get("crm_contact_id")]
        mine = [q for q in new if (q.get("meta") or {}).get("crm_contact_id") == cid]
        bad = [q["recipient"] for q in new if TAG not in str(q.get("recipient")) and "example.invalid" not in str(q.get("recipient"))]
        greet = bool(mine) and str(mine[0].get("body") or "").startswith(f"Hi {first},")
        text = str(m.get("text") or "")
        from operator_ai import crm_followups as CF   # every skip reason the sweep can give, in the words the owner sees
        plain = sorted(set(CF.REASONS.values()) | {"closed"}, key=len, reverse=True)
        skipped = re.search(r"Skipped: (.*?)\. Each draft", text)
        reasons = not skipped or all(any(part.strip().endswith(": " + w) for w in plain) for part in skipped.group(1).split("; "))
        self.decide_all()      # every draft is person-reaching: rejected, never approved
        ok = len(mine) == 1 and greet and not bad and "your CRM" in text and reasons
        self.row("followups", "PASS" if ok else "FAIL",
                 f"contact {cid} ({TAG} {first}, {email}); drafts for it: {len(mine)} (want 1), greets 'Hi {first},'={greet}; {len(new)} draft(s) in all, "
                 f"non-test recipients: {len(bad)}; skip reasons in plain words={reasons}; all rejected, nothing sent")

    def step_fields(self):
        from operator_ai import db, goal_adapters as GA, goal_engine as GE
        with db.use(db.DB):
            a = GA.get("system"); live = a._live_crm()
            if live is None: return self.row("fields", "FAIL", "no live CRM adapter")
            names = [f"mbang_test_consent_marketing_{self.n}", f"mbang_test_injury_area_{self.n}"]
            payload = {"create_fields": sorted(names + ["email"]), "account": a.stamps()["crm"]["account"]}
            ph = GE._h(payload); stamp = a.stamps()
            qid = db.enqueue(None, "goal:sandbox_check", GA.SystemAdapter.APPROVAL_KIND, "crm", str(stamp["crm"]["account"]), f"create CRM field(s) {', '.join(names)}",
                             f"MBANG-TEST custom fields for the sandbox check: {', '.join(names)}.", meta={"payload_hash": ph, "stamp": stamp, "prospect_facing": False, "opener": False})
        self.decide_all()
        out = {}
        with db.use(db.DB):
            for f in names + ["email"]:
                try: out[f] = a.create_crm_field(f, "text", ph)
                except Exception as ex: out[f] = f"{type(ex).__name__}: {str(ex)[:120]}"
        code, j = self.api("GET", f"/locations/{self.loc}/customFields")
        have = {str(f.get("name")): f.get("dataType") for f in j.get("customFields") or []}
        ok = all(n in have for n in names) and isinstance(out.get("email"), dict) and out["email"].get("state") == "standard" and "email" not in have
        self.row("fields", "PASS" if ok else "FAIL", f"GET /customFields -> {code}; created {[(n, have.get(n)) for n in names]}; 'email' treated as a standard field (no POST)={isinstance(out.get('email'), dict) and out['email'].get('state') == 'standard'} (card {qid})")

    def step_note(self):
        if not getattr(self, "contact_id", None): return self.row("note", "SKIPPED", "no MBANG-TEST contact from the label step")
        text = f"{TAG} note from the sandbox check {self.n}"
        r = self.c.post("/api/crm/ghl/propose", json={"action": "add_note", "args": {"contact_id": self.contact_id, "body": text}, "why": "sandbox check"})
        if r.status_code != 200: return self.row("note", "FAIL", f"the app refused the proposal (HTTP {r.status_code})")
        self.decide_all()
        code, j = self.api("GET", f"/contacts/{self.contact_id}/notes")
        seen = [n for n in (j.get("notes") or []) if n.get("body") == text]
        self.row("note", "PASS" if seen else "FAIL", f"GET /contacts/{self.contact_id}/notes -> {code}, the note is there={bool(seen)}")

    def step_gads(self):
        r = self.c.get("/api/owner/connections").json()
        card = next((c for c in r.get("connections") or [] if c["id"] == "google_ads"), None)
        if not card or not card.get("ready"):
            return self.row("gads", "SKIPPED", "the Google Ads card has no consent / refresh token yet (NEEDS JUNIOR): nothing was requested")
        t = self.c.post("/api/owner/connections/google_ads/test").json()
        self.row("gads", "PASS" if t.get("ok") else "FAIL", f"connection test: {t.get('message')} (a manager id or a non-test account is refused; nothing was created)")

    # ---------------------------------------------------------------- run
    def run(self, only=None):
        self.say(f"Sandbox check as the owner of '{WORKSPACE}'. Records it makes carry {TAG}; nothing is deleted; nothing that reaches a person is approved.")
        try:
            self.location(); self.connect()
        except Abort as e:
            self.row("location", "ABORT", str(e)); self.table(); return e.code
        for s in STEPS:
            if only and s not in only: continue
            try: getattr(self, "step_" + s)()
            except Abort as e: self.row(s, "ABORT", str(e)); self.table(); return e.code
            except Exception as e: self.row(s, "FAIL", f"{type(e).__name__}: {str(e)[:200]}")
        try: self.decide_all(approve_internal=False)      # leave nothing approvable behind
        except Exception: pass
        self.table()
        return 1 if any(r == "FAIL" for _, r, _ in self.rows) else 0


def _owner_client():
    """A signed-in REAL owner on this process's app (in-process HTTP, the same routes the web app calls)."""
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    from operator_ai import auth, db
    boot = TestClient(app); boot.__enter__()
    name, pw = f"sandbox-check-{secrets.token_hex(3)}", secrets.token_urlsafe(18)   # a fresh owner login per run; the password is never printed or stored
    with db.use(db.DB): auth.create_user(name, "owner", "Sandbox Check Owner", pw=pw, demo=False)
    c = TestClient(app); c.__enter__()
    r = c.post("/api/auth/login", json={"username": name, "password": pw})
    if r.status_code != 200: raise SystemExit(f"could not sign in the check's owner (HTTP {r.status_code})")
    tok = c.cookies.get("opai_csrf")
    if tok: c.headers.update({"X-CSRF-Token": tok, "Origin": "http://testserver"})
    return c


def main(argv=None):
    ap = argparse.ArgumentParser(description="Sandbox wiring check (never in CI).")
    ap.add_argument("--data-dir", help="data directory for the test workspace (default: a fresh temporary one)")
    ap.add_argument("--only", help="comma-separated steps: " + ",".join(STEPS))
    ns = ap.parse_args(argv)
    if os.environ.get("CI"): print("sandbox_check never runs in CI."); return 2
    loc = (os.environ.get("OPERATOR_TEST_GHL_LOCATION_ID") or "").strip()
    if not loc: print("OPERATOR_TEST_GHL_LOCATION_ID is not set: nothing was requested."); return 2
    os.environ.setdefault("OPERATOR_DATA_DIR", ns.data_dir or tempfile.mkdtemp(prefix="mbang_sandbox_check_"))
    os.environ.setdefault("OPERATOR_DISABLE_LLM", "1")
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    chk = Check(_owner_client())
    return chk.run(only=set(ns.only.split(",")) if ns.only else None)


if __name__ == "__main__":
    sys.exit(main())
