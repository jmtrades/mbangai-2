"""Build + verify operator_ai/method_data/mbang_method.json from scripts/method_src.py.
Reads the course + SOPs from the knowledge store's read view (datacenter-v1; originals in /workspace/course, /workspace/sops are never read here). Every cite anchor must occur in its file (line recorded); any miss fails the build.
Also guards against quoting: no 9-word run of method text may appear verbatim in any transcript."""
import json, os, re, sys, hashlib
sys.path.insert(0, os.path.dirname(__file__))
import method_src as M

VIEW = os.environ.get("OPERATOR_KNOWLEDGE_STORE", "/workspace/operator-ai/data/knowledge_store") + "/views/current"
COURSE = os.environ.get("MBANG_COURSE_DIR", VIEW + "/course")
SOPS = os.environ.get("MBANG_SOPS_DIR", VIEW + "/sops")
OUT = os.path.join(os.path.dirname(__file__), "..", "operator_ai", "method_data", "mbang_method.json")

titles = {m["wistia_id"]: m["title"] for m in json.load(open(os.path.join(COURSE, "media_ids.json")))}
def sop_title(name):
    return name.replace("_1_", "").replace(".txt", "").replace("_-_", " - ").replace("_", " ").strip().title() + " (SOP)"

def path_of(f):
    if f.startswith("transcripts/") or f.startswith("summaries/"): return os.path.join(COURSE, f)
    if f.startswith("course/"): return os.path.join(COURSE, f[len("course/"):])
    if f.startswith("sops/"): return os.path.join(SOPS, f[len("sops/"):])
    raise ValueError(f)

_cache = {}
def lines(f):
    if f not in _cache:
        _cache[f] = open(path_of(f), errors="replace").read().splitlines()
    return _cache[f]

errors = []
def cite(f, rx):
    p = path_of(f)
    if not os.path.exists(p):
        errors.append("missing file " + f); return None
    r = re.compile(rx, re.I)
    for i, ln in enumerate(lines(f), 1):
        if r.search(ln):
            if f.startswith("transcripts/"):
                wid = f.split("/")[1][:-4]; title = titles.get(wid, wid); kind = "lesson"
            else:
                wid = os.path.basename(f)[:-4]; title = sop_title(os.path.basename(f)); kind = "sop"
            return {"file": f, "id": wid, "title": title, "kind": kind, "line": i, "anchor": rx}
    errors.append("anchor %r not in %s" % (rx, f)); return None

def conv(c): return [x for x in (cite(*t) for t in c) if x]

order = [dict(d, cites=conv(d["cites"])) for d in M.DECISION_ORDER]
fws = []
for f in M.F:
    f = dict(f); f["cites"] = conv(f["cites"])
    re.compile(f["triggers"])
    if not f["cites"]: errors.append("no cites: " + f["id"])
    fws.append(f)

# rulebook rules (already distilled + human-reviewed), with their lesson sources
rules = []
rb = os.path.join(COURSE, "rulebook.md"); sec = None; cur = None
for i, ln in enumerate(open(rb).read().splitlines(), 1):
    m = re.match(r"## (\w+)", ln)
    if m: sec = m.group(1); continue
    m = re.match(r"(\d+)\. (.+?)\s*$", ln)
    if m and sec:
        cur = {"id": "%s.%s" % (sec, m.group(1)), "section": sec, "text": m.group(2).strip(), "line": i, "sources": []}; rules.append(cur); continue
    m = re.match(r"\s+_Source: (.+)_\s*$", ln)
    if m and cur is not None:
        for t, wid in re.findall(r"([^;]+?) \((\w{10})\)", m.group(1)):
            cur["sources"].append({"title": t.strip(), "id": wid, "file": "transcripts/%s.txt" % wid})
        cur = None

# anti-quote guard: no 9-word run of our authored text appears verbatim in transcripts
def words(s): return re.findall(r"[a-z0-9']+", s.lower())
authored = []
def walk(x):
    if isinstance(x, str): authored.append(x)
    elif isinstance(x, list): [walk(y) for y in x]
    elif isinstance(x, dict): [walk(v) for k, v in x.items() if k not in ("cites", "triggers", "anchor", "id", "file")]
walk(fws); walk(order); walk(M.STYLE)
grams = set()
for s in authored:
    w = words(s)
    for j in range(len(w) - 8): grams.add(" ".join(w[j:j + 9]))
hits = []
tdir = os.path.join(COURSE, "transcripts")
for fn in os.listdir(tdir):
    w = words(open(os.path.join(tdir, fn), errors="replace").read())
    for j in range(len(w) - 8):
        g = " ".join(w[j:j + 9])
        if g in grams: hits.append((fn, g))
if hits: errors.append("verbatim 9-gram overlap: %s" % hits[:5])

if errors:
    print("BUILD FAILED"); [print(" -", e) for e in errors]; sys.exit(1)
data = {"version": 1, "decision_order": order, "style": M.STYLE, "frameworks": fws, "rules": rules, "never": M.NEVER}
# semantic routing vectors (local bge-small, same model as KB dense recall): name + summary + first move + diagnostic questions.
try:
    import numpy as np
    from operator_ai import embeddings as _E
    _t = [f"{f['neutral']}. {f['summary']} {f['first_move']} " + " ".join(f["diagnostic_questions"]) for f in data["frameworks"]]
    _V = np.array(list(_E.model().embed(_t)), dtype=np.float32); _V /= np.linalg.norm(_V, axis=1, keepdims=True)
    data["vec_model"] = _E.MODEL; data["vectors"] = [[round(float(x), 4) for x in v] for v in _V]
except Exception as e:
    print("WARN: no semantic vectors:", repr(e)[:200])
blob = json.dumps(data, indent=1, ensure_ascii=False)
data["checksum"] = hashlib.sha256(blob.encode()).hexdigest()[:16]
json.dump(data, open(OUT, "w"), indent=1, ensure_ascii=False)
print("ok: %d frameworks, %d decision steps, %d rules, %d cites" % (len(fws), len(order), len(rules), sum(len(f["cites"]) for f in fws) + sum(len(d["cites"]) for d in order)))
