"""Package 10: personalised cold video / Loom pitch ARTIFACT (teaching basis S09, SOP sops/cold_video_pitch.txt lines 118-205).

build(prospect, member, strategy, process, cta, video=None) turns
  - prospect page evidence (Package 08 shape: facts with URLs + fetch timestamps + `inspected`; a plain dict is fine),
  - the member's offer and ONLY the proof the member supplied and marked verified (no borrowed results, no invented numbers),
  - ONE strategy, a clear process to revenue and a permissioned next step (the CTA),
into a structured script (observation -> one strategy -> process -> how we help -> proof -> objections -> CTA) plus a `grounding`
ledger that lists exactly which page facts / video frames / transcript lines were genuinely inspected and which could not be.

Hard rules (all tested): anything not inspected is BLOCKED and the script says so instead of pretending it was watched; a personal
video is only ever the member's own recording with consent (otherwise `video: not available`; no synthetic human selfie); exactly one
strategy; numbers in the script must come from the inputs; the rubric check reuses critique's cold-video rules (cvp_many, cvp_cpr,
cvp_cta); a script that does not reference the prospect's own facts fails `personalised`. Zero AI, nothing is sent or rendered."""
import json
import re
import time
import urllib.parse
from pathlib import Path

from . import config
from . import critique

KIND = "cold_video_pitch"
LABEL = "DRAFT cold video pitch script · not recorded, not sent"
TARGET_MIN, TARGET_MAX = 5, 15          # SOP: "Estimated Time: 5-15 minutes per video pitch"
WPM = 140                                # spoken pace used for the runtime estimate
SCREEN_SECONDS = 40                      # time spent on each on-screen item (a page fact, a process step, a proof item)
ORDINALS = ["First", "Second", "Third", "Fourth", "Fifth", "Sixth", "Seventh", "Eighth"]
MEDIA_KINDS = {"page", "video_frame", "transcript", "ad", "post", "profile", "website"}
_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
_ID = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,39}$")

class PitchError(ValueError):
    """Inputs that cannot make a truthful pitch (several strategies, no CTA, no prospect)."""

# ---------- input normalisation ----------
def _facts(prospect):
    """Prospect evidence -> list of fact dicts {text, url, fetched_at, kind, inspected, ref}. Accepts Package 08's `facts`
    list, its row shape (bio/page_title/verified/url) and any plain dict with a `facts` or `evidence` list."""
    out = []
    raw = prospect.get("facts") or prospect.get("evidence") or []
    for i, f in enumerate(raw):
        if isinstance(f, str): f = {"text": f}
        text = str(f.get("text") or f.get("fact") or "").strip()
        kind = str(f.get("kind") or "page").lower()
        if kind not in MEDIA_KINDS: kind = "page"
        insp = f.get("inspected")
        out.append({"text": text, "url": f.get("url") or prospect.get("url"), "fetched_at": f.get("fetched_at") or f.get("ts"), "kind": kind,
                    "inspected": bool(insp) if insp is not None else False, "ref": f.get("ref") or f"{kind}#{i + 1}",
                    "note": f.get("note") or ("" if insp else "not inspected (no inspected flag)")})
    if not raw and (prospect.get("bio") or prospect.get("page_title")):          # Package 08 row: the public page it read
        insp = bool(prospect.get("verified"))
        for k in ("page_title", "bio"):
            if prospect.get(k):
                out.append({"text": str(prospect[k]).strip(), "url": prospect.get("url"), "fetched_at": prospect.get("ts") or prospect.get("fetched_at"),
                            "kind": "page", "inspected": insp, "ref": f"page:{k}", "note": "" if insp else str(prospect.get("enrich_note") or "page not verified")})
    for m in prospect.get("media") or []:                                        # videos / transcripts the member says they looked at
        if isinstance(m, str): m = {"ref": m}
        kind = str(m.get("kind") or "video_frame").lower()
        if kind not in MEDIA_KINDS: kind = "video_frame"
        insp = bool(m.get("inspected"))
        out.append({"text": str(m.get("text") or m.get("observation") or "").strip(), "url": m.get("url"), "fetched_at": m.get("fetched_at"), "kind": kind,
                    "inspected": insp, "ref": m.get("ref") or f"{kind}#{len(out) + 1}", "note": m.get("note") or ("" if insp else "not reviewed")})
    return out

