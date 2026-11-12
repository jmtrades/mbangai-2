"""Phase 4: print every connector's status, as a member would see it, plus what the platform still owes. Names only: never a value.

    python scripts/connector_status.py            # table
    python scripts/connector_status.py --json     # machine-readable

Run it on the server (Render shell) to see the live picture: the result depends on which OPERATOR_* app keys that environment has.
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def rows():
    from operator_ai import connections as C, connector_states as cs, exec_hub
    exec_hub.load_areas()   # the connect areas register their connectors here
    v = C._load(); out = []
    for cid, c in list(C.CONN.items()):
        ls = cs.launch_state(cid, v); mv = cs.member_view(cid, v)
        out.append({"id": cid, "label": c["label"], "member_status": mv["status"], "launch_state": ls["state"],
                    "missing_env": ls["missing_env"], "platform_note": ls["reason"] if ls["state"] not in ("connected", "ready_to_connect") else ""})
    return out


def main():
    r = rows()
    if "--json" in sys.argv: print(json.dumps(r, indent=2)); return
    w = max(len(x["label"]) for x in r)
    for x in sorted(r, key=lambda x: (x["member_status"], x["label"])):
        extra = ("missing: " + ", ".join(x["missing_env"])) if x["missing_env"] else x["platform_note"]
        print(f"{x['label']:<{w}}  {x['member_status']:<12} {x['launch_state']:<24} {extra}")
    n = {}
    for x in r: n[x["member_status"]] = n.get(x["member_status"], 0) + 1
    print("\n" + ", ".join(f"{k}: {v}" for k, v in sorted(n.items())))


if __name__ == "__main__":
    main()
