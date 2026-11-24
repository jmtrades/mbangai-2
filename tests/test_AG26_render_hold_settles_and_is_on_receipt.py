"""LAUNCH_MASTER P0-03 / AG-26 (export part): a finished render's "hold -60" row stayed a raw "hold" in /api/credits/history.csv for
ever, so the member saw a hold that never settled or came back. The export shows each hold as what it became: a charge once the work
finished, "(given back)" when released, "(in progress)" while it runs. Success, failure and timeout (swept). DEMO client workspace;
no network, no provider calls."""
import csv
import io
import uuid

import pytest

from operator_ai import billing_view, credits, db, price_book, tenancy, usage

PW = "correct-horse-battery-1"


@pytest.fixture
def ws(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    with db.use(db.DB): db.init()
    t = f"ag26{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "QA TEST Holds", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        assert price_book.v2_enabled() and credits._charged()
        credits.set_plan("growth"); credits._wallet()
        yield t


def _rows():
    return list(csv.DictReader(io.StringIO(billing_view.history_csv())))


def test_AG26_render_hold_settles_and_is_on_receipt_success(ws):
    with usage.hold("media_render", 1, "inhouse image QA-ok"):
        pass
    r = [x for x in _rows() if "QA-ok" in x["detail"]]
    assert r and all(x["what"] != "hold" for x in r), r
    assert r[0]["what"] == "debit" and float(r[0]["credits"]) < 0, r


def test_AG26_render_hold_released_on_failure(ws):
    with pytest.raises(RuntimeError):
        with usage.hold("media_render", 1, "inhouse image QA-fail"):
            raise RuntimeError("render failed")
    r = [x for x in _rows() if "QA-fail" in x["detail"]]
    assert r and any("given back" in x["detail"] for x in r if float(x["credits"]) < 0), r


def test_AG26_render_hold_in_progress_then_swept(ws):
    hid = credits.reserve_action("media_render", 1, job_id="QA-slow", detail="inhouse image QA-slow")
    r = [x for x in _rows() if "QA-slow" in x["detail"] and float(x["credits"]) < 0]
    assert r and "in progress" in r[0]["detail"], r
    credits.release(hid, "expired")
    r = [x for x in _rows() if "QA-slow" in x["detail"] and float(x["credits"]) < 0]
    assert "given back" in r[0]["detail"], r
