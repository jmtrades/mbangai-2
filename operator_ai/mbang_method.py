"""t223u: the MBang method layer. Structured frameworks, decision order, diagnostic questions, sequencing and advice style distilled
(paraphrased, never quoted) from the programme's lessons and SOPs, each with a verified citation (file + line) into
/workspace/course/transcripts or /workspace/sops. Built by scripts/build_method.py into operator_ai/method_data/mbang_method.json.

Use:
  with mbang_method.topic(text, kind="ads"):      # set at an entrypoint (coach turn, review, build, diagnostic, agent task)
      ... tools.persona() appends block() automatically ...
  mbang_method.block(text, kind, mode)            # prompt block (programme: lesson refs; buyer/white-label: neutral names, no refs)
  mbang_method.method_card(text, kind)            # no-AI answer card in the method's order
  mbang_method.cites_for(text, kind)              # provenance cites for the matched frameworks (programme audience only)
  mbang_method.diagnose(metrics, targets)         # the one bottleneck by the method's rule (earliest, biggest gap)
Buyer / white-label tenants (tenancy.is_neutral()) never see programme names, people, lesson titles or course text."""
import contextlib, contextvars, json, os, re
from functools import lru_cache

def _path():
    """The method layer is read from the knowledge store's read view (datacenter-v1), never from the package copy.
    operator_ai/method_data/mbang_method.json is only the build output the store syncs from (scripts/build_method.py)."""
    from . import config
    return str(config.METHOD_FILE)
_TOPIC = contextvars.ContextVar("mbang_method_topic", default=None)

# Kind aliases from the callers' own vocab (mbang SKILLS, review kinds, agent names) to framework applies_to tags.
KIND = {"vsl": "vsl", "webinar": "webinar", "ads": "ads", "ad": "ads", "creative": "ads", "optimise": "optimise", "optimize": "optimise",
        "funnel": "funnel", "landing": "funnel", "outreach": "outreach", "dm": "outreach", "email": "copy", "report": "report", "kpis": "kpis",
        "sales": "sales_call", "sales_call": "sales_call", "call_review": "call_review", "call": "call_review", "loom": "vsl",
        "bottleneck": "bottleneck", "diagnostic": "bottleneck", "plan": "planning", "planning": "planning", "client_plan": "client_plan",
        "offer": "offer", "onboarding": "onboarding", "fulfilment": "fulfilment", "retention": "retention", "content": "content",
        "hiring": "hiring", "media_buying": "media_buying", "ads_ops": "media_buying", "coach": "coaching", "coaching": "coaching",
        "review": "review", "copy": "copy", "build": "funnel", "accountability": "planning", "mindset": "mindset", "icp": "icp"}
CHAIN = ["cpm", "ctr", "optin", "show_webinar", "retention", "booking", "show", "close", "cash"]
CHAIN_LABEL = {"cpm": "cost per 1,000 impressions", "ctr": "link click-through", "optin": "opt-in rate", "show_webinar": "webinar show rate",
               "retention": "webinar retention", "booking": "booking rate", "show": "call show rate", "close": "close rate", "cash": "cash collected per call"}
CHAIN_FW = {"cpm": "creative_testing", "ctr": "icp_messaging", "optin": "icp_messaging", "show_webinar": "webinar", "retention": "webinar",
            "booking": "qualification", "show": "show_rate", "close": "closing_call", "cash": "outcome_offer"}
# Programme-branded terms a buyer must not see in rule text.
_BRANDED = [(re.compile(r"\bhammer[- ]?(?:them|down)\b", re.I), "warm-lead retargeting"), (re.compile(r"\bthunder\s?dome\b", re.I), "creative test campaign"),
            (re.compile(r"\bcuban link\b", re.I), "warm-introduction chain"), (re.compile(r"\bvenus fly trap\b", re.I), "lead-capture funnel"),
            (re.compile(r"\bfollow-up friday\b", re.I), "weekly follow-up sweep"), (re.compile(r"\bMGO\b"), "the programme")]

@lru_cache(maxsize=1)
def load():
    with open(_path(), encoding="utf-8") as f: d = json.load(f)
    for fw in d["frameworks"]: fw["_rx"] = re.compile(fw["triggers"], re.I)
    d["_by_id"] = {fw["id"]: fw for fw in d["frameworks"]}
    return d

def frameworks(): return load()["frameworks"]
def get(fid): return load()["_by_id"].get(fid)

