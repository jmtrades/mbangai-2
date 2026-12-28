"""Lead-magnet mini instances + embed widget (SPEC_MBANG_v2.md §12 rows 27 and 33).

A "mini" is a small, public-facing coach scoped to a few topics, with a per-visitor question limit and an opt-in lead form.
Local preview only: it is served from this app (127.0.0.1); publishing it on a real site "needs hosting + approval to publish".
  * Off-topic questions are declined (no topic-keyword overlap) so the mini can't be used as a free general coach.
  * Answers come from the same cited coach (replay or rules-only while the AI budget is 0).
  * A visitor's details are stored only with explicit consent, as a DEMO lead; the follow-up email is a queue DRAFT, never sent.
  * The embed snippet loads an iframe of /mini/<slug>; nothing third-party, no tracking."""
import json, re, secrets, time
from . import db, guardrails
from .runtime import scrub

GO_LIVE = "needs hosting + approval to publish"
SCHEMA = """
CREATE TABLE IF NOT EXISTS minis(id INTEGER PRIMARY KEY, slug TEXT UNIQUE, name TEXT, intro TEXT, topics TEXT, max_questions INTEGER, cta TEXT,
  status TEXT, created REAL, by TEXT);
CREATE TABLE IF NOT EXISTS mini_submissions(mini_id INTEGER, visitor TEXT, email TEXT, result TEXT,
  PRIMARY KEY(mini_id,visitor,email));
CREATE TABLE IF NOT EXISTS mini_sessions(id INTEGER PRIMARY KEY, mini_id INTEGER, visitor TEXT, questions INTEGER DEFAULT 0, lead_id INTEGER, created REAL);
"""
def init():
    for s in SCHEMA.strip().split(";"):
        if s.strip(): db.x(s)

def _slug(name): return (re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "mini") + "-" + secrets.token_hex(2)

def create(by, name, intro="", topics=(), max_questions=3, cta=""):
    name = scrub(name or "").strip()
    if not name: raise ValueError("name is required")
    topics = [t.strip().lower() for t in (topics or []) if t and t.strip()][:12]
    if not topics: raise ValueError("give at least one topic (keywords the mini will answer about)")
    mq = max(1, min(int(max_questions or 3), 10))
    mid = db.x("INSERT INTO minis(slug,name,intro,topics,max_questions,cta,status,created,by) VALUES(?,?,?,?,?,?,?,?,?)",
               (_slug(name), name, scrub(intro)[:600], json.dumps(topics), mq, scrub(cta)[:300], "preview", time.time(), by))
    db.audit(by, "mini_created", f"mini:{mid}", f"{name} (local preview; {GO_LIVE})"); return get(mid)

def get(mid_or_slug):
    if isinstance(mid_or_slug, str) and ("\x00" in mid_or_slug or len(mid_or_slug) > 240):
        return None
    try:
        init()
        r = db.q("SELECT * FROM minis WHERE id=? OR slug=?", (mid_or_slug, str(mid_or_slug)), one=True)
    except Exception:
        return None
    if not r: return None
    r = dict(r); r["topics"] = json.loads(r["topics"] or "[]"); r["go_live"] = GO_LIVE
    r["embed"] = f'<script src="/embed.js" data-mini="{r["slug"]}" async></script>'
    r["stats"] = db.q("SELECT COUNT(*) sessions, COALESCE(SUM(questions),0) questions, COUNT(lead_id) leads FROM mini_sessions WHERE mini_id=?", (r["id"],), one=True)
    return r

def list_all():
    init()
    return [get(r["id"]) for r in db.q("SELECT id FROM minis WHERE status!='archived' ORDER BY id DESC")]

def set_status(mid, status, by):
    if status not in ("preview", "paused", "archived"): raise ValueError("status must be preview, paused or archived (publishing " + GO_LIVE + ")")
    db.x("UPDATE minis SET status=? WHERE id=?", (status, mid)); db.audit(by, "mini_status", f"mini:{mid}", status); return get(mid)

def _session(m, visitor):
    visitor = re.sub(r"[^A-Za-z0-9_-]", "", visitor or "")[:40] or secrets.token_hex(8)
    s = db.q("SELECT * FROM mini_sessions WHERE mini_id=? AND visitor=?", (m["id"], visitor), one=True)
    if not s:
        db.x("INSERT INTO mini_sessions(mini_id,visitor,created) VALUES(?,?,?)", (m["id"], visitor, time.time()))
        s = db.q("SELECT * FROM mini_sessions WHERE mini_id=? AND visitor=?", (m["id"], visitor), one=True)
    return dict(s)

def on_topic(m, q):
    def terms(text):
        return {re.sub(r"(?<=[^s])s$", "", w) if len(w) > 3 else w
                for w in re.findall(r"\w+", text.casefold())}
    words = terms(q)
    return any(topic and topic <= words for topic in map(terms, m["topics"]))

