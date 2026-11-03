"""pass8: publish_app catches template forms in loops posting to missing routes, and sqlite tuple rows rendered as attributes (blank rows)."""
def test_template_forms_inside_loops_are_found():
    from operator_ai.agentpc import tools as T
    h = ['<form action="/add" method="post"></form>{% for b in bakes %}<form action="/complete/{{ b.id }}" method="post"></form>'
         '<form action="/delete/{{ b.id }}" method="POST"></form><form action="{{ url_for(\'x\') }}" method="post"></form>{% endfor %}<form action="/search"></form>']
    assert T._template_forms(h) == ["/add", "/complete/1", "/delete/1"]


def test_tuple_rows_bug_flagged_and_cleared():
    from operator_ai.agentpc import tools as T
    py = ["import sqlite3\nc = sqlite3.connect('x.db').cursor()\nrows = c.execute('select * from bakes').fetchall()\n"]
    h = ["{% for bake in bakes %}<td>{{ bake.loaf }}</td>{% if bake.completed %}x{% endif %}{% endfor %}"]
    assert T._tuple_rows_bug(h, py) == "bake.loaf"
    assert T._tuple_rows_bug(h, [py[0] + "conn.row_factory = sqlite3.Row\n"]) == ""
    assert T._tuple_rows_bug(["{% for bake in bakes %}<td>{{ bake[1] }}</td>{% endfor %}"], py) == ""


def test_publish_app_refuses_tuple_template(monkeypatch, tmp_path):
    from operator_ai.agentpc import tools as T, apps as A, sandbox as sb
    d = tmp_path / "bake"; (d / "templates").mkdir(parents=True)
    (d / "app.py").write_text("import sqlite3\ndef rows():\n    return sqlite3.connect('b.db').execute('select * from b').fetchall()\n")
    (d / "templates" / "index.html").write_text("{% for b in rows %}{{ b.loaf }}<form action=\"/del/{{ b.id }}\" method=\"post\"></form>{% endfor %}")
    monkeypatch.setattr(A, "available", lambda: True)
    monkeypatch.setattr(A, "publish", lambda key, dir, start, title: {"tok": "TOKTOKTOKTOK12", "url": "/p/TOKTOKTOKTOK12/", "dir": "bake", "start": ["python3", "app.py"], "files": 2})
    monkeypatch.setattr(A, "prune_member", lambda key, keep: None)
    class R:
        def __init__(self, code, allow=""): self.status_code, self.text, self.headers = code, "<html>ok</html>", {"allow": allow}
    probes = []
    def req(tok, method, path, timeout=10, **k):
        probes.append((method, path)); return R(200) if method == "GET" else R(200, "OPTIONS, POST")
    monkeypatch.setattr(A, "request", req)
    monkeypatch.setattr(sb, "safe_path", lambda key, rel: tmp_path / rel)
    class C: key, links = "k", []
    out = T.publish_app(C(), {"dir": "bake"})
    assert out.startswith("NOT DONE") and "b.loaf" in out and ("OPTIONS", "/del/1") in probes and C.links == []
    # route missing on the server -> named
    monkeypatch.setattr(A, "request", lambda tok, method, path, timeout=10, **k: R(200) if method == "GET" else R(404))
    out = T.publish_app(C(), {"dir": "bake"})
    assert out.startswith("NOT DONE") and "/del/1" in out
