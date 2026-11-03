"""Mine the programme owner's speaking style from his OWN material only (course transcripts + his public YouTube/guest podcast).
Reference (contrast) corpus: Haynes/Fladlien transcripts, used only to find what is distinctive. Output: data/voice/mined.json."""
import json, re, collections, math, glob, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KB = os.path.join(ROOT, "data/kb")
def words(t): return re.findall(r"[a-z']+", t.lower())
def load(paths, cap=None):
    out = []
    for p in paths[:cap]:
        try: out.append((p, open(p, encoding="utf-8", errors="ignore").read()))
        except Exception: pass
    return out
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from voice_eval import heldout_files   # held-out passages for the blind eval are never mined
HELD = set(heldout_files())
PUBLIC = [f for f in sorted(glob.glob(KB + "/owner_public/*.txt")) if f not in HELD and not f.endswith(".times.txt")]
own = load(sorted(glob.glob(os.environ.get("OPERATOR_KNOWLEDGE_STORE", "/workspace/operator-ai/data/knowledge_store") + "/views/current" + "/course/transcripts/*.txt"))) + load(PUBLIC) + load(sorted(glob.glob(KB + "/owner_guest/*.txt")))
ref = load(sorted(glob.glob(KB + "/ref_ads_funnels/*.txt")), 150) + load(sorted(glob.glob(KB + "/ref_webinars/*.txt")), 600) + load(sorted(glob.glob(KB + "/ref_offers/*.txt")), 60)
def grams(docs, n):
    c = collections.Counter()
    for _, t in docs:
        w = words(t)
        c.update(" ".join(w[i:i+n]) for i in range(len(w)-n+1))
    return c
res = {"own_docs": len(own), "ref_docs": len(ref)}
for n in (2, 3, 4):
    a, b = grams(own, n), grams(ref, n); A, B = sum(a.values()), sum(b.values())
    sc = []
    for g, ca in a.items():
        if ca < 25: continue
        cb = b.get(g, 0)
        lo = math.log((ca + 1) / A) - math.log((cb + 1) / B)
        sc.append((lo * math.log(ca), g, ca, cb))
    sc.sort(reverse=True)
    res[f"distinctive_{n}"] = [(g, ca, cb) for _, g, ca, cb in sc[:60]]
# public-video style stats (cleaner solo speech)
pub = load(PUBLIC)
def stats(docs):
    W = sum(len(words(t)) for _, t in docs) or 1
    allw = collections.Counter(w for _, t in docs for w in words(t))
    f = lambda *ws: round(1000 * sum(allw[x] for x in ws) / W, 2)
    return {"words": W, "per_1000": {"you/your": f("you", "your", "you're"), "i/me/my": f("i", "me", "my"), "we/us/our": f("we", "us", "our"),
            "man/bro/guys": f("man", "bro", "guys"), "right/okay": f("right", "okay"), "literally": f("literally"), "basically": f("basically"),
            "money": f("money", "cash", "revenue"), "simple": f("simple", "simply"), "need": f("need", "needs"), "go": f("go", "let's")}}
res["stats_own_public"] = stats(pub); res["stats_course"] = stats(load(sorted(glob.glob(os.environ.get("OPERATOR_KNOWLEDGE_STORE", "/workspace/operator-ai/data/knowledge_store") + "/views/current" + "/course/transcripts/*.txt")))); res["stats_ref"] = stats(ref)
os.makedirs(os.path.join(ROOT, "data/voice"), exist_ok=True)
json.dump(res, open(os.path.join(ROOT, "data/voice/mined.json"), "w"), indent=1)
for n in (2, 3, 4): print(n, [g for g, _, _ in res[f"distinctive_{n}"][:45]])
print(json.dumps({k: res[k] for k in ("stats_own_public", "stats_course", "stats_ref")}, indent=0))