def audience():
    """'buyer' for neutral (white-label/buyer) tenants, else 'programme' (owner + programme members)."""
    try:
        from . import tenancy
        return "buyer" if tenancy.is_neutral() else "programme"
    except Exception:
        return "programme"

def _neutral(s):
    try:
        from .runtime import scrub
        s = scrub(s)
    except Exception: pass
    for rx, rep in _BRANDED: s = rx.sub(rep, s)
    return s

_STOP = set("the a an and or to of for in on my our your is are i we you it with how what do does should can get this that be at from".split())
def _words(s): return {w for w in re.findall(r"[a-z][a-z'-]{2,}", (s or "").lower()) if w not in _STOP}

SEM_W = float(os.environ.get("OPERATOR_METHOD_SEM_W", "20") or 0)   # 20 chosen a priori; held-out top-2 routing 53% -> 93% (tests/method_eval_holdout.json); 0 = lexical only
SEM_FLOOR = 0.5

@lru_cache(maxsize=512)
def _sims(text):
    """Cosine of the request to each framework (local bge-small; same model the KB dense recall uses). None if unavailable."""
    try:
        if os.environ.get("OPERATOR_METHOD_SEM", "1") == "0" or not load().get("vectors"): return None
        import numpy as np
        from . import embeddings as E
        if not any(E.model_cache_dir().glob("*bge-small*")): return None   # never download a model at request time
        v = np.array(list(E.model().embed([E.QPREFIX + text[:600]]))[0], dtype=np.float32); v /= np.linalg.norm(v) + 1e-9
        return tuple(float(x) for x in np.array(load()["vectors"], dtype=np.float32) @ v)
    except Exception:
        return None

# Budget mismatch across the applicant pool is a screening problem. A single
# prospect raising price on a call is still handled as an individual objection.
_POOL = re.compile(r"\b(?:applicants|applications|leads|prospects|enquiries|inquiries)\b", re.I)
_SCREEN = re.compile(r"\b(?:afford\w*|(?:no|low|insufficient|their) budgets?|underfunded|unqualified|disqualif\w*|screen(?:ing)?|wrong fit|poor fit)\b", re.I)


# Pair an activity with its actual problem. A channel alone ("ads") or an
# outcome alone ("no clients") is weaker evidence than the two together.
_ADS = re.compile(r"\b(?:ads?|adverts?|creatives?|paid media|ad campaigns?)\b", re.I)
_DECLINE = re.compile(r"\b(?:performance|conversions?|returns?|roas|ctr|clicks?|results?|sales)\b.{0,30}?\b(?:fell|falling|dipped|dropped|declin\w*|tank\w*|worse|plummet\w*|crash\w*|down|collaps\w*)\b", re.I)
_UNHAPPY = re.compile(r"\b(?:angry|upset|frustrated|disappointed|unhappy|dissatisfied|complain\w*|threatening to (?:cancel|leave))\b", re.I)
_CUSTOMER = re.compile(r"\b(?:clients?|customers?|subscribers?)\b", re.I)
_CHANNEL = re.compile(r"\b(?:instagram|reels?|tiktok|youtube|linkedin|social media)\b", re.I)
_PUBLISH = re.compile(r"\b(?:post(?:s|ed|ing)?|publish(?:ed|ing)?|organic|content)\b", re.I)
_NO_RESPONSE = re.compile(r"\b(?:no|zero|few|barely any|hardly any) (?:new |paying )?(?:clients?|leads?|sales|calls?|bookings?|enquir\w*|inquir\w*|engagement)\b", re.I)


def _problem_cues(text):
    cues = set()
    for line in re.split(r"[.!?;\n]+", text):
        if _POOL.search(line) and _SCREEN.search(line):
            cues.add("qualification")
        if _CUSTOMER.search(line) and _UNHAPPY.search(line):
            cues.add("retention_star")
        if _ADS.search(line) and _DECLINE.search(line):
            cues.add("creative_testing")
        if _CHANNEL.search(line) and _PUBLISH.search(line) and _NO_RESPONSE.search(line):
            cues.add("content_brand")
    return cues


