import httpx, json, time
B="http://127.0.0.1:8897"; c=httpx.Client(base_url=B, timeout=120); L=[]
def step(n, ok, d=""): L.append((n, bool(ok), str(d)[:160])); print(("PASS" if ok else "FAIL"), n, str(d)[:160])
r=c.post("/api/auth/login", json={"username":"qa-webinar-member","password":open("/tmp/wbe2e/pw").read().strip()}); step("login fresh member", r.status_code==200, r.status_code); c.headers["x-session"]=r.cookies.get("opai_session") or ""
r=c.post("/api/webinar", json={"text":"run a webinar on getting booked calls from Instagram for my offer Client Engine Coaching £2,000 on Thursday at 7pm (demo test)","demo":True}); step("plan+build", r.status_code==200, r.text[:160])
ev=r.json().get("event") or r.json(); eid=ev.get("id"); print("eid", eid)
d=c.get(f"/api/webinar/{eid}").json(); e=d.get("event",d)
p=e.get("plan",{}); step("plan: 7 segments, slides w/ notes, no names", len(p.get("run_of_show",[]))==7 and all(s.get("notes") for s in p.get("slides",[])) and not any(n in json.dumps(p) for n in ("MBang","Haynes","Fladlien","Devin")), f"{len(p.get('slides',[]))} slides")
site=(e.get("site") or {}); slug=site.get("slug"); step("site built", bool(slug), slug)
for pg in ("register","confirm","replay"):
    r=c.get(f"/s/{slug}/{pg}"); step(f"page {pg}", r.status_code==200, r.status_code)
r=c.post(f"/api/webinar/{eid}/schedule", json={"text":"next thursday 7pm","tz":"Europe/London"}); step("schedule", r.status_code==200, r.text[:140])
r=c.get(f"/w/{eid}/event.ics"); step(".ics", "BEGIN:VEVENT" in r.text, r.headers.get("content-type"))
r=httpx.post(f"{B}/s/{slug}/submit", data={"name":"QA Test Registrant (TEST)","email":"qa-registrant@example.test","_page":"register"}, follow_redirects=False); step("public registration", r.status_code in (200,303), r.status_code)
r=c.post(f"/api/webinar/{eid}/registrants", json={"demo":True,"sync":True}); step("registrants (demo+sync)", r.status_code==200, r.text[:140])
r=c.post(f"/api/webinar/{eid}/queue", json={"kind":"reminders"}); j=r.json(); step("reminders queued for approval", j.get("status") in ("awaiting","needs_email_connected"), j)
r=c.get(f"/api/webinar/{eid}/deck.pptx"); step("deck pptx", r.status_code==200 and r.content[:2]==b"PK", len(r.content))
r=c.get(f"/api/webinar/{eid}/deck.html"); step("deck html", r.status_code==200, len(r.text))
pp=c.get(f"/api/webinar/{eid}").json(); ppl=pp.get("people") or {}
ppl=json.load(open(f"/workspace/webinar-stage-data/webinars/{eid}/people.json")); tok=next(v["token"] for v in ppl.values() if not v.get("demo"))  # = the personal room link in the reminder email
c.post(f"/api/webinar/{eid}/schedule", json={"starts":time.time()-60,"tz":"Europe/London"}); r=httpx.get(f"{B}/w/{eid}/room", params={"r":tok}); step("watch room renders", r.status_code==200 and "SL=" in r.text, r.status_code)
open("/tmp/wbe2e/room_url","w").write(f"{B}/w/{eid}/room?r={tok}")
r=httpx.post(f"{B}/w/{eid}/ping", json={"r":tok,"s":15}); step("attendance ping", r.json().get("ok"), r.text)
r=httpx.post(f"{B}/w/{eid}/chat", json={"r":tok,"text":"(TEST) How long is the programme?"}); step("chat", r.json().get("ok"), r.text)
r=httpx.post(f"{B}/w/{eid}/offer", json={"r":tok}); step("offer click", r.json().get("ok"), r.text)
st=c.get(f"/api/webinar/{eid}").json().get("stats",{}); step("attendance recorded", st.get("attended",0)>=1 and st.get("offer_clicks",0)>=1, st)
for seg in ("attended","no_show"):
    j=c.post(f"/api/webinar/{eid}/queue", json={"kind":"followup","segment":seg}).json(); step(f"followup {seg} queued", j.get("status") in ("awaiting","needs_email_connected"), j)
r=c.post(f"/api/webinar/{eid}/bought", json={"email":"qa-registrant@example.test"}); step("mark bought", r.status_code==200, r.text[:100])
j=c.post(f"/api/webinar/{eid}/queue", json={"kind":"followup","segment":"bought"}).json(); step("followup bought queued", j.get("status") in ("awaiting","needs_email_connected"), j)
r=c.get("/api/webinar"); step("list + adapters", r.status_code==200, json.dumps(r.json().get("adapters",{}))[:160])
json.dump({"eid":eid,"slug":slug,"steps":L}, open("/tmp/wbe2e/result.json","w"))
print(sum(1 for s in L if s[1]), "/", len(L))
