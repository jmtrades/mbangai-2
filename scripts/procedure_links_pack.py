#!/usr/bin/env python3
"""Build bounded batches for linking procedures to code and tests.

Reads the reviewed ledger only; never the teaching bodies. Each row carries a
short summary, the mapped packages and retrieval candidates (real symbols and
real test ids found by keyword match). A candidate is a place to look, not a
link. Reviewers pick, and procedure_links_merge.py checks every pick exists."""
import ast, json, math, re, sys, collections
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LED = ROOT / "docs/procedure_ledger"
STOP = set("""the a an and or of to in on for with is are be by as at it this that from not no if then than when you your they their them we our
have has had do does did will would can could should may might must but so into out up down over under only also more most very just about
member members client clients source body lines line text procedure field""".split())
WORD = re.compile(r"[a-z][a-z0-9]{2,}")

def words(s):
    return [w for w in WORD.findall(s.lower().replace("_", " ")) if w not in STOP]

def symbols():
    out = []
    for p in sorted((ROOT / "operator_ai").rglob("*.py")):
        rel = p.relative_to(ROOT).as_posix()
        try: tree = ast.parse(p.read_text(encoding="utf-8"))
        except Exception: continue
        for n in tree.body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and not n.name.startswith("_"):
                doc = (ast.get_docstring(n) or "")[:160]
                out.append((f"{rel}::{n.name}", words(rel + " " + n.name) * 2 + words(doc)))
    return out

def tests():
    out = []
    for p in sorted((ROOT / "tests").glob("test_*.py")):
        rel = p.relative_to(ROOT).as_posix()
        try: tree = ast.parse(p.read_text(encoding="utf-8"))
        except Exception: continue
        for n in tree.body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test_"):
                out.append((f"{rel}::{n.name}", words(p.stem + " " + n.name) * 2 + words((ast.get_docstring(n) or "")[:160])))
    return out

class Index:
    def __init__(self, items):
        self.names = [n for n, _ in items]
        self.lens = [len(ws) for _, ws in items]
        self.post = collections.defaultdict(list)
        for i, (_, ws) in enumerate(items):
            for w, c in collections.Counter(ws).items(): self.post[w].append((i, c))
        self.n = len(items)
    def top(self, q, k):
        sc = collections.Counter()
        for w in set(q):
            ps = self.post.get(w)
            if not ps: continue
            idf = math.log(1 + self.n / (1 + len(ps)))
            for i, c in ps: sc[i] += idf * (1 + math.log(c))
        ranked = sorted(sc, key=lambda i: sc[i] / (1 + 0.02 * self.lens[i]), reverse=True)
        return [self.names[i] for i in ranked[:k]]

def main(size=60):
    rev = json.loads((LED / "ledger_reviewed.json").read_text(encoding="utf-8"))
    gen = {}
    for r in json.loads((LED / "ledger.json").read_text(encoding="utf-8")).get("records", []):
        for p in r.get("procedures", []): gen[p["id"]] = p
    sym, tst = Index(symbols()), Index(tests())
    rows = []
    for rec in rev["records"]:
        for p in rec["procedures"]:
            f = p["fields"]
            def t(k, m, f=f):
                x = f.get(k) or {}
                return (x.get("text") or "")[:m] if x.get("status") not in ("not_applicable", "unknown") else ""
            summary = " | ".join(s for s in (t("trigger_applicability", 110), t("ordered_steps", 170), t("artifacts", 60)) if s)
            q = words(summary + " " + " ".join(gen.get(p["id"], {}).get("mapped_packages") or []))
            live = {k: v.get("status") for k, v in f.items()}
            rows.append({"id": p["id"], "pk": gen.get(p["id"], {}).get("mapped_packages") or [],
                         "no_body": all(s in ("unknown", "not_applicable") for s in live.values()),
                         "unsafe": bool(p.get("unsafe_or_rejected")),
                         "s": summary, "code": sym.top(q, 5), "tests": tst.top(q, 5)})
    out = LED / "links"; out.mkdir(exist_ok=True)
    n = 0
    for i in range(0, len(rows), size):
        (out / f"in_{n:02d}.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows[i:i + size]) + "\n", encoding="utf-8")
        n += 1
    print(len(rows), "procedures", n, "batches", sum(len(json.dumps(r)) for r in rows), "bytes")

if __name__ == "__main__":
    main(*(int(a) for a in sys.argv[1:]))
