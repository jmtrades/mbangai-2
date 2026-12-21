"""Owner-only CRM evidence. Default is an isolated offline test, even on a configured host.

Live requires --live --sandbox preferred, an interactive terminal and a separate
owner decision for each internal change. Never run this against a customer.
"""
import argparse
import contextlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.sandbox_check import Check, TAG, _owner_client

STEPS = ("location", "pipelines", "calendars", "free_slots", "contacts", "workflows",
         "chat_proposal", "approval_held", "contact_readback", "note_readback", "no_outbound")
ID = re.compile(r"[A-Za-z0-9_-]{1,128}")


def require(ok):
    if not ok:
        raise ValueError("check failed")


def allowed(card, op, payload):
    """Only an exact internal action from this run. Deny even non-notifying bookings."""
    return (op in ("upsert_contact", "note") and card.get("area") == "ghl_full"
            and card.get("op") == op and card.get("status") == "awaiting"
            and card.get("mode") == "live" and card.get("payload") == payload)


class Proof(Check):
    def __init__(self, client, loc, token, confirm):
        super().__init__(client, env={}, out=lambda _: None)
        self.loc, self.token = loc, token
        self.confirm, self.permit = confirm, None
        self.step = "location"
        self.mail = f"test+{secrets.token_hex(10)}@example.invalid"
        self.note = f"{TAG} internal check {secrets.token_hex(6)}"
        self.rows = {}

    def install_guard(self):
        """One-shot write permission at both CRM transports, only inside the isolated worker."""
        import requests
        from urllib.parse import urlsplit
        from operator_ai.live import net, ghl_http

        def verify(method, url, kw):
            target = urlsplit(url)
            require(target.scheme == "https" and target.netloc == ghl_http.HOST)
            data = kw.get("json")
            ghl_http.check(url, kw.get("params"), data, self.loc, "proof")
            if method.upper() == "GET":
                return
            require(method.upper() == "POST" and not kw.get("data"))
            if target.path == "/contacts/search":
                require(data.get("locationId") == self.loc and data.get("query") == self.mail)
                return
            require(self.permit == (target.path, data))
            self.permit = None

        send, call = requests.request, net.request
        def guarded(method, url, **kw):
            verify(method, url, kw)
            kw["allow_redirects"] = False
            return send(method, url, **kw)

        def checked(method, url, **kw):
            verify(method, url, kw)
            if method.upper() != "GET":
                kw["attempts"] = 1
            return call(method, url, **kw)
        requests.request, net.request = guarded, checked

    def passed(self):
        self.rows[self.step] = "PASS"
        self.step = STEPS[len(self.rows)] if len(self.rows) < len(STEPS) else None

    def read(self, path, **kwargs):
        method = "POST" if path == "/contacts/search" else "GET"
        code, data = self.api(method, path, **kwargs)
        require(code == 200 and isinstance(data, dict) and not data.get("error"))
        return data

    def search(self):
        rows = self.read("/contacts/search", body={"locationId": self.loc, "page": 1,
                                                  "pageLimit": 20, "query": self.mail})["contacts"]
        require(isinstance(rows, list))
        return [c for c in rows if str(c.get("email")).lower() == self.mail]

    def decide_one(self, op, expected):
        from operator_ai import exec_hub as hub
        pending = self.queue()
        require(len(pending) == 1)
        q = pending[0]
        xid = q["meta"]["ex_action"]
        def action():
            return hub.public(xid) or {}
        require(q["status"] == "pending" and allowed(action(), op, expected))
        if op == "upsert_contact":
            self.passed()
            require(not self.search())
            self.passed()
        require(self.confirm(op))
        require(allowed(action(), op, expected))
        self.permit = (("/contacts/upsert", {"locationId": self.loc, **expected}) if op == "upsert_contact"
                       else (f"/contacts/{expected['contact_id']}/notes", {"body": self.note}))
        response = self.c.post(f"/api/queue/{q['id']}/decide",
                               json={"decision": "approved", "note": TAG + " internal proof"})
        require(response.status_code == 200)
        for _ in range(60):
            a = action()
            if a.get("status") == "done":
                require(self.permit is None)
                return a["result"]
            require(a.get("status") not in ("failed", "refused", "unknown", "expired", "cancelled"))
            self.sleep(0.5)
        raise TimeoutError()

    def prove(self):
        from operator_ai import deploy_checks, db, exec_hub
        from operator_ai.live import ghl_http
        require(not deploy_checks._binding_error(self.loc, self.loc))
        require(ghl_http.matches_location(self.read(f"/locations/{self.loc}"), self.loc))
        self.connect()  # S15 connects only the fresh temporary test workspace.
        require(not self.queue())
        self.passed()
        query = {"locationId": self.loc}
        require(isinstance(self.read("/opportunities/pipelines", params=query)["pipelines"], list))
        self.passed()
        calendars = self.read("/calendars/", params=query)["calendars"]
        require(isinstance(calendars, list) and calendars)
        cal = calendars[0]
        require(cal.get("locationId", self.loc) == self.loc and ID.fullmatch(cal["id"]))
        self.passed()
        now = int(time.time() * 1000)
        slots = self.read(f"/calendars/{cal['id']}/free-slots",
                          params={"startDate": now, "endDate": now + 604800000, "timezone": "Europe/London"})
        require(all(k == "traceId" or (re.fullmatch(r"\d{4}-\d{2}-\d{2}", k) and
                    isinstance(v.get("slots"), list)) for k, v in slots.items()))
        self.passed()
        require(not self.search())
        self.passed()
        require(isinstance(self.read("/workflows/", params=query)["workflows"], list))
        self.passed()
        require(exec_hub.mode("ghl_full") == "live")
        for op in ("upsert_contact", "note"):
            require(exec_hub.effective_gate("ghl_full", op) == "write")
        self.turn(f"add {self.mail} to GHL tagged {TAG}")
        created = self.decide_one("upsert_contact", {"email": self.mail, "tags": [TAG], "source": "MBang AI"})
        cid = created["contact_id"]
        require(ID.fullmatch(cid))
        contact = self.read(f"/contacts/{cid}")["contact"]
        require(contact["id"] == cid and contact["email"].lower() == self.mail and not contact.get("phone")
                and TAG.lower() in {x.lower() for x in contact["tags"]})
        self.passed()
        payload = {"contact_id": cid, "body": self.note}
        with db.use(db.DB):
            actor = db.q("SELECT username,role FROM users WHERE username LIKE 'sandbox-check-%' AND role='owner'", one=True)
            require(actor)
            action = exec_hub.propose("ghl_full", "note", payload, actor)
            require(allowed(action, "note", payload))
        self.decide_one("note", payload)
        notes = self.read(f"/contacts/{cid}/notes")["notes"]
        require(sum(n.get("body") == self.note for n in notes) == 1)
        self.passed()

    def run_proof(self):
        try:
            self.prove()
            require(not self.queue())
            self.passed()
        except Exception:
            self.rows[self.step] = "FAIL"
        finally:
            # This queue belongs solely to the ephemeral worker. No broad approval helper.
            try:
                for q in self.queue():
                    result = self.c.post(f"/api/queue/{q['id']}/decide",
                                         json={"decision": "rejected", "note": TAG + " never send"})
                    require(result.status_code == 200)
            except Exception:
                self.rows["no_outbound"] = "FAIL"
        return self.rows