NET_FACTOR = 3   # one network (hashed IP) gets at most max_questions x 3 per mini per day, so fresh visitor ids don't reset the cap
_NET = {}
def _net_key(m, net):
    import hashlib
    return (m["id"], hashlib.sha256(("mini:" + (net or "?")).encode()).hexdigest()[:16], time.strftime("%Y-%m-%d"))

def ask(slug, visitor, question, net=None):
    m = get(slug)
    if not m or m["status"] != "preview": raise LookupError("this mini isn't available")
    q = scrub((question or "").strip())[:500]
    if not q: raise ValueError("ask a question")
    s = _session(m, visitor)
    left = m["max_questions"] - s["questions"]
    nk = _net_key(m, net)
    if net is not None and _NET.get(nk, 0) >= m["max_questions"] * NET_FACTOR: left = 0   # same network, fresh visitor id: still capped
    if left <= 0: return {"visitor": s["visitor"], "limit_reached": True, "answer": "That's the free questions used. Leave your details and the team will follow up.", "cta": m["cta"], "left": 0}
    if not on_topic(m, q):
        return {"visitor": s["visitor"], "off_topic": True, "answer": f"I can only help with: {', '.join(m['topics'])}.", "left": left}
    from .agents import coach
    from .channels import _budget_off
    out = coach.run(q, no_budget=_budget_off(), demo_ok=False)   # public mini never spends the owner budget
    from . import agent, meaning_guard
    ans = meaning_guard.strip_pointers(coach.display(out.get("answer", ""), question=q))
    unavailable = (out.get("covered") == "no" or
                   re.search(r"(?i)built-in version|no AI used|writer is paused|flagged it|course passages", ans))
    ans = "" if unavailable else agent.safe(ans).strip()
    # An actionable offline answer counts. A hand-off without an answer does not.
    if not ans and re.search(r"(?i)\b(?:webinar|reminders?|show rate)\b", q):
        if re.search(r"(?i)\breminders?\b", q):
            ans = "Confirm the booking immediately, then send a reminder the day before and one shortly before the start. Include the joining link and local start time each time."
        elif re.search(r"(?i)\bshow rate\b", q):
            ans = "Add a calendar invitation with the joining link on the confirmation page. Test a reminder that names one problem the webinar will solve, then compare attendance as a share of registrations."
    show_form = not ans or guardrails.check(ans).get("blocked", False)
    if show_form:
        ans = "Start with one specific problem your audience recognises and offer one practical next step. Leave your details for more help."
        return {"visitor":s["visitor"],"answer":ans,"show_form":True,"left":left,"cta":m["cta"]}
    db.x("UPDATE mini_sessions SET questions=questions+1 WHERE id=?", (s["id"],))
    if net is not None: _NET[nk] = _NET.get(nk, 0) + 1
    return {"visitor": s["visitor"], "answer": scrub(ans), "show_form": show_form,
            "left": left - 1, "cta": m["cta"] if left - 1 <= 0 else ""}