def match(text, kind=None, k=3, _w=None):
    """Frameworks ranked for this request: trigger hits (a specific phrase outranks a single generic word), the caller's kind,
    word overlap with the framework, and semantic similarity (catches phrasings no trigger anticipates)."""
    text = text or ""; tag = KIND.get((kind or "").lower(), (kind or "").lower()) or None; tw = _words(text)
    w = SEM_W if _w is None else _w
    sims = _sims(text) if (w and text.strip()) else None
    scored = []
    cues = _problem_cues(text)
    for i, fw in enumerate(frameworks()):
        hits = set(m.group(0).lower() for m in fw["_rx"].finditer(text))
        s = sum(4.0 if (" " in h or len(h) > 9) else 3.0 for h in hits)
        # LP2-08 (N18): without the local embedding model, two single-word trigger hits tie ("Write ad copy": "ad" vs "copy"); the
        # framework whose own NAME carries the hit word is the more specific answer ("Direct-response ad structure" for an ad ask).
        if hits and set(re.findall(r"[a-z]+", " ".join(hits))) & set(re.findall(r"[a-z]+", fw["name"].lower())): s += 0.5
        # A complete, specific phrase outweighs a generic noun inside it, even
        # when that noun is very close to the name of a neighbouring framework.
        if any(len(h.split()) >= 4 for h in hits):
            s += 2.5
        if fw["id"] in cues:
            s += 5.5
        if tag and tag in fw["applies_to"]: s += 2.0
        s += 0.4 * len(tw & _words(fw["name"] + " " + fw["summary"]))
        sem = w * max(0.0, sims[i] - SEM_FLOOR) if sims else 0.0
        if s + sem > 0: scored.append((s + sem, s, sem, fw))
    scored.sort(key=lambda x: -x[0])
    top = scored[0][0] if scored else 0.0
    out = [fw for tot, s, sem, fw in scored if tot >= max(3.0, 0.6 * top)][:k]   # runners-up only when close to the lead
    if len(out) < 2:   # fill with kind-only matches
        out += [fw for tot, s, sem, fw in scored if 2.0 <= tot < 3.0 and fw not in out][:2 - len(out)]
    if not out and tag:  # nothing matched the words: fall back to the kind's lead framework
        out = [fw for fw in frameworks() if tag in fw["applies_to"]][:1]
    return out[:k]

def source_docs(text, kind=None):
    """KB doc ids of the lead framework's own source lessons/SOPs, when the request clearly matches it (a trigger phrase or a
    strong semantic hit, not a kind-only fallback). Used to pull the method's source passages into a grounded answer.
    Empty for buyer tenants and when OPERATOR_METHOD_RECALL=0."""
    if os.environ.get("OPERATOR_METHOD_RECALL", "1") == "0" or audience() == "buyer" or not (text or "").strip(): return set()
    fws = match(text, kind, 1)
    if not fws: return set()
    fw = fws[0]
    if not (fw["_rx"].search(text) or ((_sims(text) or [0] * len(frameworks()))[frameworks().index(fw)] >= SEM_FLOOR + 0.15)): return set()
    ids = set()
    for c in fw["cites"]:
        f = c.get("file", "")
        if f.startswith("transcripts/"):
            m = f.split("/")[-1].rsplit(".", 1)[0]; ids |= {f"kajabi:{m}", f"kajabi:bd-{m}"}
        elif f.startswith("sops/"): ids.add("sop:" + f.split("/")[-1].rsplit(".", 1)[0])
    return ids

def rules_for(text, fws=(), k=4):
    """Programme rulebook rules most relevant to the request (word overlap, sections tied to the matched frameworks)."""
    tw = _words(text)
    if not tw: return []
    secs = set()
    sec_of = {"sales_call": "sales", "call_review": "sales", "ads": "creative", "media_buying": "media_buying", "funnel": "funnels", "webinar": "funnels",
              "outreach": "outreach", "report": "reporting", "kpis": "reporting", "hiring": "hiring", "onboarding": "onboarding", "retention": "retention",
              "offer": "deal_desk", "copy": "email_matrix"}
    for fw in fws:
        for a in fw["applies_to"]:
            if a in sec_of: secs.add(sec_of[a])
    sc = []
    for r in load()["rules"]:
        ov = len(tw & _words(r["text"]))
        if ov < 2: continue
        sc.append((ov + (1.5 if r["section"] in secs else 0), r))
    sc.sort(key=lambda x: -x[0])
    return [r for s, r in sc[:k]]

def _lesson_refs(fw, n=3):
    seen, out = set(), []
    for c in fw["cites"]:
        if c["title"] in seen: continue
        seen.add(c["title"]); out.append(c["title"])
        if len(out) >= n: break
    return out

