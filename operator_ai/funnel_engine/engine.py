"""build(): discovery -> reference selection -> blueprint -> generation -> gate, with up to 2 re-seeds on a distinctness
collision and a fallback-copy regeneration on an originality failure. Nothing is published here; publishing stays an
approval card (sites / publish_site). Demo intakes are labelled and can't be published."""
from . import discovery, blueprint as B, generate as G, gate as Q

MAX_RESEED = 2


def candidates(disc, captured=None):
    """Teardowns for the ranked funnels: captured ones when available (capture.py), house references otherwise."""
    out = []
    captured = captured or {}
    for f in disc.get("funnels") or []:
        h = f["host"]
        if h.startswith("house://"):
            out.append({"teardown": B.from_house(h.split("://", 1)[1]), "score": f["score"], "evidence": {"days_active": f["days_active"], "ads": f["ads"], "url": h}})
        elif h in captured:
            td = dict(captured[h]); td.setdefault("evidence", {"days_active": f["days_active"], "ads": f["ads"]})
            out.append({"teardown": td, "score": f["score"], "evidence": {"days_active": f["days_active"], "ads": f["ads"], "url": td.get("source_url")}})
    if not out:
        out.append({"teardown": B.from_house("R-001"), "score": 1.0, "evidence": {"url": "house://R-001"}})
    return out


def build(intake, tenant_id, member=None, disc=None, captured=None, refs=(), others=(), use_llm=True, owner=False, ftype=None):
    member = member or {"proof": intake.get("proof") or []}
    disc = disc if disc is not None else discovery.discover(intake.get("niche") or "", intake.get("offer") or "", ftype or intake.get("funnel_type") or "webinar",
                                                            intake.get("countries") or ["GB"], intake.get("links_text") or "")
    cands = candidates(disc, captured)
    primary, secondaries = B.select(cands, ftype or intake.get("funnel_type") or "webinar")
    proof = list(member.get("proof") or [])
    tries, salt, gate, bp, out = [], "", None, None, None
    for attempt in range(MAX_RESEED + 1):
        bp = B.build(primary["teardown"], [s["teardown"] for s in secondaries], intake=intake, tenant_id=f"{tenant_id}{salt}", proof_items=proof)
        bp["niche"] = intake.get("niche")
        out = G.build(bp, intake, member, use_llm=use_llm)
        gate = Q.run(out, bp, primary["teardown"], refs=refs, others=others, guarantee_ok=bool(intake.get("guarantee")))
        if not gate["originality"]["ok"] and use_llm:
            out = G.build(bp, intake, member, use_llm=False)          # deterministic copy carries no reference sentences
            gate = Q.run(out, bp, primary["teardown"], refs=refs, others=others, guarantee_ok=bool(intake.get("guarantee")))
        tries.append({"attempt": attempt, "failed": gate["failed"], "max_similarity": gate["distinctness"]["max_similarity"]})
        if gate["distinctness"]["ok"]: break
        salt = f"#reseed{attempt + 1}"
    flagged = not gate["ok"]
    evidence = [c["evidence"] for c in [primary] + list(secondaries)]
    return {"pages": out["pages"], "ics": out["ics"], "todos": out["todos"], "blueprint": bp, "gate": gate, "attempts": tries, "flagged": flagged,
            "why": Q.why_card(evidence, owner=owner), "sources": {"used": disc.get("providers_used"), "skipped": disc.get("providers_skipped"), "notes": disc.get("notes")},
            "demo": out["demo"], "publishable": gate["ok"] and not out["demo"], "fingerprint": gate["fingerprint"] | {"copy": Q.fingerprint(bp, out["pages"]["register"])["copy"], "niche": intake.get("niche")}}
