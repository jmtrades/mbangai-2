"""P9 #18: the Appendix F 5-niche funnel eval. Offline: no token, no AI, nothing published. For each niche it runs discovery (house +
member links only), builds a draft with the deterministic copy, saves the register page, the gate scores, and a screenshot when a local
Chrome is available. Output: qa/funnel_evals/<YYYY-MM-DD>/. Run: python scripts/funnel_eval.py"""
import datetime as dt, json, os, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.pop("OPERATOR_META_AD_LIBRARY_TOKEN", None); os.environ.pop("OPERATOR_FOREPLAY_API_KEY", None)
from operator_ai.funnel_engine import discovery, engine as EN, gate as Q   # noqa: E402

NICHES = [("business coaching", "1:1 coaching for new coaches", "new coaches with no clients", "sign their first three clients"),
          ("fitness for busy mums", "a 5-day home workout challenge", "busy mums with 20 minutes a day", "build a workout habit that sticks"),
          ("b2b saas", "a churn audit for SaaS teams", "SaaS founders with high churn", "keep more customers past month one"),
          ("dental clinic", "invisible aligners", "adults who hide their smile", "smile in photos again"),
          ("online language tutoring", "a 10-week Spanish speaking club", "adult beginners who freeze when speaking", "hold a relaxed conversation")]


def main(out_root="qa/funnel_evals"):
    day = dt.date.today().isoformat(); out = Path(out_root) / day; out.mkdir(parents=True, exist_ok=True)
    chrome = None
    try:
        from operator_ai import chrome_bin; chrome = chrome_bin.path() if chrome_bin.available() else None
    except Exception: chrome = None
    rows, fps = [], []
    for i, (niche, offer, audience, outcome) in enumerate(NICHES, 1):
        intake = {"niche": niche, "offer": offer, "audience": audience, "outcome": outcome, "funnel_type": "webinar", "demo": True,
                  "event": {"start": "2030-01-10T19:00:00", "tz": "Europe/London", "minutes": 60, "replay": "none", "title": "Free training"}}
        r = EN.build(intake, f"eval{i}", others=fps, use_llm=False)
        fps.append({k: r["fingerprint"][k] for k in ("variants", "identity", "ref_id", "niche")})   # structure only, as across workspaces
        slug = f"{i:02d}-{niche.replace(' ', '-')}"; d = out / slug; d.mkdir(exist_ok=True)
        (d / "register.html").write_text(r["pages"]["register"], encoding="utf-8", newline="\n")
        g = r["gate"]
        shot = ""
        if chrome:
            try:
                subprocess.run([chrome, "--headless=new", "--disable-gpu", "--no-sandbox", "--force-prefers-reduced-motion", f"--screenshot={(d / 'register.png').resolve()}", "--window-size=1280,2400",
                                (d / "register.html").resolve().as_uri()], timeout=60, capture_output=True)
                shot = "register.png" if (d / "register.png").exists() else ""
            except Exception: shot = ""
        row = {"niche": niche, "ref_id": r["blueprint"]["ref_id"], "sections": [s["type"] for s in r["blueprint"].get("sections", [])] if isinstance(r["blueprint"].get("sections"), list) else None,
               "gate_ok": g["ok"], "failed": g["failed"], "structure": g.get("structure"), "truth_ok": (g.get("truth") or {}).get("ok"),
               "distinctness": g["distinctness"], "originality_ok": g["originality"]["ok"], "attempts": r["attempts"], "screenshot": shot,
               "sources": r["sources"]["used"]}
        (d / "gate.json").write_text(json.dumps(row, indent=2, default=str), encoding="utf-8", newline="\n"); rows.append(row)
    summary = {"date": day, "mode": "offline (no token, no AI, demo drafts, nothing published)", "niches": len(rows),
               "distinct_references": len({r["ref_id"] for r in rows}), "gate_ok": sum(r["gate_ok"] for r in rows), "rows": rows,
               "blind_review": "Pending: Junior's blind review of the screenshots (Appendix F). Not done by the agent."}
    (out / "summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8", newline="\n")
    print(json.dumps({k: summary[k] for k in ("date", "niches", "distinct_references", "gate_ok")}), "->", out)
    return summary


if __name__ == "__main__":
    main()