def _fw_lines(fw, buyer, full=True):
    name = fw["neutral"] if buyer else fw["name"]
    L = [f"### {name}", fw["summary"], f"First move: {fw['first_move']}"]
    if full:
        L.append("Order: " + " | ".join(fw["sequence"][:6]))
        L.append("Rules: " + " | ".join(fw["decision_rules"][:5]))
        if fw.get("diagnostic_questions"): L.append("Ask if missing: " + " | ".join(fw["diagnostic_questions"][:2]))
        if fw.get("metrics"): L.append("Track: " + ", ".join(fw["metrics"][:4]))
        if fw.get("ignore"): L.append("Ignore: " + ", ".join(fw["ignore"][:2]))
    if not buyer:
        refs = _lesson_refs(fw)
        if refs: L.append("Grounded in lessons: " + "; ".join(refs))
    s = "\n".join(L)
    return _neutral(s) if buyer else s

def block(text=None, kind=None, mode="coach", aud=None, k=None):
    """Prompt block for the persona. Always: decision order + advice structure + honesty exclusions (compact). When the request
    matches: the top frameworks in full. mode="copy": only the matched copy frameworks' rules (no coaching structure)."""
    d = load(); aud = aud or audience(); buyer = aud == "buyer"
    fws = match(text or "", kind, k or (2 if mode == "copy" else 3)) if (text or kind) else []
    if mode == "copy":
        fws = [f for f in fws if set(f["applies_to"]) & {"copy", "ads", "vsl", "webinar", "outreach", "content", "funnel"}][:2]
        if not fws: return ""
        s = ("METHOD FOR THIS ASSET (follow the structure; write as the member's business, never mention the method):\n" +
             "\n".join(_fw_lines(f, True, full=False) + "\nRules: " + " | ".join(f["decision_rules"][:3]) for f in fws) +
             "\nNever: " + "; ".join(d["never"][:5]) + ".")
        return _neutral(s)
    head = ("HOUSE METHOD (how this business coaches; apply it, never mention it by name):" if buyer else
            "MBANG METHOD (his decision order and frameworks from the lessons and SOPs; apply them. Paraphrase only: never quote him, never invent "
            "his stories or results. When you use one, you may name the lesson it comes from):")
    order = "Decision order: " + " -> ".join(f"{i+1}. {x.get('short') or x['rule']}" for i, x in enumerate(d["decision_order"]))
    style = ("Answer shape: diagnosis in one line -> the ONE thing to fix first and why -> exact steps in order -> the number to track and when to judge it. "
             "Commit to one recommendation, numbers first, call out the common mistake, ownership, fastest fix that moves the number.")
    parts = [head, order, style]
    if fws:
        parts.append("FRAMEWORKS FOR THIS REQUEST:\n" + "\n".join(_fw_lines(f, buyer) for f in fws))
        rs = rules_for(text or "", fws, 3)
        if rs: parts.append("Programme rules that apply:\n" + "\n".join("- " + r["text"] for r in rs))
    parts.append("Never recommend: " + "; ".join(d["never"]) + ".")
    s = "\n".join(parts)
    return _neutral(s) if buyer else s

# ---- topic context (set at entrypoints, read by tools.persona) ----
@contextlib.contextmanager
def topic(text, kind=None):
    tok = _TOPIC.set({"text": (text or "")[:2000], "kind": kind})
    try: yield
    finally: _TOPIC.reset(tok)
def set_topic(text, kind=None): return _TOPIC.set({"text": (text or "")[:2000], "kind": kind})
def current_topic(): return _TOPIC.get()

def persona_block(mode="coach"):
    t = _TOPIC.get() or {}
    try: return block(t.get("text"), t.get("kind"), mode=mode)
    except Exception: return ""

# ---- citations ----
def cites_for(text, kind=None, k=1, per=3):
    """[{file,id,title,line,kind}] for the matched frameworks; empty for buyer tenants (no course provenance shown to them)."""
    if audience() == "buyer": return []
    out, seen = [], set()
    for fw in match(text, kind, k):
        n = 0
        for c in fw["cites"]:
            if c["kind"] != "lesson" or c["id"] in seen: continue
            seen.add(c["id"]); out.append(dict(c, framework=fw["id"])); n += 1
            if n >= per: break
    return out

