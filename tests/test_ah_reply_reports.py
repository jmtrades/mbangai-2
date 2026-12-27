"""C3: a thumbs-down used to leave a rating inside the member's own chat and nothing the platform owner could count or learn from."""
import json
import re
import secrets
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from operator_ai import auth, db
from tests.audit596_kit import A, client, lazy, model_off, turn

RR = lazy("reply_reports")
WEB = Path(__file__).resolve().parents[1] / "web" / "src" / "components"


def mine(tid, mid):
    with db.use(db.DB): return db.q("SELECT * FROM reply_reports WHERE thread_id=? AND message_id=?", (tid, mid))


@pytest.fixture
def said(monkeypatch):
    model_off(monkeypatch); c = client("student"); tid, m = turn(c, "what should I say on a sales call?")
    return c, tid, m["id"], lambda **k: c.post(f"{A}/threads/{tid}/messages/{m['id']}/feedback", json=k)


def test_a_thumbs_down_leaves_ids_a_reason_and_the_build(said):
    _, tid, mid, rate = said
    r = rate(rating=-1, reason="made_up_number", note="Priya Shah never paid £4,200"); assert r.status_code == 200
    row = mine(tid, mid)[0]
    assert set(row) == {"id", "ts", "tenant_id", "thread_id", "message_id", "reason", "category", "build_sha", "state", "reviewed"}
    assert row["reason"] == "made_up_number" and row["state"] == "new" and "Priya" not in json.dumps(row) and "4,200" not in json.dumps(row)


def test_the_old_rating_still_works_and_can_be_taken_back(said):
    _, tid, mid, rate = said
    assert rate(rating=-1).json()["feedback"]["ask"] == "What should change?" and mine(tid, mid)[0]["reason"] == "other"
    rate(rating=-1, note="Wrong numbers"); assert [r["reason"] for r in mine(tid, mid)] == ["made_up_number"]   # the old chips map to a reason
    rate(rating=-1, note="also too long"); assert mine(tid, mid)[0]["reason"] == "made_up_number"             # a later note doesn't lose it
    rate(rating=0); assert not mine(tid, mid)
    rate(rating=1); assert not mine(tid, mid)
    rate(rating=-1, reason="<script>"); assert mine(tid, mid)[0]["reason"] == "other"


def test_a_failed_record_never_breaks_the_rating(said, monkeypatch):
    _, _, _, rate = said; monkeypatch.setattr("operator_ai.reply_reports.reason_code", lambda *a: 1 / 0)
    assert rate(rating=-1).status_code == 200


def test_private_details_are_taken_out_and_repeats_match():
    r = RR.Redactor(["Harbour Yoga", "jo"])
    q = r("Hi, I'm Priya Shah from Harbour Yoga. Priya charges £4,200, 35% close. Email priya@harbour.co or call +44 7700 900123, see harbouryoga.co.uk and @priyayoga. jo said 18,500 leads.")
    a = r("Priya's price is £4200 and you make £9,000 a month.")
    for gone in ("Priya", "Shah", "Harbour", "4,200", "4200", "35", "7700", "9,000", "18,500", "@", ".co", " jo "): assert gone not in q + a, (gone, q, a)
    one = re.search(r"charges (\[amount \d+\])", q)[1]; assert one in a and a.count("[amount") == 2   # the invented second figure still stands out
    t = secrets.token_urlsafe(24) + "7a"; assert t not in RR.Redactor()("the key is " + t)
    line = "Start with the hook. What do you sell?"; assert RR.Redactor()(line) == line


def test_only_the_owner_reads_them_and_only_kept_ones_leave(said):
    from operator_ai.app import app
    c, tid, mid, rate = said; rate(rating=-1, reason="cut_off"); rid = mine(tid, mid)[0]["id"]; base = "/api/owner/insights/reports"
    for path in (base, f"{base}/{rid}", f"{base}/export.json"): assert c.get(path).status_code in (401, 403)
    assert c.post(f"{base}/{rid}", json={"state": "kept"}).status_code in (401, 403)
    pw, who = secrets.token_urlsafe(18), "reports-" + secrets.token_hex(4)
    with db.use(db.DB): auth.create_user(who, "owner", "Owner", pw=pw, demo=False)
    with TestClient(app) as o:
        assert o.get(base).status_code == 401
        assert o.post("/api/auth/login", json={"username": who, "password": pw}).status_code == 200
        d = o.get(base).json(); assert any(x["reason"] == "cut_off" for x in d["counts"]) and set(d["rows"][0]) == {"id", "ts", "reason", "build_sha", "state", "label"}
        assert o.get(f"{base}/export.json").json()["cases"] == [] or rid not in [x.get("id") for x in o.get(f"{base}/export.json").json()["cases"]]
        before = len(o.get(f"{base}/export.json").json()["cases"])
        assert o.post(f"{base}/{rid}", json={"state": "nonsense"}).status_code == 400
        assert o.post(f"{base}/999999", json={"state": "kept"}).status_code == 404
        assert o.post(f"{base}/{rid}", json={"state": "kept"}).json() == {"id": rid, "state": "kept"}
        with db.use(db.DB): real = db.q("SELECT 1 FROM messages WHERE id=? AND thread_id=?", (mid, tid))
        if real:   # the demo student chats in the same database the owner's page reads
            out = o.get(f"{base}/export.json").json()["cases"]; assert len(out) == before + 1 and set(out[-1]) == {"reason", "build_sha", "earlier", "reply"}
            assert o.get(f"{base}/{rid}").json()["earlier"][-1]["text"] == "what should I say on a sales call?"


def test_the_picker_sends_the_codes_the_server_knows():
    src = (WEB / "AgentPlus.tsx").read_text(encoding="utf-8"); codes = re.findall(r'\["([a-z_]+)", "', src[src.index("const WRONG"):src.index("export function MsgActions")])
    assert codes == list(RR.REASONS) and "Something looks wrong" in src and '"Wrong client", "Repeated script"' in src
