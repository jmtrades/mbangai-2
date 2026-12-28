from io import BytesIO
from zipfile import ZipFile
from operator_ai import client_memory, member_momentum
from tests.audit596_kit import client, model_off, me, turn, A


def test_two_client_threads(monkeypatch):
    model_off(monkeypatch)
    c = client()
    try:
        user = me(c)
        profile, _ = client_memory.add(user,"DEMO Studio",research=False)
        cid = profile["id"]
        def thread():
            response = c.post(A+"/threads",json={"for_client":cid})
            assert response.status_code==200
            return response.json()["id"]
        tid, saved = turn(c,"Our monthly Google Ads budget is £4,500 and our offer is fitness coaching.",thread())
        assert "£4,500" in saved["text"] and "practice" not in saved["text"].lower(), saved["text"]
        assert not saved["meta"].get("deliverables")
        _, ans = turn(c,"What is their Google Ads budget and offer?",thread())
        assert "£4,500" in ans["text"] and "fitness coaching" in ans["text"] and "connected" not in ans["text"], ans["text"]
        assert "4,500" not in c.get(A+"/memory/all").text
        assert "4,500" not in c.get(A+"/library").text
        assert tid not in [t["id"] for t in c.get(A+"/threads").json()["items"]]
        assert tid in [t["id"] for t in c.get(A+"/threads",params={"client_id":cid}).json()["items"]]
        assert not member_momentum._last_chat(user["username"]) or member_momentum._last_chat(user["username"])["id"] != tid
        client_memory.remove(user,cid)
        data = c.get(f"{A}/threads/{tid}").json()
        assert data["client_removed"] and data["messages"]
    finally:
        c.__exit__(None,None,None)


def test_docx_upload(monkeypatch):
    model_off(monkeypatch)
    c = client()
    try:
        buf = BytesIO()
        with ZipFile(buf,"w") as z:
            for part, lines in {"document":["DEMO brief","CTA: Book a free consultation","No before-and-after promises and no guaranteed results."],"footer1":["Budget: £1,500","Approver: demo.owner@example.invalid"]}.items():
                body = "".join(f"<w:p><w:r><w:t>{s}</w:t></w:r></w:p>" for s in lines)
                z.writestr("word/"+part+".xml",'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'+body+'</w:body></w:document>')
        r = c.post(A+"/uploads",params={"name":"DEMO-brief.docx"},headers={"Content-Type":"application/vnd.openxmlformats-officedocument.wordprocessingml.document"},content=buf.getvalue())
        assert r.status_code==200
        _,ans = turn(c,"Summarise the key details and list any risks",attachments=[r.json()["id"]])
        for word in ("£1,500","demo.owner@example.invalid","No before-and-after","Risks"):
            assert word in ans["text"], ans["text"]
        assert "draft 1" not in ans["text"] and "What it asks for" not in ans["text"]
    finally:
        c.__exit__(None,None,None)