def _host(url):
    try: return (urllib.parse.urlsplit(url or "").hostname or "").lower().removeprefix("www.")
    except ValueError: return ""

def _page_word(facts, prospect):
    kinds = {f["kind"] for f in facts if f["inspected"]}
    if "website" in kinds or any(_host(f.get("url")) and not re.search(r"instagram|tiktok|youtube|facebook|x\.com|twitter", _host(f.get("url"))) for f in facts if f["inspected"]): return "website"
    if "ad" in kinds: return "ads"
    return "page"

def _strategy(strategy):
    if isinstance(strategy, (list, tuple, set)):
        if len(strategy) != 1: raise PitchError(f"one strategy only: got {len(strategy)}")
        strategy = list(strategy)[0]
    if isinstance(strategy, str): strategy = {"name": strategy}
    name = str(strategy.get("name") or "").strip(); summary = str(strategy.get("summary") or strategy.get("how") or "").strip()
    if not name: raise PitchError("the strategy needs a name")
    if re.search(r"\b(?:and|plus|or)\b[^,]{0,30}\bstrateg", name, re.I) or re.search(r"\b(?:another|second|a few) strateg", f"{name} {summary}", re.I):
        raise PitchError("one strategy only: the strategy text names more than one")
    return {"name": name, "summary": summary}

def _steps(process):
    steps = [str(s).strip() for s in (process if isinstance(process, (list, tuple)) else re.split(r"\n+|;\s*", str(process or ""))) if str(s).strip()]
    if not steps: raise PitchError("the process needs at least one step")
    return steps[: len(ORDINALS)]

def _cta(cta):
    if isinstance(cta, str): cta = {"ask": cta}
    cta = dict(cta or {})
    ask = str(cta.get("ask") or "").strip()
    if not ask: raise PitchError("the CTA needs an ask")
    if not cta.get("permissioned", True): raise PitchError("the next step must be permissioned (ask, don't push)")
    if critique.LINK.search(ask): raise PitchError("no booking link in a cold pitch: ask first, send the link after a yes")
    return {"ask": ask, "permissioned": True, "channel": str(cta.get("channel") or "email or DM")}

def _proof(member):
    """Only proof the member supplied AND marked verified is usable. Everything else is listed as withheld, never spoken."""
    used, withheld = [], []
    for i, p in enumerate(member.get("proof") or []):
        if isinstance(p, str): p = {"claim": p}
        claim = str(p.get("claim") or p.get("text") or "").strip()
        ok = bool(p.get("verified")) and bool(p.get("supplied_by_member", True)) and not p.get("borrowed")
        (used if ok else withheld).append({"claim": claim, "source": p.get("source"), "permission": bool(p.get("permission", p.get("consent", False))),
                                           "reason": None if ok else ("borrowed result (not the member's own)" if p.get("borrowed") else "not verified by the member")})
    return used, withheld

def _video(video):
    if not video: return {"status": "not available", "reason": "no personal video supplied by the member", "synthetic": False}
    v = dict(video)
    if v.get("synthetic") or v.get("generated") or v.get("avatar"):
        return {"status": "not available", "reason": "synthetic human video is never used; record it yourself", "synthetic": False}
    if not v.get("provided_by_member"): return {"status": "not available", "reason": "video not provided by the member", "synthetic": False}
    if not v.get("consent"): return {"status": "not available", "reason": "member consent to use the recording is missing", "synthetic": False}
    ref = v.get("path") or v.get("url") or v.get("ref")
    if not ref: return {"status": "not available", "reason": "no file or link for the recording", "synthetic": False}
    return {"status": "available", "provided_by_member": True, "consent": True, "ref": str(ref)[:300], "duration_s": v.get("duration_s"), "synthetic": False,
            "note": "the member's own recording; nothing synthesised"}

# ---------- script ----------
def _sentence(s):
    s = s.strip()
    return s if not s or s[-1] in ".!?" else s + "."

