import asyncio
import hashlib
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from tests.audit596_kit import client, me, model_off, A, turn


def test_claim_ownership(monkeypatch):
    from operator_ai import whop_billing as whop,auth,tenancy,buyer
    owner = "demo-a@example.invalid"
    target = "demo-b@example.invalid"
    monkeypatch.setattr(auth,"current",lambda req:{"username":owner})
    monkeypatch.setattr(tenancy,"is_client",lambda: True)
    monkeypatch.setattr(tenancy,"current",lambda:{"id":"demo-a"})
    monkeypatch.setattr(buyer,"client_ip",lambda req:"127.0.0.1")
    limits=[]
    monkeypatch.setattr(whop,"_limited",lambda k,*a:limits.append(k))
    linked=[]
    codes=[]
    monkeypatch.setattr(whop,"claim_by_email",lambda *args:linked.append(args) or {"linked":True,"packs":0,"videos":0})
    monkeypatch.setattr(whop,"_send_claim_code",lambda _,code:codes.append(code) or True)
    def claim(**fields):
        async def body(): return {"email":target,**fields}
        return asyncio.run(whop.claim_email_route(SimpleNamespace(json=body)))
    with pytest.raises(HTTPException) as err: claim()
    assert err.value.status_code==403 and not linked
    assert set(limits)=={"claim:"+owner,"claim_ip:127.0.0.1"}
    assert claim(request_code=True)["verification_required"]
    with pytest.raises(HTTPException): claim(code="invalid")
    assert not linked
    claim(code=codes.pop())
    assert linked==[("demo-a",target)]


def test_upload_resources(tmp_path,monkeypatch):
    from operator_ai import uploads, video_ads,footage_import as imp
    src=tmp_path/"DEMO.mp4"
    src.write_bytes(b"DEMO")
    folder=tmp_path/"files"
    folder.mkdir()
    monkeypatch.setattr(uploads,"_dir",lambda _:folder)
    monkeypatch.setattr(uploads,"_refuse_known_bad",lambda *a,**kw:None)
    def probe(path,**kwargs):
        assert not src.exists() and path.parent==folder and path.stat().st_size==4
        raise StopIteration
    monkeypatch.setattr(video_ads,"probe",probe)
    monkeypatch.setattr(type(src),"read_bytes",lambda *a:pytest.fail("whole file read"))
    with pytest.raises(StopIteration): uploads.save_video("demo@example.invalid",src.name,src)
    closed=[]
    monkeypatch.setattr(imp,"FETCH",None)
    monkeypatch.setattr(imp,"_http",lambda u:(u,SimpleNamespace(headers={"content-type":"text/html"},close=lambda:closed.append(True))))
    with pytest.raises(imp.ImportError_): imp._download_http("https://demo.example.invalid/test.mp4",folder)
    assert closed


def test_roles_and_shots(monkeypatch,tmp_path):
    from operator_ai import browse
    monkeypatch.setattr(browse,"shots_dir",lambda:tmp_path)
    name="a"*16
    path=tmp_path/(name+"_desk.jpg")
    path.write_bytes(b"DEMO")
    c=client("student")
    try:
        assert c.get(A+"/shots/"+path.name).status_code==404
        (tmp_path/(name+".owner")).write_text(hashlib.sha256(me(c)["username"].encode()).hexdigest())
        assert c.get(A+"/shots/"+path.name).status_code==200
        assert c.get("/api/owner/personality").status_code==403
        assert c.get("/api/corpus").status_code==403
        assert not {"llm","ads_mode"} & c.get("/api/config").json().keys()
        for url in ("/acceptable-use","/terms","/ai-disclaimer"):
            r=c.get(url)
            assert r.status_code==200 and "programme" not in r.text.lower()
    finally: c.__exit__(None,None,None)


def test_legacy_scope_and_image(monkeypatch):
    from operator_ai import threads
    from PIL import Image
    from io import BytesIO
    model_off(monkeypatch)
    c=client()
    try:
        tid=threads.create(me(c),"DEMO private client")
        threads.add_message(tid,"user","DEMO",meta={"client_id":"demo-one"})
        assert not threads.scoped([{"id":tid}])
        assert threads.scoped([{"id":tid}],"demo-one")
        from operator_ai import member_memory, member_momentum, office, mbang
        u = me(c)
        title = "DEMO isolated brief"
        member_memory.save(u["username"], "deliverable", title, tid=tid, key="dl:401")
        mbang.save(u["username"], "ads", title, title, title, [], {"for_client":"demo-one"}, None, False)
        assert title in str(mbang.deliverables(u["username"], for_client="demo-one"))
        assert title not in str(mbang.deliverables(u["username"], for_client=""))
        assert title not in str(office.feed(u))
        assert title not in str(member_momentum.made(u["username"]))
        assert all(row["id"] != tid for row in threads.list_threads(u))
        buf=BytesIO()
        Image.new("RGB",(320,160)).save(buf,"PNG")
        r=c.post(A+"/uploads",params={"name":"DEMO.png"},headers={"Content-Type":"image/png"},content=buf.getvalue())
        assert r.status_code==200
        fid=r.json()["id"]
        tid,_=turn(c,"Describe this DEMO photo",attachments=[fid])
        stored=c.get(A+"/threads/"+str(tid))
        assert fid in stored.text and "image" in stored.text
        for prefix in (A,"/api/assistant/agent"):
            assert c.get(prefix+"/uploads/"+fid).content == buf.getvalue()
    finally: c.__exit__(None,None,None)


