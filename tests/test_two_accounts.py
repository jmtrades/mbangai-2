import os,sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))   # this checkout (a hard-coded /workspace/operator-ai shadowed `tests.*` imports for later files in a shared run)
def test_two_accounts(tmp_path):
    s=tmp_path/"send_log.csv"
    s.write_text("date,time_uk,handle,route,device,text,warning,account\n2026-10-21,13:22,fict_a,DM,phone,hi,none,juniormartin.ai\n2026-10-21,22:05,fict_b,planned (phone send),phone,hi,pending,junior.martinai\n2026-10-21,22:17,fict_c,phone send,phone,hi,none,junior.martinai\n2026-10-21,22:30,fict_d,phone send,phone,hi,Try again later,junior.martinai\n")
    t=tmp_path/"t.csv"; t.write_text("IG handle,DM sent (Y/N)\n")
    os.environ.update(OPERATOR_LIVE_SEND_LOG=str(s),OPERATOR_LIVE_TRACKER=str(t),OPERATOR_LIVE_ASSIGN=str(tmp_path/"none.csv"))
    from operator_ai import live_data as L
    f=L.funnel_by_account(); b=L.sends_by_account()
    assert f["juniormartin.ai"]["sent"]==1 and f["junior.martinai"]["sent"]==2 and f["combined"]["sent"]==3
    assert b["junior.martinai"]["2026-10-21"]=={"sent":2,"planned":1,"warnings":1}
    assert b["combined"]["2026-10-21"]["sent"]==3
