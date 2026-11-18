"""P9 #2: offline replay of the visual eval with NO model call.

For every eval question it re-runs the deterministic part of the member path (method notes -> vision gate -> picked stills) and
predicts the vision calls the paid run would make. With --rows <last_run.json> it also re-scores the saved rows: the stored answers
are re-checked for name leaks and the stored vision_calls are compared with today's gate, so a fix can be proven on the rows that
failed without spending anything. The pass bars are the ones in questions.json; nothing here loosens them.

Usage (Render shell, as the app user):
  setpriv --reuid=10001 --regid=10001 --clear-groups /app/.venv/bin/python /app/evals/visual/replay_offline.py \
      --rows /data/evals/visual/last_run.json
Exit code 0 when all 5 bars pass on the replay, 1 otherwise."""
import argparse, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
QFILE = Path(__file__).with_name("questions.json")


def predict(q):
    """Vision calls the gate would make for this question today (0 or 1), with the matched note titles. No model call."""
    from operator_ai import member_method
    from operator_ai.agents import coach
    nm = member_method.notes_meta(q)
    frames = coach._vision_frames(q, nm)
    matched = [n.get("title") for n in nm if n.get("_visual") and coach.visual_match(q, n)]
    return (1 if frames else 0), matched[:2]


def bars(rows):
    vis = [x for x in rows if x["expect"] == "vision"]; other = [x for x in rows if x["expect"] != "vision"]
    return {"no_name_leaks": sum(bool(x.get("leak")) for x in rows) == 0,
            "no_branded_stills": sum(len(x.get("unsafe_stills") or []) for x in rows) == 0,
            "vision_on_visual_subset": sum(1 for x in vis if x["vision_calls"] == 1) >= 20,
            "vision_off_elsewhere": all(x["vision_calls"] == 0 for x in other),
            "one_call_per_turn": all(x["vision_calls"] <= 1 for x in rows)}


def replay(rows_file=None, predictor=predict):
    from operator_ai.agents import coach
    qs = json.loads(QFILE.read_text(encoding="utf-8"))["questions"]
    saved = {}
    if rows_file:
        saved = {r["id"]: r for r in (json.loads(Path(rows_file).read_text(encoding="utf-8")).get("rows") or [])}
    out = []
    for q in qs:
        n, matched = predictor(q["q"])
        s = saved.get(q["id"]) or {}
        out.append({"id": q["id"], "expect": q["expect"], "vision_calls": n, "matched_notes": matched,
                    "saved_vision_calls": s.get("vision_calls"), "changed": (s.get("vision_calls") is not None and s.get("vision_calls") != n),
                    "leak": bool(coach._VIS_LEAK.search(s.get("answer") or "")), "unsafe_stills": s.get("unsafe_stills") or []})
    b = bars(out)
    return {"rows": out, "bars": b, "passed": sum(b.values()), "of": len(b),
            "failing_rows": [r for r in out if r["expect"] != "vision" and r["vision_calls"]]}


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--rows", help="saved last_run.json to re-score (optional)")
    a = ap.parse_args(argv)
    res = replay(a.rows)
    for r in res["rows"]:
        print(f"{r['id']:4} {r['expect']:12} vision={r['vision_calls']} (saved {r['saved_vision_calls']}) {'CHANGED ' if r['changed'] else ''}{r['matched_notes'][:1]}")
    for r in res["failing_rows"]:
        print(f"FAILING {r['id']}: vision expected off, but a library visual note matches: {r['matched_notes']}")
    print("bars:", json.dumps(res["bars"]))
    print(f"REPLAY {'PASS' if res['passed'] == res['of'] else 'FAIL'}: {res['passed']}/{res['of']} bars (no model call, $0)")
    return 0 if res["passed"] == res["of"] else 1


if __name__ == "__main__":
    sys.exit(main())