def test_render_expiry(monkeypatch):
    from operator_ai import creative_jobs as jobs,creatives,api_mbang
    row={"id":"cr123","status":"queued","kind":"DEMO","created":1,"shots":[{}],"awaiting_card":True}
    monkeypatch.setattr(creatives,"pending",lambda:[row])
    monkeypatch.setattr(jobs,"_load",lambda:{"cr123":row})
    monkeypatch.setattr(jobs,"_save",lambda *_:None)
    monkeypatch.setattr(jobs,"_release_failed_slot",lambda *_:None)
    monkeypatch.setattr(jobs,"_release_studio",lambda *_:None)
    assert not api_mbang.creatives_job("cr123",{"role":"owner"})["pollable"]
    assert jobs.sweep_stale(999999)==1
    assert row["status"]=="failed" and "Nothing was charged" in row["message"]


def test_bounded_scan():
    from operator_ai.workspace_scan import bounded
    data, info=bounded(list(range(50)),str,cap=5)
    assert len(data)==5 and info["partial"] and info["truncated_note"]


@pytest.mark.parametrize("version", [1, 2])
def test_private_export_parity(version,monkeypatch):
    from io import BytesIO
    import re
    import zipfile
    import zlib
    from operator_ai import mbang, api_mbang, deliverable_export, system_builder
    model_off(monkeypatch)
    c = client("student")
    try:
        u = me(c)
        raw = "The programme's messaging framework. (add booking link)\n\n_AI-generated draft by MBang AI._"
        did = mbang.save(u["username"], "ads", "DEMO programme", "DEMO", raw, [],
                         {"version":version, "ai":False}, None, True)
        with pytest.raises(HTTPException) as denied:
            api_mbang.md(did, {"role":"member","username":"demo-other@example.invalid"})
        assert denied.value.status_code == 404
        docs = {}
        monkeypatch.setattr(system_builder,"save",lambda _,kind,title,files,meta: docs.update(files) or {"id":"demo"})
        deliverable_export.export(u, {"id": did})
        def docx(blob):
            with zipfile.ZipFile(BytesIO(blob)) as archive:
                return archive.read("word/document.xml").decode()
        pdf = next(x for name,x in docs.items() if name.endswith(".pdf"))
        assert pdf.startswith(b"%PDF")
        payload = b" ".join(zlib.decompress(block) for block in re.findall(rb"\nstream\n(.*?)\nendstream",pdf,re.S))
        for text in (payload.decode("latin1"),api_mbang.md(did,u).body.decode(),
                     api_mbang.pr(did,u).body.decode(),docx(api_mbang.docx(did,u).body)):
            assert f"v{version}" in text and "UTC" in text
            assert not re.search(r"programme|AI-generated draft|add booking link",text,re.I)
    finally:
        c.__exit__(None,None,None)


def test_mini_root_and_owner_gates(monkeypatch):
    import re
    from operator_ai import api_v5
    model_off(monkeypatch)
    c = client("owner")
    try:
        home = c.get("/mini", follow_redirects=False)
        assert home.status_code == 302 and home.headers["location"] == "/"
        assert c.get("/api/corpus").status_code == 200
        assert "llm" in c.get("/api/config").json()
        for role in ("owner","student"):
            u = {**me(c),"role":role}
            assert not re.search(r"(?i)\b(course|programme|SOP)\b",str(api_v5.ws_home(u)["tools"]))
            crm = str(api_v5.ghl_home(u))
            assert not re.search(r"(?i)live_ghl_enabled|vault|token|GHL Private Integration",crm)
    finally:
        c.__exit__(None,None,None)


def test_approval_hides_transport_details(monkeypatch):
    from operator_ai import db
    model_off(monkeypatch)
    c = client("owner")
    try:
        qid = db.enqueue(None, "telegram", "telegram reply", "telegram (MOCK transport)",
                         "DEMO", "DEMO", "DEMO draft", {"channel_message": 1,
                         "transport": "mock", "go_live": "needs a Telegram bot token"}, True)
        item = next(row for row in c.get("/api/queue").json() if row["id"] == qid)
        assert item["channel"] == "Telegram (practice)"
        assert item["meta"]["go_live"] == "needs a connected Telegram bot"
    finally:
        c.__exit__(None,None,None)