def worker(actual, line, report, confirm):
    """Runs only in the new process, with no inherited application secrets or databases."""
    import logging
    logging.disable(logging.CRITICAL)
    loc, token = json.loads(line)
    from operator_ai import deploy_checks, test_accounts as accounts
    require(loc == accounts.ghl_preferred() and not deploy_checks._binding_error(loc, loc))
    if not actual:
        import pytest
        import socket
        from tests.standins import Standins
        from tests.standins.ghl import GHLStandin
        patches = pytest.MonkeyPatch()
        def no_network(*a, **kw):
            raise RuntimeError("offline")
        patches.setattr(socket.socket, "connect", no_network)
        fake = Standins()
        fake.ghl = GHLStandin(loc)
        fake.install(patches)
    from operator_ai import db
    require(Path(db.DB).resolve().is_relative_to(Path(os.environ["OPERATOR_DATA_DIR"]).resolve()))
    client = _owner_client()
    proof = Proof(client, loc, token, confirm)
    proof.install_guard()
    rows = proof.run_proof()
    if not actual:
        require(not fake.violations and not fake.ghl.messages and not fake.ghl.enrolments)
    report(rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--sandbox", choices=["preferred"])
    args = parser.parse_args(argv)
    rows = {}
    try:
        if args.live:
            require(args.sandbox == "preferred" and sys.stdin.isatty() and not os.getenv("CI"))
            from operator_ai import deploy_checks
            loc, token, error = deploy_checks._sandbox_binding(require_preferred=True)
            require(not error and token)
        else:
            from tests.standins.ghl import TOKEN
            loc, token = "DEMO_SANDBOX_TWO", TOKEN
        # No token in argv, environment, output or persistent workspace.
        with tempfile.TemporaryDirectory(prefix="mbang-proof-") as root:
            env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "LANG") if k in os.environ}
            env.update(HOME=root, OPERATOR_DATA_DIR=root, OPERATOR_KB_DIR=root + "/kb",
                       OPERATOR_DISABLE_LLM="1", OPERATOR_UPKEEP="0",
                       OPERATOR_TEST_GHL_PREFERRED_LOCATION_ID=loc)
            if args.live:
                for key in ("OPERATOR_TEST_GHL_LOCATION_ID", "OPERATOR_TEST_GHL_LOCATION_ALLOWLIST"):
                    env[key] = os.environ.get(key, "")
            else:
                env.update(OPERATOR_TEST_GHL_LOCATION_ID="DEMO_PRIMARY", OPERATOR_TEST_GHL_LOCATION_ALLOWLIST=loc)
            command = [sys.executable, "-B", "-c",
                       "from scripts.connected_account_proof import child; child(" + str(args.live) + ")"]
            with subprocess.Popen(command, cwd=ROOT, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, text=True) as proc:
                proc.stdin.write(json.dumps([loc, token]) + "\n")
                proc.stdin.flush()
                for line in proc.stdout:
                    if line.strip() in ("upsert_contact", "note"):
                        agree = not args.live or input(f"Approve the MBANG-TEST {line.strip()} in the selected sandbox? Type APPROVE ").strip() == "APPROVE"
                        proc.stdin.write("yes\n" if agree else "no\n")
                        proc.stdin.flush()
                    elif line.startswith("RESULT "):
                        rows = json.loads(line[7:])
                require(proc.wait(timeout=30) == 0 and rows)
    except Exception:
        rows = {"location": "FAIL"}
    for step in STEPS:
        print(step, rows.get(step) if rows.get(step) in ("PASS", "FAIL") else "SKIPPED")
    return int(any(rows.get(k) != "PASS" for k in STEPS))


def child(actual):
    stream = sys.stdout
    def confirm(op):
        require(op in ("upsert_contact", "note"))
        print(op, file=stream, flush=True)
        return input() == "yes"
    def report(rows):
        print("RESULT " + json.dumps(rows), file=stream, flush=True)
    with open(os.devnull, "w") as sink, contextlib.redirect_stdout(sink):
        worker(actual, input(), report, confirm)


if __name__ == "__main__":
    sys.exit(main())