def _script(prospect, facts, member, strat, steps, cta, proof_used):
    name = str(prospect.get("name") or prospect.get("display_name") or prospect.get("handle") or "").strip()
    if not name: raise PitchError("the prospect needs a name")
    insp = [f for f in facts if f["inspected"] and f["text"]]
    missing = [f for f in facts if not f["inspected"]]
    page = _page_word(facts, prospect)
    biz = str(member.get("business") or member.get("name") or "we").strip()
    offer = str(member.get("offer") or "").strip()
    sec = {}
    sec["observation"] = [f"Hey {name}, I'm on your {page} right now and I made this video for you, so it's about your business and not a template."]
    sec["observation"] += [f"On your {f['kind'].replace('_', ' ')} I can see {_sentence(f['text'])}" if f["kind"] != "page" else f"On your page I can see {_sentence(f['text'])}" for f in insp]
    if missing:
        what = " and ".join(sorted({(f["kind"].replace("_", " ") + ("s" if not f["kind"].endswith("s") else "")) for f in missing}))
        sec["observation"].append(f"I haven't been able to review your {what}, so I won't pretend I have; everything in this video comes from what I could actually see.")
    sec["strategy"] = [f"One strategy that fits what I'm seeing is {strat['name']}." + (f" {_sentence(strat['summary'])}" if strat["summary"] else "")]
    sec["process"] = ["Here's how it turns into leads and revenue for you, step by step."] + [f"{ORDINALS[i]}, {_sentence(s)[0].lower() + _sentence(s)[1:]}" for i, s in enumerate(steps)]
    sec["how_we_help"] = [(f"{biz} would {offer}" if offer else f"{biz} can do this hands on with you, or train your team to run it")]
    sec["how_we_help"] = [_sentence(x) for x in sec["how_we_help"]]
    if proof_used:
        sec["proof"] = ["On proof, I'll only show you what's ours and verified: " + " ".join(_sentence(p["claim"]) + (" (shared with permission.)" if p["permission"] else "") for p in proof_used)]
    else:
        sec["proof"] = ["I'm not going to show you borrowed results from anyone else; judge this on the process and we can talk through what we've actually done on the call."]
    sec["objections"] = ["You might be thinking a few things, so let me answer them now.",
                         "We aren't looking to take anyone's job; this adds to what your team already does.",
                         "You'll judge this by the leads and revenue it brings in, and that's what we'd be measured on too.",
                         f"If you'd rather vet us first, any questions are welcome by {cta['channel']} before we speak."]
    sec["cta"] = [f"To recap: {strat['name']}, done with you or by your team. {_sentence(cta['ask'])} Thanks for watching, and appreciate your time."]
    text = "\n".join(line for k in ("observation", "strategy", "process", "how_we_help", "proof", "objections", "cta") for line in sec[k])
    return sec, text

def _runtime(text, facts, steps, proof_used):
    words = len(text.split()); items = len([f for f in facts if f["inspected"]]) + len(steps) + len(proof_used) + 1   # +1: the strategy visual
    minutes = round(words / WPM + items * SCREEN_SECONDS / 60, 1)
    return {"target_minutes": f"{TARGET_MIN}-{TARGET_MAX}", "estimated_minutes": minutes, "within_target": TARGET_MIN <= minutes <= TARGET_MAX,
            "basis": f"{words} spoken words at {WPM} wpm plus {items} on-screen items at about {SCREEN_SECONDS} s each"}

# ---------- checks ----------
def personalised(text, prospect, facts=None):
    """A script passes only if it names the prospect and quotes at least one genuinely inspected fact from their page."""
    facts = facts if facts is not None else _facts(prospect)
    name = str(prospect.get("name") or prospect.get("display_name") or prospect.get("handle") or "").strip()
    low = text.lower()
    hit = [f["ref"] for f in facts if f["inspected"] and f["text"] and f["text"].lower()[:60] in low]
    named = bool(name) and name.lower() in low
    ok = named and bool(hit)
    return {"passed": ok, "named": named, "facts_referenced": hit,
            "reason": None if ok else ("no inspected prospect fact is referenced" if named else "the prospect is not named")}

def numbers_check(text, *sources):
    """Every number spoken must come from an input (inspected facts, verified proof, strategy/process/CTA text)."""
    allowed = set()
    for s in sources: allowed |= set(_NUM.findall(json.dumps(s, default=str) if not isinstance(s, str) else s))
    spoken = set(_NUM.findall(text))
    bad = sorted(spoken - allowed)
    return {"passed": not bad, "unsourced_numbers": bad}

def check(text, prospect, facts=None, sources=()):
    """Rubric (critique's cold-video rules, incl. the cvp_many / cvp_cpr / cvp_cta line fixes) + personalised + numbers."""
    c = critique.score(text, KIND)
    fixes = {f["rule"] for f in (c.get("line_fixes") or [])}
    p = personalised(text, prospect, facts); n = numbers_check(text, *sources)
    ok = c["passed"] and not (fixes & {"cvp_many", "cvp_cpr", "cvp_cta"}) and p["passed"] and n["passed"]
    return {"passed": ok, "critique": c, "line_rules_hit": sorted(fixes), "personalised": p, "numbers": n}