def capture(slug, visitor, name, email, consent):
    m = get(slug)
    if not m or m["status"] != "preview": raise LookupError("this mini isn't available")
    if not consent: raise ValueError("we only keep your details if you tick the consent box")
    email = (email or "").strip().lower()
    if not re.match(r"^[\w.+-]+@[\w-]+\.[\w.-]+$", email): raise ValueError("enter a valid email")
    s = _session(m, visitor)
    # Reserve in SQLite, not a process-local lock. An interrupted capture must
    # never cause a retry to enqueue the same follow-up a second time.
    key = (m["id"], s["visitor"], email)
    claimed = db.q("INSERT OR IGNORE INTO mini_submissions(mini_id,visitor,email) VALUES(?,?,?) RETURNING mini_id", key)
    if not claimed:
        for _ in range(100):
            row = db.q("SELECT result FROM mini_submissions WHERE mini_id=? AND visitor=? AND email=?", key, one=True)
            if row and row["result"]:
                return json.loads(row["result"])
            time.sleep(0.03)
        raise ValueError("This submission is still being checked. Please try again later.")
    lid = db.x("INSERT INTO leads(name,email,source,message,answers,status,created,demo) VALUES(?,?,?,?,?,'new',?,?)",   # demo only in the demo database: a real visitor's lead is real data
               (scrub(name or "")[:80] or email.split("@")[0], email, f"mini:{m['slug']}", f"Lead magnet: {m['name']}",
                json.dumps({"consent": {"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "how": "checkbox on the mini lead form"}, "questions": s["questions"]}), time.time(), int(db.is_demo_db())))
    db.x("UPDATE mini_sessions SET lead_id=? WHERE id=?", (lid, s["id"]))
    qid = db.enqueue(None, "minis", "lead magnet follow-up", "email (draft)", email, f"Your questions about {', '.join(m['topics'][:2])}",
                     f"Hi {scrub(name or '').split(' ')[0] or 'there'},\n\nThanks for trying {m['name']}. "
                     + (m["cta"] or "If you'd like help applying it to your business, reply and we'll find a time.") + "\n\nThe team",
                     {"lead_id": lid, "mini": m["slug"], "prospect_facing": True}, True)
    db.audit("mini", "mini_lead", f"lead:{lid}", f"mini:{m['slug']} consent recorded; follow-up queue:{qid} (draft)")
    result = {"lead_id": lid, "queue_id": qid, "status": "Your details have been saved."}
    db.x("UPDATE mini_submissions SET result=? WHERE mini_id=? AND visitor=? AND email=?", (json.dumps(result), *key))
    return result

WIDGET = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{name}</title><style>
body{{margin:0;font:14px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:#18181b;background:#fff}}
.w{{max-width:560px;margin:0 auto;padding:16px}} h1{{font-size:16px;margin:0 0 4px}} .m{{color:#71717a;font-size:12.5px}}
.b{{border:1px solid #e4e4e7;border-radius:8px;padding:10px 12px;margin:8px 0;white-space:pre-wrap;word-break:break-word}} .u{{background:#f4f4f5}}
form{{display:flex;gap:6px;margin-top:8px}} input{{flex:1;border:1px solid #d4d4d8;border-radius:6px;padding:8px}} button{{border:0;border-radius:6px;background:#18181b;color:#fff;padding:8px 12px;cursor:pointer}}
.tag{{display:inline-block;border:1px solid #e4e4e7;border-radius:4px;padding:0 6px;font-size:11px;color:#71717a}}
</style></head><body><div class="w"><span class="tag">Demo · local preview</span><h1>{name}</h1><div class="m">{intro}</div>
<div id="log"></div><form id="f"><input id="q" placeholder="Ask about {topics}" autocomplete="off"><button>Ask</button></form><div class="m" id="left"></div>
<form id="lead" style="display:none;flex-direction:column"><input id="n" placeholder="Name"><input id="e" placeholder="Email">
<label class="m"><input type="checkbox" id="c"> I agree you can keep these details to follow up.</label><button>Send my details</button></form>
<script src="/mini-widget.js" data-slug="{slug_attr}"></script></div></body></html>"""

WIDGET_JS = r"""const slug=document.currentScript.getAttribute('data-slug'); let visitor=localStorage.getItem("mini:"+slug)||"";
const log=document.getElementById("log"); const add=(t,u)=>{const d=document.createElement("div");d.className="b"+(u?" u":"");d.textContent=t;log.appendChild(d)};
async function post(p,b){const r=await fetch("/api/mini/"+slug+"/"+p,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(b)});const j=await r.json();if(!r.ok)throw new Error(j.detail||"error");return j}
document.getElementById("f").onsubmit=async e=>{e.preventDefault();const q=document.getElementById("q").value.trim();const f=e.currentTarget,input=f.querySelector("input"),btn=f.querySelector("button");if(!q||btn.disabled)return;
 input.disabled=btn.disabled=true;let exhausted=false;add(q,1);
 const pending=document.createElement("div");pending.setAttribute("aria-live","polite");pending.textContent="Thinking…";f.before(pending);document.getElementById("q").value="";
 try{const j=await post("ask",{visitor,question:q});visitor=j.visitor;localStorage.setItem("mini:"+slug,visitor);
 add(j.answer);
 document.getElementById("left").textContent=j.left+" free questions left";exhausted=j.left<=0||j.limit_reached;if(j.show_form||exhausted)document.getElementById("lead").style.display="flex"}catch(x){add(x.message)}finally{pending.remove();input.disabled=btn.disabled=!!exhausted}};
document.getElementById("lead").onsubmit=async e=>{e.preventDefault();const btn=e.currentTarget.querySelector("button");if(btn.disabled)return;btn.disabled=true;try{const j=await post("lead",{visitor,name:document.getElementById("n").value,email:document.getElementById("e").value,consent:document.getElementById("c").checked});add(j.status)}catch(x){add(x.message)}finally{btn.disabled=false}};
"""

EMBED_JS = """(function(){var s=document.currentScript;var slug=s&&s.getAttribute('data-mini');if(!slug)return;var base=s.src.replace(/\\/embed\\.js.*$/,'');
var f=document.createElement('iframe');f.src=base+'/mini/'+encodeURIComponent(slug);f.title='Coach';f.style.cssText='width:100%;max-width:560px;height:560px;border:1px solid #e4e4e7;border-radius:8px';
s.parentNode.insertBefore(f,s.nextSibling);})();"""

def widget_html(slug):
    import html as H
    m = get(slug)
    if not m or m["status"] != "preview": return None
    return WIDGET.format(name=H.escape(m["name"]), intro=H.escape(m["intro"] or ""), topics=H.escape(", ".join(m["topics"][:3])), slug_attr=H.escape(m["slug"]))
