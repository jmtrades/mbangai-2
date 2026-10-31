"""w5 tool registry: clean, JSON-in/JSON-out web tools for chat, the goal runner and swarms.

    from operator_ai import web_tools
    web_tools.call("research", user, goal="what do fitness coaches charge")      # -> dict
    web_tools.specs()                                                            # -> [{name, description, parameters, side_effects}]

Every tool is read-only on the web (guarded browser service: SSRF checks on every hop, robots.txt, pacing, per-tenant page budget).
The only writes are inside the app: labelled CRM rows (real public profiles, not contacted) and DRAFTS in the approval queue. Nothing is ever sent, posted or published
from here; an approved queue item is executed (if ever) by the existing approval flow, not by these tools."""
import time
from . import browser_service as bs

def _browse(user, url, shots=True):
    return bs.run_in_thread(bs.read_page, url, None, shots, shots)

def _research(user, goal, max_sources=4, shots=False):
    from . import research
    return bs.run_in_thread(research.run, goal, int(max_sources), 5, bool(shots))

def _prospects(user, niche, platforms=None, keywords=None, min_followers=None, max_followers=None, limit=8, save=True, pitch=""):
    from . import prospect_finder as pf
    icp = {"niche": niche, "keywords": keywords or [], "min_followers": min_followers, "max_followers": max_followers}
    rows = bs.run_in_thread(pf.find, icp, platforms, int(limit))
    if save: rows = pf.save(rows, user, pitch=pitch)
    return {"label": pf.LABEL, "icp": icp, "rows": rows, "saved": bool(save), "sent": 0}

def _jd(user, role, company="[your business]", location="Remote", employment="Contract", pay="", queue_listing=True, board="Upwork"):
    from . import hiring
    jd = hiring.draft_jd(role, company, location, employment, pay)
    if queue_listing: jd["queue_id"] = hiring.queue_listing(jd, board)
    jd["posted"] = False
    return jd

def _candidates(user, role, limit=8):
    from . import hiring
    jd = hiring.draft_jd(role)
    return {"label": hiring.LABEL, "role": jd["title"], "rows": bs.run_in_thread(hiring.find_candidates, jd, int(limit)), "contacted": 0}

def _screen(user, applicants, role=None, rubric=None):
    from . import hiring
    rubric = rubric or hiring.draft_jd(role or "team member")["rubric"]
    return {"rubric": rubric, "results": hiring.screen(applicants, rubric), "note": "First-pass scores for a person to review; nobody is auto-rejected."}

S = lambda props, req: {"type": "object", "properties": props, "required": req}
STR, INT, BOOL = {"type": "string"}, {"type": "integer"}, {"type": "boolean"}
ARR = {"type": "array", "items": {"type": "string"}}
TOOLS = {
    "browse": (_browse, "Open one public page read-only in a sandboxed headless browser; returns text, links, meta and screenshot URLs.",
               S({"url": STR, "shots": BOOL}, ["url"]), "none"),
    "research": (_research, "Research a goal on the public web: search, read the best pages, return a summary with [n] citations and sources.",
                 S({"goal": STR, "max_sources": INT, "shots": BOOL}, ["goal"]), "none"),
    "find_prospects": (_prospects, "Find coaches/creators matching an ICP on public IG/TikTok/YouTube/X/Facebook/websites, score fit, save CRM rows "
                       "and queue personalised opener DRAFTS for approval (never sent).",
                       S({"niche": STR, "platforms": {"type": "array", "items": {"type": "string", "enum": ["instagram", "tiktok", "youtube", "x", "facebook", "website"]}},
                          "keywords": ARR, "min_followers": INT, "max_followers": INT, "limit": INT, "save": BOOL, "pitch": STR}, ["niche"]), "crm_write+queue_draft"),
    "draft_job": (_jd, "Draft a job description and a job-related scoring rubric for a role; optionally queue the listing as a DRAFT (never posted).",
                  S({"role": STR, "company": STR, "location": STR, "employment": STR, "pay": STR, "queue_listing": BOOL, "board": STR}, ["role"]), "queue_draft"),
    "find_candidates": (_candidates, "Find public freelancer/portfolio profiles for a role (search snippets only; nobody contacted).",
                        S({"role": STR, "limit": INT}, ["role"]), "none"),
    "screen_applicants": (_screen, "Score applicants (list of {name,text}, CSV text or 'Name: text' blocks) against a rubric with evidence notes.",
                          S({"applicants": {}, "role": STR, "rubric": {"type": "array"}}, ["applicants"]), "none"),
}

def specs():
    return [{"name": n, "description": d, "parameters": p, "side_effects": se} for n, (_, d, p, se) in TOOLS.items()]

def call(name, user, **args):
    if name not in TOOLS: raise KeyError(f"unknown web tool {name!r}")
    fn, _, schema, _ = TOOLS[name]
    allowed = set(schema["properties"]); missing = [k for k in schema["required"] if args.get(k) in (None, "")]
    if missing: raise ValueError(f"{name}: missing {', '.join(missing)}")
    t0 = time.time()
    out = fn(user or {"username": "system", "role": "owner"}, **{k: v for k, v in args.items() if k in allowed})
    if isinstance(out, dict): out.setdefault("_secs", round(time.time() - t0, 1))
    return out