# ---------- the artifact ----------
def build(prospect, member, strategy, process, cta, video=None, member_id=None, save=False):
    prospect = dict(prospect or {}); member = dict(member or {})
    facts = _facts(prospect)
    strat = _strategy(strategy); steps = _steps(process); cta = _cta(cta)
    proof_used, proof_withheld = _proof(member)
    inspected = [f for f in facts if f["inspected"]]
    blocked = [{"ref": f["ref"], "kind": f["kind"], "url": f.get("url"), "reason": f.get("note") or "not inspected", "status": "BLOCKED: not reviewed, not referenced"}
               for f in facts if not f["inspected"]]
    art = {"kind": KIND, "label": LABEL, "created": time.time(), "sop": {"file": "sops/cold_video_pitch.txt", "lines": "118-205", "title": critique.CVP},
           "prospect": {"name": prospect.get("name") or prospect.get("display_name") or prospect.get("handle"), "url": prospect.get("url"), "platform": prospect.get("platform")},
           "member": {"business": member.get("business") or member.get("name"), "offer": member.get("offer")},
           "strategy": strat, "process": steps, "cta": cta, "video": _video(video),
           "grounding": {"inspected": [{k: f[k] for k in ("ref", "kind", "url", "fetched_at", "text")} for f in inspected],
                         "not_reviewed": blocked, "proof_used": proof_used, "proof_withheld": proof_withheld,
                         "rule": "only inspected items are spoken; blocked items are named as not reviewed; no borrowed or unverified proof"},
           "blocked": blocked}
    if not [f for f in inspected if f["text"]]:
        art.update({"status": "blocked", "script": None, "sections": None, "runtime": None, "check": None,
                    "reason": "nothing on the prospect's page was genuinely inspected, so there is no honest observation to open on"})
        return _save(art, member_id) if save else art
    sections, text = _script(prospect, facts, member, strat, steps, cta, proof_used)
    chk = check(text, prospect, facts, sources=(inspected, proof_used, strat, steps, cta, member.get("offer") or "", member.get("business") or ""))
    rt = _runtime(text, facts, steps, proof_used)
    art.update({"sections": sections, "script": text, "runtime": rt, "check": chk,
                "status": "ready" if chk["passed"] and rt["within_target"] else "needs_human",
                "reason": None if chk["passed"] and rt["within_target"] else ("rubric/personalisation check failed" if not chk["passed"] else "runtime outside the 5-15 minute target")})
    return _save(art, member_id) if save else art

# ---------- storage (per member; nothing leaves the member's own folder) ----------
def _dir(member_id):
    from . import tenancy
    cur = tenancy.current()
    if cur:
        if member_id and member_id != cur.get("id"): raise PermissionError("a bound workspace can only save its own pitches")
        d = tenancy.tenant_dir(cur["id"]) / "cold_pitches"; d.mkdir(parents=True, exist_ok=True); return d
    if not member_id or not _ID.match(str(member_id)): raise PermissionError("member_id required to save a pitch")
    d = Path(config.DATA_DIR) / "cold_pitches" / str(member_id); d.mkdir(parents=True, exist_ok=True); return d

def _save(art, member_id):
    d = _dir(member_id)
    slug = re.sub(r"[^a-z0-9]+", "-", str(art["prospect"].get("name") or "prospect").lower()).strip("-")[:40] or "prospect"
    pid = f"{slug}-{int(art['created'])}"
    (d / f"{pid}.json").write_text(json.dumps({**art, "id": pid, "member_id": member_id or d.parent.name}, indent=1, default=str), encoding="utf-8")
    return {**art, "id": pid, "saved": str(d / f"{pid}.json")}

def list_saved(member_id):
    d = _dir(member_id)
    return sorted(p.stem for p in d.glob("*.json"))

def load(member_id, pid):
    if not re.fullmatch(r"[a-z0-9-]{1,60}", str(pid or "")): raise PermissionError("bad pitch id")
    p = _dir(member_id) / f"{pid}.json"
    if not p.exists(): raise FileNotFoundError(pid)
    return json.loads(p.read_text(encoding="utf-8"))
