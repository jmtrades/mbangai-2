"""methodgap-v1: SOP builder. Turns a recorded walkthrough, call transcript or rough notes into a standard operating procedure
(purpose, owner, trigger, inputs, numbered steps, rules, KPIs, checklist, gaps to confirm) and updates an existing SOP from new
notes without losing what was there (new steps are marked, nothing is silently deleted). Deterministic extraction; optional AI
tidy-up via prompt_library 'sop.from_transcript'. Steps only come from the source text; anything missing is flagged [confirm]."""
import re

VERSION = "sop_builder@1"
FILLER = re.compile(r"\b(?:um+|uh+|you know|kind of|sort of|basically|literally|like,)\s*", re.I)
STEP = re.compile(r"^(?:first|firstly|then|next|after that|afterwards|now|finally|lastly|once (?:that's|you've|it's)|step \d+|\d+[.)]|go to|open|click|log ?in|create|add|set|select|copy|paste|upload|send|check|review|write|record|duplicate|launch|turn on|turn off|make sure|you(?:'re| are)? (?:going to|gonna|want to|need to|should|will)|we (?:go|then|want to|need to)|i (?:go|then|always))\b", re.I)
RULE = re.compile(r"\b(?:always|never|don't|do not|must|make sure|only if|unless|no more than|at least|before you|until)\b", re.I)
KPI = re.compile(r"\b(?:rate|ratio|%|percent|cost per|cpa|cpl|cpm|ctr|roas|cac|ltv|show[- ]up|close rate|conversion|per day|per week|number of|how many|target|benchmark|kpi)\b", re.I)
TOOLS = re.compile(r"\b(?:ads manager|business manager|google sheets?|spreadsheet|excel|notion|slack|zapier|gohighlevel|ghl|calendly|stripe|canva|chatgpt|gmail|crm|hubspot|clickfunnels|kajabi|zoom|loom|trello|asana|clickup|airtable|typeform|google drive|template|login|pixel|domain)\b", re.I)

def _sents(text):
    t = FILLER.sub("", re.sub(r"\[\d{1,2}:\d{2}(?::\d{2})?\]|\(\d{1,2}:\d{2}\)", " ", text or ""))
    parts = re.split(r"(?<=[.!?])\s+|\n+|\s*;\s+", t)
    return [re.sub(r"\s+", " ", p).strip(" -•*") for p in parts if len(p.split()) >= 4]

def _imperative(s):
    s = re.sub(r"^(?:so|and|okay|ok|alright|right)[, ]+", "", s, flags=re.I)
    s = re.sub(r"^(?:first(?:ly)?|then|next|after that|afterwards|now|finally|lastly)[, ]+", "", s, flags=re.I)
    s = re.sub(r"^(?:you(?:'re| are)? (?:going to|gonna|want to|need to|should|will)|we (?:want to|need to|then)|i (?:then|always))\s+", "", s, flags=re.I)
    s = re.sub(r"^step \d+[:.)]?\s*|^\d+[.)]\s*", "", s, flags=re.I)
    s = s.rstrip(".") + "."
    return s[:1].upper() + s[1:]

