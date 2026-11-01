"""Calculators are built for what was asked: calories get a real calorie/macro calc, unknown calculators get a designed spec, never a mislabelled ROI one."""
import json
from operator_ai import tools_builder as T
from operator_ai.areas import clients


def test_detect_kinds():
    assert T.detect("Build me a calorie calculator for my fitness clients") == "calories"
    assert T.detect("make me a macro calculator") == "calories"
    assert T.detect("build an ROI calculator for my coaching at £3000") == "roi"
    assert T.detect("make a pricing calculator: hours, hourly rate, margin") == "calc"


def test_expr_whitelist():
    ids = {"a", "b"}
    assert T._expr_ok("a*b/(1-b/100)", ids) and T._expr_ok("round(pow(a,2)+max(a,-b))", ids)
    for bad in ("alert(1)", "constructor", "a;b", "a*(b", "window.x", "a[0]", "`x`"):
        assert not T._expr_ok(bad, ids), bad


def test_calc_spec_render(monkeypatch):
    from operator_ai import llm
    spec = {"title": "Pricing", "sub": "s", "inputs": [{"id": "hours", "label": "Hours", "default": 10}, {"id": "Bad Id!", "label": "x", "default": 1}],
            "outputs": [{"label": "Price", "expr": "hours*50", "fmt": "money"}, {"label": "Evil", "expr": "fetch(1)", "fmt": "number"}], "note": "n"}
    monkeypatch.setattr(llm, "chat", lambda *a, **k: (spec, {}))
    sp = T.calc_spec("make a pricing calculator")
    assert [o["label"] for o in sp["outputs"]] == ["Price"] and [i["id"] for i in sp["inputs"]] == ["hours", "badid"]
    html = T.html_for({"slug": "s1", "title": "Pricing", "tool": "calc", "params": {"currency": "£", "spec": sp}}, "app")
    assert "hours*50" in html and "fetch" not in html and "eval(" not in html


def test_calc_spec_failure_is_honest(monkeypatch):
    from operator_ai import llm
    monkeypatch.setattr(llm, "chat", lambda *a, **k: ({}, {}))
    assert T.calc_spec("make a widget calculator") is None


def test_calories_page():
    html = T.html_for({"slug": "s2", "title": "Cal", "tool": "calories", "params": T.params("calories", "calorie calculator to lose fat")}, "app")
    assert "Mifflin" in html and "not medical advice" in html and "ROI" not in html


def test_client_add_splits_note():
    tool, a = clients.parse("Add a new client called DEMO Sam Patel. He prefers morning calls.", {"username": "o", "role": "owner"})
    assert tool == "client_add" and a["name"] == "DEMO Sam Patel" and a["note"] == "He prefers morning calls" and "note" not in clients.parse("add client Jo Smith", {"username": "o", "role": "owner"})[1]
    assert clients.parse("add client Acme Ltd, https://acme.com", {"username": "o", "role": "owner"})[1]["name"] == "Acme Ltd"