# ---- deterministic pieces (no-AI path, diagnostics) ----
def diagnose(metrics, targets=None):
    """The method's bottleneck pick from stage metrics (keys from CHAIN). With targets: the stage with the biggest shortfall, earliest
    stage winning ties (earlier metrics compound). Without targets: the first stage with no number (ask for it). CPM alone is never the pick."""
    metrics = {k: v for k, v in (metrics or {}).items() if v is not None}; targets = targets or {}
    missing = [s for s in CHAIN if s not in metrics and s != "cpm"]
    gaps = []
    for i, s in enumerate(CHAIN):
        if s == "cpm" or s not in metrics or not targets.get(s): continue
        r = float(metrics[s]) / float(targets[s])
        if r < 1: gaps.append((r, i, s))
    if gaps:
        gaps.sort(key=lambda g: (round(g[0], 2), g[1])); r, i, s = gaps[0]
        return {"stage": s, "label": CHAIN_LABEL[s], "ratio": round(r, 2), "framework": CHAIN_FW[s], "missing": missing}
    return {"stage": None, "label": None, "framework": "bottleneck", "missing": missing}

def method_card(text, kind=None, aud=None):
    """A complete no-AI answer in the method's order (diagnosis, the one thing, steps, track, ignore) for the best-matched framework."""
    aud = aud or audience(); buyer = aud == "buyer"
    fws = match(text, kind, 2)
    if not fws: return ""
    fw = fws[0]; name = fw["neutral"] if buyer else fw["name"]
    L = [f"**{name}.** {fw['summary']}", "", f"**Do this first:** {fw['first_move']}", "", "**Then, in order:**"]
    L += [f"{i+1}. {s}" for i, s in enumerate(fw["sequence"][:6])]
    L += ["", "**Rules that decide it:**"] + [f"- {r}" for r in fw["decision_rules"][:4]]
    if fw.get("diagnostic_questions"): L += ["", "**Send me these and I'll pinpoint it:** " + " ".join(fw["diagnostic_questions"][:2])]
    if fw.get("metrics"): L += ["", "**Number to track:** " + ", ".join(fw["metrics"][:3]) + "."]
    if fw.get("ignore"): L += ["**Ignore:** " + ", ".join(fw["ignore"][:2]) + "."]
    if not buyer:
        refs = _lesson_refs(fw)
        if refs: L += ["", "_From the lessons: " + "; ".join(refs) + "._"]
    s = "\n".join(L)
    return _neutral(s) if buyer else s

def stats():
    d = load()
    return {"frameworks": len(d["frameworks"]), "decision_steps": len(d["decision_order"]), "rules": len(d["rules"]),
            "cites": sum(len(f["cites"]) for f in d["frameworks"]) + sum(len(x["cites"]) for x in d["decision_order"]), "checksum": d.get("checksum")}

def applies(kind=None, text=0, kind_arg=None):
    """Decorator for entrypoints: sets the method topic from the call's text argument (position or kwarg name) for everything the
    call does, including tools.persona() prompts and background work launched with copied context. kind_arg names an argument whose
    value overrides `kind` (e.g. a review kind or build skill). An outer topic with text is kept (nested calls inherit it)."""
    import functools, inspect
    def deco(fn):
        sig = inspect.signature(fn)
        @functools.wraps(fn)
        def w(*a, **k):
            cur = _TOPIC.get()
            if cur and cur.get("text"): return fn(*a, **k)
            try:
                b = sig.bind_partial(*a, **k); args = b.arguments
                names = list(sig.parameters)
                tv = args.get(names[text]) if isinstance(text, int) and text < len(names) else args.get(text)
                if isinstance(tv, dict): tv = " ".join(str(v) for v in tv.values() if isinstance(v, (str, int, float)))
                kv = kind
                if kind_arg:
                    x = args.get(kind_arg)
                    if isinstance(x, (list, tuple)): x = x[0] if x else None
                    if isinstance(x, str) and x and x != "auto": kv = x
                tok = _TOPIC.set({"text": str(tv or "")[:2000], "kind": kv})
            except Exception:
                return fn(*a, **k)
            try: return fn(*a, **k)
            finally: _TOPIC.reset(tok)
        return w
    return deco

def task_block():
    """For agentic tasks (member computer): the method only when the task is a business task the frameworks cover; '' for code/files chores."""
    t = _TOPIC.get() or {}
    try:
        if not match(t.get("text") or "", None, 1): return ""
        return "\n\n" + block(t.get("text"), t.get("kind"), mode="coach") + "\nApply the method to the work you produce (plans, reports, analyses), not just to what you say."
    except Exception:
        return ""
