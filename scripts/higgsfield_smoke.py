"""Owner-operated diagnostics only. Default is offline. Run from the repository root.

Live mode requires --execute --tenant T --message M --max-usd N, and optional
--only PATH. M must be an assistant message in the owner's own DEMO thread.
Supply only fictional media URLs via the private environment, never CLI arguments.
"""
import argparse
import contextlib
import json
import math
import os
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from operator_ai import higgsfield_registry as registry

BRIEF="A blue ceramic bowl rotates in a sunlit workshop. Static camera and textured clay."


def sample(row, live=False):
    media = {"STILL":os.getenv("MBANG_SMOKE_STILL"), "END":os.getenv("MBANG_SMOKE_END"),
             "CLIP":os.getenv("MBANG_SMOKE_CLIP")} if live else {}
    def ref(name):
        value=media[name] if live else "https://example.org/sample.jpg"
        if not value:
            raise ValueError
        return value
    opts={"duration":3,"aspect_ratio":"9:16","sound":"off"}
    if "start" in row["roles"]:
        opts["image_url"]=ref("STILL")
    if row["capabilities"][0]=="keyframes":
        opts["last_image_url"]=ref("END")
    if row["capabilities"][0]=="reference":
        if "video_urls" in row["required"]:
            opts["video_urls"]=[ref("CLIP")]
        else:
            opts["image_urls"]=[ref("STILL")]
    body=registry.adapt(row["path"],BRIEF,opts)
    return opts,body,registry.quote(row["path"],body.get("duration",1))


def demo_message(mid):
    from operator_ai import db
    rec=db.q("""SELECT t.username, t.title FROM threads t JOIN messages m ON m.thread_id=t.id
        JOIN users u ON u.username=t.username WHERE m.id=? AND m.role='assistant' AND u.role='owner'""",(mid,),one=True)
    if not rec or not str(rec["title"]).upper().startswith("DEMO"):
        raise ValueError("The test conversation must be marked DEMO.")
    return rec["username"]


def run_order(args,row,opts,q,user):
    from operator_ai import creative_jobs as jobs, agent, db
    inputs={k:v for k,v in opts.items() if k.endswith(("_url","_urls")) or k=="sound"}
    j=jobs.start(row["kind"],"9:16",BRIEF,user=user,pro=True,defer=True,seconds=q["units"] if row["kind"]=="video" else None,
                 confirmed_credits=q["credits"],studio_inputs=inputs,studio_paths=[row["path"]])
    if j.get("status")!="queued" or j.get("source")=="inhouse":
        return "BLOCKED"
    jid=j["id"]
    event=agent._late_event(args.message,{"kind":"creative","t":"card","spec":"DEMO","job":j})
    if not event:
        jobs.undeliverable(jid)
        return "UNDELIVERABLE"
    jobs._set(jid,card_mid=args.message,card_at=event["at"],awaiting_card=False,smoke=True)
    jobs.run(jid)
    result=jobs.get(jid)
    if not result or result.get("status")!="done":
        return "FAIL"
    meta=json.loads(db.q("SELECT meta FROM messages WHERE id=?",(args.message,),one=True)["meta"])
    saved=any((e.get("job") or {}).get("url")==result.get("url") for e in meta.get("events",[]))
    return "PASS" if (saved and (jobs.C.FILES/result["file"]).is_file()
        and any(r["id"]==jid and r.get("url")==result["url"] and r["message_id"]==args.message
                for r in agent.library({"username":user,"role":"owner"}) if r["type"]=="creative")) else "DELIVERY_CHECK_FAILED"


def main():
    p=argparse.ArgumentParser(description=__doc__)
    g=p.add_mutually_exclusive_group()
    g.add_argument("--execute",action="store_true")
    g.add_argument("--dry-run",action="store_true")
    p.add_argument("--tenant")
    p.add_argument("--message",type=int)
    p.add_argument("--max-usd",type=float,default=0)
    p.add_argument("--only",choices=list(registry.ENTRIES))
    args=p.parse_args()
    if args.execute and (not args.message or not args.tenant or not 0<args.max_usd<=75 or not math.isfinite(args.max_usd)):
        p.error("Live checks require an owner DEMO message and a finite USD ceiling up to 75.")
    from operator_ai import tenancy
    spent=0
    failed=False
    print("Endpoint | Check | Worst case USD")
    with tenancy.use(args.tenant) if args.execute else contextlib.nullcontext():
        if args.execute:
            if tenancy.is_client() and not tenancy.is_test(tenancy.current()):
                p.error("Only the owner workspace or an isolated test workspace is allowed.")
            user=demo_message(args.message)
        for path,row in registry.ENTRIES.items():
            if args.only and args.only!=path:
                continue
            try:
                opts,body,q=sample(row,args.execute)
                if not args.execute:
                    print(path,"DRY_OK",q["usd"],sep=" | ")
                    continue
                ceiling=max(row["usd_max"],q["usd"])
                if round(spent+ceiling,6)>args.max_usd:
                    print(path,"CAP_STOP",spent,sep=" | ")
                    return 2
                spent=round(spent+ceiling,6)
                state=run_order(args,row,opts,q,user)
            except Exception:
                state="CHECK_FAILED"
            print(path,state,spent,sep=" | ")
            failed |= state!="PASS"
    return int(failed)


if __name__=="__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit("Verification stopped. Check the test workspace, inputs and permissions.")