def build(title, text, owner="", trigger="", min_words=15):
    if not (text or "").strip() or len(text.split()) < min_words: raise ValueError("Paste the walkthrough transcript or notes (at least a few sentences).")
    ss = _sents(text); steps, rules, kpis, seen = [], [], [], set()
    for s in ss:
        k = re.sub(r"[^a-z]", "", s.lower())[:60]
        if k in seen: continue
        seen.add(k)
        if RULE.search(s) and not STEP.match(s): rules.append(s.rstrip(".") + ".")
        elif STEP.match(s): steps.append(_imperative(s))
        if KPI.search(s) and re.search(r"\d|rate|cost|number|how many|target", s, re.I): kpis.append(s.rstrip(".") + ".")
    if not steps: steps = [_imperative(s) for s in ss[:12]]
    tools = sorted({m.group(0).lower() for m in TOOLS.finditer(text)})
    purpose = next((s for s in ss if re.search(r"\b(?:the goal|the point|the reason|this is how|this is what|so that|purpose|in this video|today (?:i'm|we're))\b", s, re.I)), "")
    if purpose:
        purpose = re.sub(r"^(?:okay|ok|so|alright|right|hey|hi)[, ]+(?:so[, ]+)?", "", purpose, flags=re.I)
        purpose = re.sub(r"^(?:in this video|today)[, ]+(?:i'm|i am|we're|we are)\s+(?:going to|gonna)\s+(?:show|walk|teach)\s+you(?:\s+through)?\s+", "", purpose, flags=re.I)
        purpose = purpose[:1].upper() + purpose[1:]
    gaps = []
    if not purpose: gaps.append("Purpose: what is this process for?")
    if not owner: gaps.append("Owner: who runs it?")
    if not trigger: gaps.append("Trigger: when is it run (daily, per new client, per launch)?")
    if not kpis: gaps.append("KPI: which number shows it was done well?")
    checklist = [re.sub(r"\.$", "", s)[:90] for s in steps[:15]]
    return {"version": VERSION, "title": title or "Untitled process", "purpose": purpose or "To confirm", "owner": owner or "To confirm", "trigger": trigger or "To confirm",
            "inputs": tools or ["List the tools and access needed before starting."], "steps": steps[:40], "rules": rules[:20], "kpis": kpis[:10],
            "checklist": checklist, "gaps": gaps, "source_words": len(text.split())}

def markdown(s):
    L = [f"# Process guide: {s['title']}", "", f"**Purpose:** {s['purpose']}", f"**Owner:** {s['owner']}  ·  **When:** {s['trigger']}", "", "## You'll need"] + [f"- {i}" for i in s["inputs"]]
    L += ["", "## Steps"] + [f"{n}. {x}" for n, x in enumerate(s["steps"], 1)]
    if s["rules"]: L += ["", "## Rules"] + [f"- {r}" for r in s["rules"]]
    L += ["", "## How we measure it"] + ([f"- {k}" for k in s["kpis"]] or ["- Choose a measure of success."])
    L += ["", "## Checklist"] + [f"- [ ] {c}" for c in s["checklist"]]
    if s["gaps"]: L += ["", "## To confirm"] + [f"- {g}" for g in s["gaps"]]
    return "\n".join(L) + "\n"

def parse_md(md):
    """Read an SOP written by markdown() (or any '## Steps' numbered list)."""
    sec, out = None, {"steps": [], "rules": [], "kpis": [], "inputs": []}
    title = re.search(r"^#\s*(?:(?:SOP|Process guide):\s*)?(.+)$", md or "", re.M)
    for line in (md or "").splitlines():
        h = re.match(r"^##\s+(.*)", line)
        if h:
            n = h.group(1).lower(); sec = "steps" if "step" in n else "rules" if "rule" in n else "kpis" if "measure" in n or "kpi" in n else "inputs" if "need" in n or "input" in n else None; continue
        m = re.match(r"^\s*(?:\d+[.)]|[-*])\s+(?:\[[ x]\]\s*)?(.*)", line)
        if sec and m and m.group(1).strip(): out[sec].append(m.group(1).strip())
    out["title"] = title.group(1).strip() if title else "Process guide"
    return out

def update(existing_md, new_text, title=None):
    old = parse_md(existing_md); new = build(title or old["title"], new_text, min_words=4)   # an update can be one new line
    def k(s): return set(re.findall(r"[a-z]{4,}", s.lower()))
    def near(s, pool): return any(len(k(s) & k(p)) / max(1, len(k(s) | k(p))) >= 0.5 for p in pool)
    added = [s for s in new["steps"] if not near(s, old["steps"])]
    radd = [r for r in new["rules"] if not near(r, old["rules"])]
    kadd = [x for x in new["kpis"] if not near(x, old["kpis"])]
    merged = dict(new, steps=old["steps"] + [f"{s} (new)" for s in added], rules=old["rules"] + radd, kpis=old["kpis"] + kadd,
                  inputs=sorted(set(old["inputs"]) | set(i for i in new["inputs"] if not i.startswith("["))) or new["inputs"])
    merged["checklist"] = [re.sub(r"\.$", "", s)[:90] for s in merged["steps"][:20]]
    merged["changes"] = {"steps_added": len(added), "rules_added": len(radd), "kpis_added": len(kadd), "kept": len(old["steps"])}
    return merged
