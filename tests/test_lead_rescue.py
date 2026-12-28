from operator_ai import live_data,outreach_loop


def test_approval_and_opt_out(monkeypatch):
    monkeypatch.setattr(live_data,"paused",lambda:False)
    prospect={"stages":{"sent":True,"closed":False,"booked":False,"replied":False},"touches":1,
              "days_quiet":5,"id":1,"outcome":"","name":"DEMO Studio","next_step":"Check in"}
    def queue(rows,by):
        assert [r["name"] for r in rows]==["DEMO Studio"]
        return {"queued":[{"status":"awaiting_approval"}]}
    monkeypatch.setattr(outreach_loop,"queue_rescue_dms",queue)
    out=live_data.lead_rescue([prospect,dict(prospect,id=2,name="DEMO Opted out",opted_out=True)],queue_dms=True)
    assert out["sent"]==0 and out["queued"][0]["status"]=="awaiting_approval"
    assert all(l["lead"].startswith("DEMO") for l in out["leads"])
