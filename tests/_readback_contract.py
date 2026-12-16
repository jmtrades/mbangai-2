"""Phase H, part 2 (15 Dec 2026, evening): the contract every connector write's read-back ("verify") must meet.

A case is a dict:
  area     the exec_hub area id, e.g. "pipedrive"
  op       the op name, e.g. "create"
  conn     the stored connection fields the area reads from ctx["conn"], e.g. {"token": "t", "api_domain": "https://acme.pipedrive.com"}
  payload  what the member asked for (the op's payload)
  res      what the op's run() returned after the provider accepted the write (it carries the id the read-back looks up)
  get      a piece of the URL the read-back must GET (it must contain the id from `res`, so the test proves the right thing is read)
  found    the provider's recorded answer when the thing is there
  link     optional: the https link the reply must carry when found
  other    optional: a 200 answer that shows a DIFFERENT thing; when given, it must be treated as "not there"

`run(net, case)` checks all of it against recorded answers. No network."""
import pytest

from operator_ai import exec_hub as hub
from tests.exec_fakes import Resp

WRITES = ("POST", "PUT", "PATCH", "DELETE")


def _ctx(case): return {"conn": dict(case.get("conn") or {}), "mode": "live", "action": None, "conn_stamp": None}


def _confirm(case, res=None):
    hub.load_areas()
    h = hub.Http(case["area"], "live", "xdemo")
    return hub._confirm(case["area"], case["op"], h, dict(case["payload"]), dict(case["res"] if res is None else res), _ctx(case))


def run(net, case, monkeypatch=None):
    hub.load_areas()
    o = hub.AREAS[case["area"]]["ops"][case["op"]]
    assert callable(o.get("verify")), f"{case['area']}.{case['op']} has no read-back"
    lab = hub.AREAS[case["area"]]["label"]

    # 1. the provider shows it: confirmed, with the link when there is one, and nothing but reads went out
    net.routes.clear(); del net.calls[:]
    net.on("GET", case["get"], case["found"])
    out = _confirm(case)
    assert out.get("confirmed") is True, (case["area"], case["op"], out)
    assert net.calls and all(c["method"] == "GET" for c in net.calls), [(c["method"], c["url"]) for c in net.calls]
    assert any(case["get"] in c["url"] for c in net.calls)
    if case.get("link"): assert out.get("link") == case["link"]
    if out.get("link"): assert str(out["link"]).startswith("https://")
    for k, v in case["res"].items(): assert out.get(k) == v or k == "link"   # the op's own result is kept

    # 2. the provider says it is not there: held as unknown (never "done", never sent again)
    net.routes.clear(); del net.calls[:]
    net.on("GET", case["get"], Resp(404, {"message": "Not found"}))
    with pytest.raises(hub.ExError) as e: _confirm(case)
    assert e.value.kind == "unknown" and lab in str(e.value)
    assert all(c["method"] == "GET" for c in net.calls)

    # 3. the provider is busy: the write is not called failed and not called checked
    for code in (429, 500):
        net.routes.clear(); del net.calls[:]
        net.on("GET", case["get"], Resp(code, {"message": "busy"}))
        out = _confirm(case)
        assert out.get("confirmed") is False, (code, out)
        assert all(c["method"] == "GET" for c in net.calls)

    # 4. a 200 that shows a different thing is not a confirmation
    if case.get("other") is not None:
        net.routes.clear(); del net.calls[:]
        net.on("GET", case["get"], case["other"])
        with pytest.raises(hub.ExError) as e: _confirm(case)
        assert e.value.kind == "unknown"

    # 5. a 2xx that carried no id at all is never a confirmation, and nothing is looked up
    idk = [k for k in case["res"] if hub._ID_KEY.search(str(k))]
    if idk:
        net.routes.clear(); del net.calls[:]
        net.on("GET", case["get"], case["found"])
        with pytest.raises(hub.ExError) as e: _confirm(case, {**case["res"], **{k: None for k in idk}})
        assert e.value.kind == "unknown" and not net.calls
