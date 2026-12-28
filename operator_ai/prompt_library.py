"""methodgap-v1: in-house, versioned prompt library.

Every AI step in the method lab uses a prompt from prompts.json, written in the five-part structure (desired output, constraints,
context, examples, formatting) plus a role. Entries are id@version; LOCK.json freezes the sha256 of every released version so a
silent edit fails the tests - a change ships as a new version. render() builds (system, user); run() calls the in-house LLM and
re-screens the answer with guardrails. guide_90() is the member's 'what to ask, when' guide for their first 90 days."""
import hashlib, json, re
from pathlib import Path

VERSION = "prompt_library@1"
D = Path(__file__).parent / "prompt_library"
_CACHE = None

def _load():
    global _CACHE
    if _CACHE is None: _CACHE = json.loads((D / "prompts.json").read_text())["prompts"]
    return _CACHE

def sha(p): return hashlib.sha256(json.dumps({k: p[k] for k in sorted(p)}, sort_keys=True).encode()).hexdigest()

def all_prompts(): return [dict(p, ref=f"{p['id']}@{p['version']}") for p in _load()]

def get(pid, version=None):
    if "@" in pid: pid, version = pid.split("@", 1)
    if pid == "checklist.from_transcript": pid = "sop.from_transcript"
    c = [p for p in _load() if p["id"] == pid and (version is None or str(p["version"]) == str(version))]
    if not c: raise KeyError(f"no prompt {pid}@{version or 'latest'}")
    return max(c, key=lambda p: int(p["version"]))

def verify_lock():
    """-> list of problems (empty = ok). Every locked id@version must still hash the same."""
    lock = json.loads((D / "LOCK.json").read_text()); bad = []
    have = {f"{p['id']}@{p['version']}": sha(p) for p in _load()}
    for ref, h in lock.items():
        if ref not in have: bad.append(f"{ref} was removed")
        elif have[ref] != h: bad.append(f"{ref} changed after release; publish a new version instead")
    for ref in have:
        if ref not in lock: bad.append(f"{ref} is not locked yet")
    return bad

def write_lock():
    (D / "LOCK.json").write_text(json.dumps({f"{p['id']}@{p['version']}": sha(p) for p in _load()}, indent=1, sort_keys=True) + "\n")

def system_of(p):
    lines = [p["role"], "", "Desired output: " + p["desired_output"], "Constraints:"] + [f"- {c}" for c in p["constraints"]]
    if p.get("context"): lines.append("Context you will receive: " + ", ".join(p["context"]))
    if p.get("examples"): lines += ["Examples of the style (not facts to reuse):"] + [f"- {e}" for e in p["examples"]]
    lines.append("Format: " + p["formatting"])
    return "\n".join(lines)

class _Safe(dict):
    def __missing__(self, k): return f"[{k}]"

def render(pid, **slots):
    p = get(pid)
    user = p["user_template"].format_map(_Safe({k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v))[:12000] for k, v in slots.items()}))
    return system_of(p), user, {**p, "ref": f"{p['id']}@{p['version']}"}

def run(pid, max_tokens=1800, temperature=0.4, **slots):
    """Call the in-house AI with a library prompt. -> {ref, out, flags}. Raises llm.LLMError when AI is off (callers fall back)."""
    from . import llm, guardrails
    system, user, p = render(pid, **slots)
    res, _el = llm.chat(system, user, json_mode=p.get("json_mode", True), temperature=temperature, max_tokens=max_tokens)
    txt = res if isinstance(res, str) else json.dumps(res)
    out = res
    if isinstance(res, str) and p.get("json_mode", True):
        m = re.search(r"\{.*\}", res, re.S)
        try: out = json.loads(m.group(0)) if m else {}
        except Exception: out = {}
    g = guardrails.check(txt)
    return {"ref": f"{p['id']}@{p['version']}", "out": out, "flags": g}

GUIDE_90 = [
    ("Days 1-7: foundations", ["Who exactly is my best buyer, and what do they already believe about the problem?", "Build my buyer persona from what I know (psyche first, then persona).",
                              "What is my offer's one promise, and what would make it believable without hype?", "Set up my weekly numbers: which 5 do I track?"]),
    ("Days 8-30: first campaign", ["Give me 50 hooks across 10 angles for my offer.", "Write 5 headlines that confirm my ad's promise.", "Check this ad for policy problems before I launch.",
                                  "Plan my first creative test: 10 creatives, 5 headlines, 5 primary texts.", "Audit my setter's DMs from this week."]),
    ("Days 31-60: find the bottleneck", ["Here are my numbers. Which step is the bottleneck and what do I fix first?", "Review my landing page: what should I change?",
                                        "Turn my sales-call walkthrough into a checklist for my team.", "Which objections keep coming up and how should we answer them?"]),
    ("Days 61-90: scale what works", ["Which ads are winning and how do I scale them safely?", "What's my daily-budget plan for the next 30 days?",
                                     "What questions do my leads keep asking? Turn them into content.", "Write the checklist for my weekly reporting."]),
]
def guide_90(): return [{"phase": ph, "ask": qs} for ph, qs in GUIDE_90]
