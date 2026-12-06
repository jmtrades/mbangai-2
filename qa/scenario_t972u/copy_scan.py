"""t972u: member-facing copy. As anon and as a new member, GET every parameter-free GET route (JSON + HTML) and scan what comes back
for AI model / provider names, course / lesson / SOP names and citations. Owner-only routes are refused for a member, so whatever a member
or visitor can read is in scope. usage: copy_scan.py"""
import _env, json, os, re, collections
from fastapi.testclient import TestClient
from operator_ai.app import app
from operator_ai import buyer, csrf_guard
boot = TestClient(app); boot.__enter__(); buyer._RL.clear()
m = TestClient(app); m.__enter__()
r = m.post("/api/signup", json={"invite": buyer.new_invite("t972u", 7, "t972u"), "business": "Copy Co", "display": "Cee", "username": "t972u-copy",
                                "password": "t972u-password-123", "accept_terms": True}); assert r.status_code == 200, r.text
csrf_guard.arm_client(m); anon = TestClient(app)
BANNED = re.compile(r"\b(?:grok|x\.?ai|openai|chat ?gpt|gpt-?\d\w*|claude|anthropic|gemini|llama|mistral|deepseek|elevenlabs|deepgram|whisper|higgsfield|kling|runway|"
                    r"jeremy haynes|haynes|kajabi|\[S\d+\]|SOP[- ]?\d+|lesson \d+|according to the course)\b", re.I)
def flat(rs):
    for r in rs:
        if type(r).__name__ == "_IncludedRouter": yield from flat(r.original_router.routes)
        elif type(r).__name__ == "Mount": continue
        else: yield r
paths = sorted({r.path for r in flat(app.router.routes) if "GET" in (getattr(r, "methods", None) or set()) and "{" not in getattr(r, "path", "{")
                and not re.search(r"logout|/stream$|/events$|/sse|/ws\b|export|download|backup", r.path)})
hits = collections.defaultdict(list); n = collections.Counter()
for who, c in (("anon", anon), ("member", m)):
    for p in paths:
        try: r = c.get(p, follow_redirects=False)
        except Exception as e: n["crash"] += 1; continue
        n[f"{who}_{r.status_code // 100}xx"] += 1
        if r.status_code >= 500: hits[(who, p)].append({"hit": f"HTTP {r.status_code}", "ctx": r.text[:300]})
        if r.status_code != 200: continue
        ct = r.headers.get("content-type", "")
        if not ("json" in ct or "html" in ct or "text" in ct): continue
        txt = r.text
        if "html" in ct: txt = re.sub(r"<script\b.*?</script>|<style\b.*?</style>|<[^>]+>", " ", txt, flags=re.S)   # visible text only
        for mm in BANNED.finditer(txt):
            ctx = txt[max(0, mm.start() - 90): mm.end() + 90].replace("\n", " ")
            if len(hits[(who, p)]) < 3: hits[(who, p)].append({"hit": mm.group(0), "ctx": ctx})
out = {"paths": len(paths), "requests": sum(v for k, v in n.items()), "codes": dict(n), "routes_with_hits": len(hits),
       "hits": [{"who": k[0], "path": k[1], "samples": v} for k, v in sorted(hits.items())]}
json.dump(out, open(os.path.join(_env.OUT, "copy_scan.json"), "w"), indent=1)
print(json.dumps({k: v for k, v in out.items() if k != "hits"}), flush=True); os._exit(0)
