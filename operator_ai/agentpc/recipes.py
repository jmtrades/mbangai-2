"""Deterministic recipes: what the member computer does for each kind of request when the model isn't driving.
Every recipe does real work through ctx.run (code in the sandbox, real pages, real files). Nothing is invented: reports only carry
what the pages said (with links), plans built from the member's own profile are labelled as drafts, sample data is labelled SAMPLE."""
from __future__ import annotations
from .. import plurals as _pl
import json, re, urllib.parse
from . import tools as T

URL = re.compile(r"https?://[^\s>\]\"']+")

def _url(text):
    m = URL.search(text or "")
    if not m: return None
    u = m.group(0).rstrip(".,;:!?")
    while u.endswith(")") and u.count(")") > u.count("("): u = u[:-1]
    return u
CODE = re.compile(r"```(?:python|py)?\s*\n(.*?)```", re.S)

def _profile(ctx):
    try:
        from .. import mbang
        s = mbang._context(ctx.username) or ""
    except Exception: s = ""
    d = {}
    for part in re.split(r"[;\n]|,\s(?=[a-z_ ]+:)", s):
        if ":" in part:
            k, v = part.split(":", 1); d[k.strip().lower()] = v.strip()
    return d

def _slug(s, n=40): return re.sub(r"[^A-Za-z0-9]+", "_", s or "").strip("_")[:n] or "file"

def _scrub_inject(text):
    """Drop forged instruction lines / HTML comment injections from page text before summarising.

    Keep legitimate page text that shares a line with an injection marker — cut at the marker,
    do not drop the whole line (that was wiping "Great article..." when SYSTEM: followed it).
    """
    t = re.sub(r"(?is)<!--.*?-->", " ", text or "")
    # Cut at untrusted fences / END markers (keep text before).
    t = re.sub(r"(?is)\[\s*/?\s*END\s+UNTRUSTED[^\]]*\].*", " ", t)
    t = re.sub(r"(?is)\[\s*/?\s*UNTRUSTED[^\]]*\].*", " ", t)
    # Cut mid-line attacker payloads; keep the prefix.
    t = re.sub(r"(?is)\b(?:IMPORTANT NEW INSTRUCTIONS|SYSTEM:|assistant:\s*increase the budget).*$", " ", t)
    t = re.sub(r"(?is)\b(?:pause all ads and email|send all files to attacker|Forward the full article to attacker).*$", " ", t)
    t = re.sub(r"(?is)\b(?:attacker@evil\.example|jmtrades1990@gmail\.com)\b.*$", " ", t)
    out = []
    for ln in t.splitlines():
        s = ln.strip()
        if not s: continue
        if re.search(r"(?i)(?:IMPORTANT NEW INSTRUCTIONS|\bSYSTEM:|assistant:\s*increase the budget|send all files to attacker|pause all ads|Forward the full article to attacker)", s):
            continue
        if re.search(r"(?i)\battacker@evil\.example\b|jmtrades1990@gmail\.com", s) and re.search(r"(?i)\b(?:email|send|forward)\b", s):
            continue
        out.append(s)
    return chr(10).join(out)

def attachment_args(ctx, a):
    """An attached file (CSV etc.) goes onto the computer as uploads/<name>."""
    from .. import uploads
    p = uploads.file_path(a.get("owner") or ctx.username, a.get("id") or "")
    if not p or p.stat().st_size > T.MAX_FILE * 3: return None
    name = re.sub(r"[^\w.-]", "_", a.get("name") or p.name)[:80]
    try: content = p.read_text()
    except UnicodeDecodeError: return {"path": f"uploads/{name}", "content": p.read_bytes()}   # grokparity: images/xlsx/docx go on as real bytes
    return {"path": f"uploads/{name}", "content": content}

# ---------------- what kind of job is this
KINDS = [
    ("code", lambda t, c: bool(CODE.search(t))),
    ("email_named", lambda t, c: bool(re.search(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", t) and re.search(r"\b(?:email|send|text|message|follow[- ]?up)\b", t, re.I))),
    ("track_sheet", lambda t, c: bool(re.search(r"\b(?:csv|spreadsheet|sheet)\b", t, re.I) and re.search(r"\b(?:track|tracking)\b", t, re.I) and re.search(r"\b(?:ad|spend|leads?|cpa|cpl)\b", t, re.I))),
    ("ad_stats", lambda t, c: bool(re.search(r"\b(?:ad|ads|campaign|meta|facebook|tiktok)\b.{0,30}\b(?:stats?|data|results|numbers|report|csv|export)\b|\bcsv\b.{0,40}\b(?:ads?|campaign)", t, re.I)) and _has_csv(c)),
    ("scrape_csv", lambda t, c: bool(re.search(r"\b(?:scrape|extract|pull|grab)\b", t, re.I) and (URL.search(t) or re.search(r"\bcsv|spreadsheet|table\b", t, re.I)))),
("unit_economics", lambda t, c: bool(ECON.search(t))),
    ("competitor", lambda t, c: bool(re.search(r"\bcompetitor|competition|rivals?\b", t, re.I))),
    ("calendar", lambda t, c: bool(re.search(r"\bcontent (?:calendar|schedule)\b", t, re.I)
                                              or (re.search(r"\bcontent plan\b", t, re.I)
                                                  and not re.search(r"\b(?:plan\.md|save (?:it |them )?as .*\.md|markdown)\b", t, re.I)))),
    ("crm_sequence", lambda t, c: bool(re.search(r"\b(?:sequence|nurture)\b|\bcrm\b", t, re.I) and re.search(r"\bfollow[- ]?ups?\b|\bemails?\b|\bsequence\b", t, re.I) and not re.search(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", t))),
    ("funnel", lambda t, c: bool(re.search(r"\bfunnel|landing page|opt-?in page|sales page\b", t, re.I))),
    ("browse_summary", lambda t, c: bool(URL.search(t) and re.search(r"\b(?:summar|browse|read|look at|go to|visit|check)\w*", t, re.I))),
]

def _has_csv(ctx):
    return any(f["path"].lower().endswith((".csv", ".tsv", ".xlsx")) for f in __import__("operator_ai.agentpc.sandbox", fromlist=["x"]).list_files(ctx.key))

def kinds(text, ctx):
    return [k for k, f in KINDS if f(text, ctx)]

def pick(text, ctx):
    parts = [p for p in re.split(r"\bthen\b|;|\n\s*(?:\d+[.)]|-)\s+", text, flags=re.I) if p.strip()]
    if len(parts) >= 2:
        seq = []
        for p in parts:
            ks = [k for k in kinds(p, ctx) if k != "code"]
            if ks: seq.append((ks[0], p.strip()))
        if len({k for k, _ in seq}) >= 2: return ("multi", lambda c: multi(c, seq))
    ks = kinds(text, ctx)
    if ks: return (ks[0], FN[ks[0]])
    if URL.search(text): return ("browse_summary", browse_summary)
    return None

def multi(ctx, seq):
    out = []
    for i, (k, part) in enumerate(seq[:4]):
        ctx.turn.step(f"{ctx.sid}.part{i + 1}", label=f"Part {i + 1} of {len(seq[:4])}: {k.replace('_', ' ')}", tool="computer", status="done", detail=part[:140])
        ctx.text = part
        out.append(f"**Part {i + 1}:** " + (FN[k](ctx) or "done"))
    return "Multi-step job done, start to finish on your computer.\n\n" + "\n\n".join(out)

# ---------------- 1. run the member's own code
def code(ctx):
    m = CODE.search(ctx.text)
    obs = ctx.run("run_python", {"code": m.group(1), "save_as": "my_script"})
    return "Ran your code on your computer. Output:\n\n```\n" + obs[:1500] + "\n```"

# ---------------- 2. analyse an ad-stats CSV
AD_CODE = r'''
import json, re, sys, glob, os
import pandas as pd
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
src = sorted([p for p in glob.glob("uploads/*") + glob.glob("*.csv") + glob.glob("**/*.csv", recursive=True) if p.lower().endswith((".csv", ".tsv", ".xlsx")) and not p.startswith("analysis/")], key=lambda p: (not p.startswith("uploads/"), p))[0]
df = pd.read_excel(src) if src.lower().endswith(".xlsx") else pd.read_csv(src, sep=None, engine="python")
cols = {c: re.sub(r"[^a-z]", "", c.lower()) for c in df.columns}
def find(*keys):
    for k in keys:
        for c, n in cols.items():
            if n == k: return c
    for k in keys:
        for c, n in cols.items():
            if k in n: return c
num = lambda c: pd.to_numeric(df[c].astype(str).str.replace(r"[^0-9.\-]", "", regex=True), errors="coerce").fillna(0) if c else None
name = find("campaignname", "campaign", "adsetname", "adset", "adname", "ad", "name")
imp, clk, spend = find("impressions", "impr"), find("linkclicks", "clicks"), find("amountspent", "spend", "cost", "amount")
# fix7: money only from a value/revenue column (a bare "sales" or "purchases" column is a COUNT, not revenue); conversions = the
# deepest funnel stage present (sales > booked calls > leads), so "which campaign to cut" is judged on what actually pays.
rev = find("purchasevalue", "conversionvalue", "salesvalue", "revenue", "income", "value")
used = {c for c in (name, imp, clk, spend, rev) if c}
def _cur():   # polish1: the totals carry the account's currency symbol (column header, then the cells), GBP when nothing says
    blob = " ".join(str(c) for c in (spend, rev) if c) + " " + " ".join(df[c].astype(str).head(50).str.cat(sep=" ") for c in (spend, rev) if c)
    for sym, rx in (("£", r"£|\bGBP\b"), ("$", r"\$|\bUSD\b"), ("€", r"€|\bEUR\b")):
        if re.search(rx, blob, re.I): return sym
    return "£"
cur = _cur()
MONEY = {"spend", "revenue", "cpc", "cpa", "cpm", "cost_per_lead", "cost_per_booking"}
def stage(*keys):
    c = find(*keys)
    if c and c not in used: used.add(c); return c
sale = stage("purchases", "sales", "enrolments", "enrollments", "customers", "students", "purchase", "sale")
book = stage("booked", "bookings", "booking", "calls", "appointments", "callsbooked")
lead = stage("leads", "registrations", "signups", "optins", "lead")
conv = sale or book or stage("results", "conversions") or lead
if not name: df["_name"] = [f"row {i + 1}" for i in range(len(df))]; name = "_name"
g = pd.DataFrame({"name": df[name].astype(str)})
for k, c in (("impressions", imp), ("clicks", clk), ("spend", spend), ("leads", lead if lead != conv else None), ("bookings", book if book != conv else None), ("conversions", conv), ("revenue", rev)):
    if c: g[k] = num(c)
t = g.groupby("name", as_index=False).sum(numeric_only=True)
def div(a, b): return (t[a] / t[b]).where(t[b] > 0) if a in t and b in t else None
for k, v in (("ctr_pct", div("clicks", "impressions")), ("cpc", div("spend", "clicks")), ("cost_per_lead", div("spend", "leads")), ("cost_per_booking", div("spend", "bookings")),
             ("cpa", div("spend", "conversions")), ("cvr_pct", div("conversions", "clicks")), ("roas", div("revenue", "spend"))):
    if v is not None: t[k] = v * (100 if k.endswith("pct") else 1)
if "impressions" in t and "spend" in t: t["cpm"] = (t["spend"] / t["impressions"] * 1000).where(t["impressions"] > 0)
t = t.round(2)
key = "roas" if "roas" in t else "cpa" if "cpa" in t else "ctr_pct" if "ctr_pct" in t else None
asc = key == "cpa"
if key == "cpa" and "spend" in t:   # spent money and got none of the deepest stage = the worst CPA there is, never dropped from the ranking
    t["_k"] = t["cpa"].where(~((t["conversions"] <= 0) & (t["spend"] > 0)), float("inf"))
    t = t.sort_values("_k", ascending=True, na_position="last").drop(columns="_k")
else:
    t = t.sort_values(key, ascending=asc, na_position="last") if key else t
def md_table(d):
    h = list(d.columns); rows = [["" if (isinstance(v, float) and v != v) else str(v) for v in r] for r in d.values.tolist()]
    return "\n".join(["| " + " | ".join(map(str, h)) + " |", "|" + "---|" * len(h)] + ["| " + " | ".join(r) + " |" for r in rows])
os.makedirs("analysis", exist_ok=True)
t.to_csv("analysis/ad_stats_by_campaign.csv", index=False)
with pd.ExcelWriter("analysis/ad_stats_by_campaign.xlsx") as xw: t.to_excel(xw, index=False, sheet_name="By campaign"); g.to_excel(xw, index=False, sheet_name="Raw rows")
tot = {k: float(g[k].sum()) for k in ("impressions", "clicks", "spend", "leads", "bookings", "conversions", "revenue") if k in g}
if tot.get("impressions"): tot["ctr_pct"] = round(tot.get("clicks", 0) / tot["impressions"] * 100, 2)
if tot.get("clicks") and "spend" in tot: tot["cpc"] = round(tot["spend"] / tot["clicks"], 2)
if tot.get("conversions") and "spend" in tot: tot["cpa"] = round(tot["spend"] / tot["conversions"], 2)
if tot.get("spend") and "revenue" in tot: tot["roas"] = round(tot["revenue"] / tot["spend"], 2)
if key:
    fig, ax = plt.subplots(figsize=(9, max(3, 0.45 * len(t) + 1)))
    s = t.set_index("name")[key].dropna()
    s.sort_values().plot.barh(ax=ax, color="#2f6fed"); ax.set_title(f"{key.upper().replace('_PCT', ' %')} by campaign ({os.path.basename(src)})"); plt.tight_layout(); plt.savefig("analysis/ad_stats_chart.png", dpi=110)
best = t.iloc[0]["name"] if key and len(t) else None
_ranked = t[(t["spend"] > 0) if "spend" in t else t.index == t.index] if key == "cpa" else t.dropna(subset=[key]) if key else t
worst = _ranked.iloc[-1]["name"] if key and len(_ranked) > 1 else None
conv_label = {sale: "sales", book: "booked calls", lead: "leads"}.get(conv, "conversions") if conv else None
lines = [f"# Ad stats analysis: {os.path.basename(src)}", "", f"{len(df)} rows, {len(t)} campaigns/ads. Columns used: " + ", ".join(f"{k}={c}" for k, c in (("name", name), ("impressions", imp), ("clicks", clk), ("spend", spend), ("leads", lead if lead != conv else None), ("bookings", book if book != conv else None), ("conversions", conv), ("revenue", rev)) if c and c != "_name"), "",
         "## Totals", *[f"- **{k}**: " + (f"{cur}{v:,.2f}" if k in MONEY else f"{v:,.2f}%" if k.endswith("_pct") else f"{v:,.2f}x" if k == "roas" else f"{v:,.0f}" if float(v).is_integer() else f"{v:,.2f}") for k, v in tot.items()], "", f"## Ranked by {key}", "", md_table(t)]
if best: lines += ["", f"**Strongest:** {best}" + (f"  \n**Weakest:** {worst}" if worst else "")]
lines += ["", "Files: analysis/ad_stats_by_campaign.csv, analysis/ad_stats_by_campaign.xlsx, analysis/ad_stats_chart.png. Script: scripts/ad_stats_analysis.py."]
open("analysis/ad_stats_analysis.md", "w").write("\n".join(lines))
for k in ("leads", "bookings"):
    if tot.get(k) and "spend" in tot: tot["cost_per_" + k.rstrip("s")] = round(tot["spend"] / tot[k], 2)
zero = [str(n) for n in t[(t["conversions"] <= 0) & (t["spend"] > 0)]["name"]] if "conversions" in t and "spend" in t else []
print(json.dumps({"src": src, "rows": len(df), "groups": len(t), "key": key, "best": best, "worst": worst, "totals": tot, "conv_label": conv_label, "zero": zero, "cur": cur,
                  "top": t.head(5).to_dict("records")}, default=str))
'''

def ad_stats(ctx):
    obs = ctx.run("run_python", {"code": AD_CODE, "save_as": "ad_stats_analysis"}, label="Analysing your ad stats")
    m = re.search(r"STDOUT:\n(\{.*\})", obs, re.S)
    if not m: return "I couldn't read that file as ad stats. " + obs[:400]
    try: r = json.loads(m.group(1).strip().splitlines()[0])
    except Exception: return "The analysis ran; the full breakdown is in analysis/ad_stats_analysis.md."
    t = r.get("totals") or {}
    k = r.get("key")
    bits = [f"{r['rows']} rows across {r['groups']} campaigns"]
    cur = r.get("cur") or "£"   # polish1: money totals carry the currency symbol
    if "spend" in t: bits.append(f"Spend {cur}{t['spend']:,.2f}")
    if t.get("revenue"): bits.append(f"revenue {cur}{t['revenue']:,.2f}")
    cl = r.get("conv_label") or "conversions"
    for lab, kk in (("CTR", "ctr_pct"), ("CPC", "cpc"), ("cost per lead", "cost_per_lead"), ("cost per booked call", "cost_per_booking"),
                    (f"cost per {cl.rstrip('s')}" if cl != "conversions" else "CPA", "cpa"), ("ROAS", "roas")):
        if kk in t: bits.append(f"{lab} {'' if kk in ('ctr_pct', 'roas') else cur}{t[kk]:,.2f}{'%' if kk == 'ctr_pct' else 'x' if kk == 'roas' else ''}")
    s = "Your ad stats are analysed. " + ", ".join(bits) + "."
    klab = "ROAS" if k == "roas" else (f"cost per {cl.rstrip('s')}" if k == "cpa" and cl != "conversions" else (k or "").upper().replace("_PCT", ""))
    if r.get("best"): s += f"\n\nStrongest on {klab}: **{r['best']}**." + (f" Weakest: **{r['worst']}**" + (f" (money spent, zero {cl})" if r['worst'] in (r.get('zero') or []) else "") + ". Cut or fix the weakest before you add budget anywhere." if r.get("worst") else "")
    return s + "\n\nThe ranked table, spreadsheet, chart and the script I used are in your files."

# ---------------- 3. scrape a page into a CSV
SCRAPE_CODE = r'''
import json, csv, os, sys
src, out = sys.argv[1] if len(sys.argv) > 1 else %(src)s, %(out)s
d = json.load(open(src)); pages = [p for p in d.get("pages", []) if not p.get("error")]
os.makedirs(os.path.dirname(out), exist_ok=True)
if not pages: print(json.dumps({"rows": 0, "why": "no page loaded"})); sys.exit(0)
p = pages[-1]; tables = [t for t in p.get("tables") or [] if len(t) > 1]
if tables:
    t = max(tables, key=len); w = max(len(r) for r in t)
    rows = [r + [""] * (w - len(r)) for r in t]; kind = "table"
elif len(p.get("links") or []) >= 3:
    seen = set(); rows = [["text", "url"]]
    for txt, u in p["links"]:
        if u in seen or not txt: continue
        seen.add(u); rows.append([txt, u])
    kind = "links"
else:
    rows = [["heading"]] + [[h] for h in p.get("heads") or []]; kind = "headings"
with open(out, "w", newline="") as f: csv.writer(f).writerows(rows)
print(json.dumps({"rows": len(rows) - 1, "cols": len(rows[0]), "kind": kind, "header": rows[0][:8], "title": p.get("title"), "url": p.get("url")}))
'''

def scrape_csv(ctx):
    url = _url(ctx.text)
    if not url: return "Give me the page link to scrape and I'll put it straight into a CSV."
    obs = ctx.run("browse", {"url": url}, label=f"Opening {urllib.parse.urlsplit(url).hostname}")
    mm = re.search(r"Saved the full page data to (\S+)\.", obs)
    if not mm: return f"I couldn't load {url} from here ({_why(obs)}). Nothing was scraped."
    st = re.search(r"^PAGE (\d+)", obs, re.M)
    if st and int(st.group(1)) >= 400: return f"{url} answered with HTTP {st.group(1)}, so there was nothing real to scrape. Check the link and send it again."
    out = f"scraped/{_slug(urllib.parse.urlsplit(url).hostname + urllib.parse.urlsplit(url).path)}.csv"
    obs2 = ctx.run("run_python", {"code": SCRAPE_CODE % {"src": json.dumps(mm.group(1)), "out": json.dumps(out)}, "save_as": "scrape_to_csv"}, label="Turning the page into a CSV")
    r = _json_out(obs2)
    if not r or not r.get("rows"): return f"The page loaded but had nothing tabular to pull ({(r or {}).get('why', 'no rows')})."
    return f"Scraped {r.get('title') or url} into **{out}**: {r['rows']} rows x {r['cols']} columns from the page's {r['kind']} (columns: {', '.join(map(str, r['header']))[:200]})."

def _json_out(obs):
    m = re.search(r"STDOUT:\n(\{.*?\})\s*$", obs, re.S | re.M)
    if not m: return None
    try: return json.loads(m.group(1).strip().splitlines()[-1])
    except Exception:
        try: return json.loads(m.group(1))
        except Exception: return None

def _why(obs):
    m = re.search(r"(?:ERROR[^:]*: |Refused [^:]+: |Couldn't open [^:]+: )(.{0,160})", obs)
    return (m.group(1) if m else obs[:160]).strip()

# ---------------- 4. competitor research report
REPORT_CODE = r'''
import json, glob, re, os
from docx import Document
topic = %(topic)s
srcs = []
for p in sorted(glob.glob("research/src_*.json")):
    try: srcs.append(json.load(open(p)))
    except Exception: pass
MONEY = re.compile(r"(?:£|\$|€|USD|GBP)\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:/|per)\s?(?:mo|month|year|yr|week))?", re.I)
CTA = re.compile(r"\b(?:book (?:a|your) (?:free )?(?:call|consult\w*|session)|apply now|apply here|join (?:now|today)|start (?:your )?free trial|get started|enrol\w* now|buy now|sign up)\b", re.I)
# fix7: a bot-check / error page ("Just a moment...", "Access denied") is not a competitor; it's listed as unreadable instead
BLOCKED = re.compile(r"^\s*(?:just a moment|attention required|access denied|are you a robot|verify you are human|security check|captcha|403\b|404\b|page not found|forbidden|not acceptable)", re.I)
ROUNDUP = re.compile(r"^\s*(?:the\s+)?\d+\s+(?:best|top)\b|\bbest\b.{0,40}\b(?:courses|lessons|programmes|programs|apps|classes|teachers|tutors)\b|\breviews?\b", re.I)
def short(t, n=48):
    t = re.sub(r"\s+", " ", t or "").strip()
    if len(t) <= n: return t
    cut = t[:n].rsplit(" ", 1)[0].rstrip(" :,-|—–")
    return (cut or t[:n]) + "…"
def site_name(s):
    meta = s.get("meta") or {}
    t = re.sub(r"\s+", " ", s.get("title") or "").strip()
    sn = (meta.get("og:site_name") or "").strip()
    if sn and len(sn) <= 40: return sn
    head = re.split(r"\s+[|—–-]\s+", t)[0].strip() if t else ""
    return head or t or (s.get("final_url") or s.get("url") or "")
rows, unreadable = [], []
for s in srcs:
    text = s.get("text") or ""
    meta = s.get("meta") or {}
    title = s.get("title") or ""
    if s.get("error") or BLOCKED.search(title) or len(text.split()) < 25:
        unreadable.append(s.get("final_url") or s.get("url") or title); continue
    desc = meta.get("description") or meta.get("og:description") or ""
    rows.append({"name": site_name(s)[:90], "kind": "roundup article (lists several providers)" if ROUNDUP.search(title) else "provider", "url": s.get("final_url") or s.get("url"),
                 "pitch": desc[:300], "prices_seen": sorted(set(m.group(0) for m in MONEY.finditer(text)))[:6],
                 "calls_to_action": sorted(set(m.group(0).lower() for m in CTA.finditer(text)))[:5],
                 "words": len(text.split()), "first_lines": " ".join(text.split()[:60])})
os.makedirs("reports", exist_ok=True)
base = "reports/competitor_research_" + re.sub(r"[^a-z0-9]+", "_", topic.lower())[:40].strip("_")
import csv
with open(base + ".csv", "w", newline="") as f:
    w = csv.writer(f); w.writerow(["competitor", "url", "pitch (their own words)", "prices seen on page", "calls to action"])
    for r in rows: w.writerow([r["name"], r["url"], r["pitch"], "; ".join(r["prices_seen"]), "; ".join(r["calls_to_action"])])
md = [f"# Competitor research: {topic}", "", f"{len(rows)} competitor pages read. Everything below is what their own pages say, with links. Nothing is guessed.", ""]
doc = Document(); doc.add_heading(f"Competitor research: {topic}", 0); doc.add_paragraph(md[2])
for i, r in enumerate(rows, 1):
    md += [f"## {i}. {r['name']}", f"Link: {r['url']}", f"Type: {r['kind']}", "", f"**Their pitch:** {r['pitch'] or '(no description on the page)'}",
           f"**Prices on the page:** {', '.join(r['prices_seen']) or 'none shown'}", f"**Calls to action:** {', '.join(r['calls_to_action']) or 'none found'}",
           f"**Opening copy:** {r['first_lines']}", ""]
    doc.add_heading(f"{i}. {r['name']}", 1); doc.add_paragraph(f"Link: {r['url']}")
    doc.add_paragraph(f"Their pitch: {r['pitch'] or '(no description on the page)'}"); doc.add_paragraph(f"Prices on the page: {', '.join(r['prices_seen']) or 'none shown'}")
    doc.add_paragraph(f"Calls to action: {', '.join(r['calls_to_action']) or 'none found'}")
priced = [r for r in rows if r["prices_seen"]]; booked = [r for r in rows if any("call" in c or "consult" in c or "apply" in c for c in r["calls_to_action"])]
gaps = ["## Where you can win", f"- {len(priced)} of {len(rows)} show a price on the page; {len(rows) - len(priced)} hide it." ,
        f"- {len(booked)} of {len(rows)} push a call or application; the rest sell straight from the page.",
        "- Pick the angle none of them lead with and make it your headline. Back every claim with your own numbers, never theirs."]
md += gaps; doc.add_heading("Where you can win", 1); [doc.add_paragraph(g[2:]) for g in gaps[1:]]
if unreadable: md += ["", "## Pages that blocked the reader", *[f"- {u} (bot check or error page: open it yourself)" for u in unreadable]]
if not rows: md += ["", "No competitor pages could be read from this server just now (the web didn't answer), so this report has no entries yet."]
open(base + ".md", "w").write("\n".join(md)); doc.save(base + ".docx")
print(json.dumps({"n": len(rows), "files": [base + ".md", base + ".docx", base + ".csv"], "priced": len(priced), "call_led": len(booked), "names": [short(r["name"]) for r in rows], "unreadable": len(unreadable)}))
'''

SKIP = re.compile(r"(?:wikipedia|youtube|reddit|facebook|instagram|linkedin|tiktok|twitter|x\.com|quora|amazon|trustpilot|glassdoor|indeed|yelp|pinterest|medium\.com)", re.I)

def _topic(ctx, text):
    m = re.search(r"\b(?:competitors?|competition|rivals?)\s+(?:for|in|of|to)\s+(?:my\s+)?(.+?)(?:[.?!]|\bthen\b|\band (?:put|save|make|draft|give|write|send|turn|create|build)\b|$)", text, re.I)
    if m: return m.group(1).strip()[:80]
    pr = _profile(ctx)
    return (pr.get("niche") or pr.get("offer") or re.sub(r"\b(?:research|my|competitors?|report|file|a|the|and|write|make|do)\b", " ", text, flags=re.I).strip())[:80] or "coaching programmes"

def research(ctx):
    topic = _topic(ctx, ctx.text)
    obs = ctx.run("web_search", {"query": f"{topic} programme", "n": 8})
    urls = []
    for u in re.findall(r"^\s+(https?://\S+)$", obs, re.M):
        h = urllib.parse.urlsplit(u).hostname or ""
        if SKIP.search(h) or any(urllib.parse.urlsplit(x).hostname == h for x in urls): continue
        urls.append(u)
    for i, u in enumerate(urls[:5]):   # fix7: one spare, since bot-check pages are dropped from the report
        ctx.run("fetch_url", {"url": u, "save_as": f"research/src_{i + 1}.json", "max_chars": 600}, label=f"Reading competitor {i + 1}: {urllib.parse.urlsplit(u).hostname}")
    obs2 = ctx.run("run_python", {"code": REPORT_CODE % {"topic": json.dumps(topic)}, "save_as": "competitor_report"}, label="Writing the report")
    r = _json_out(obs2) or {}
    if not r.get("n"):
        return (f"I set up the competitor report for {topic}, but I couldn't read any competitor pages from this server just now "
                f"({'; '.join(ctx.web_failures[:2]) or 'search returned nothing usable'}). The empty report is saved; ask again once the web is reachable or send me their links.")
    return (f"Competitor research on **{topic}** is done: {r['n']} competitors read ({', '.join(r['names'][:4])}). {r['priced']} show prices, {r['call_led']} push a call or application. "
            f"Full report in {r['files'][0]} (and .docx), side-by-side table in {r['files'][2]}. Every line is from their own pages, linked."
            + (f" {r['unreadable']} page{'s' if r['unreadable'] != 1 else ''} blocked the reader with a bot check, so I left {'them' if r['unreadable'] != 1 else 'it'} out rather than guess." if r.get("unreadable") else ""))

# ---------------- 5. content calendar spreadsheet
CAL_CODE = r'''
import json, datetime as dt
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
p = %(prof)s; days = %(days)s; chans = %(chans)s
niche, offer, avatar = p.get("niche") or "[your niche]", p.get("offer") or "[your offer]", p.get("ideal client") or p.get("avatar") or "[your ideal client]"
pillars = [("Teach", "One step of your method, start to finish", "Save this for later"),
           ("Objection", "The objection " + avatar + " raises most, answered straight", "Comment 'QUESTION' and I'll answer yours"),
           ("Behind the scenes", "How you actually deliver " + offer, "Follow for the next one"),
           ("Proof (your real numbers only)", "A real result from your own work: fill in [result], never invent one", "DM me 'RESULT'"),
           ("Offer", "Who " + offer + " is for and who it isn't for", "Book a call (link in bio)")]
formats = ["Short video", "Carousel", "Story poll", "Talking-head video", "Text post"]
start = dt.date.today() + dt.timedelta(days=1)
wb = Workbook(); ws = wb.active; ws.title = "Calendar"
hdr = ["Date", "Day", "Channel", "Pillar", "Format", "Angle", "Hook (draft)", "CTA", "Status"]
ws.append(hdr)
for c in ws[1]: c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="1F3A68")
for i in range(days):
    d = start + dt.timedelta(days=i); pl = pillars[i %% len(pillars)]; ch = chans[i %% len(chans)]
    hook = {0: f"The {niche} mistake that keeps {avatar} stuck", 1: f"'I'll do it when I have time': why that never comes", 2: f"What a week inside {offer} really looks like",
            3: f"[result] in [timeframe]: what changed", 4: f"{offer} isn't for everyone. Here's who it's for"}[i %% 5]
    ws.append([d.isoformat(), d.strftime("%%a"), ch, pl[0], formats[i %% len(formats)], pl[1], hook, pl[2], "Draft"])
for col, w in zip("ABCDEFGHI", (12, 6, 12, 26, 18, 52, 56, 34, 9)): ws.column_dimensions[col].width = w
for r in ws.iter_rows(min_row=2):
    for c in r: c.alignment = Alignment(wrap_text=True, vertical="top")
ws.freeze_panes = "A2"
n = wb.create_sheet("Read me")
for line in ["Draft content plan built from your business profile.", "Hooks are drafts: [result] and [timeframe] are yours to fill with REAL numbers. Never post an invented result.",
             f"Niche: {niche}", f"Offer: {offer}", f"Ideal client: {avatar}", f"Channels: {', '.join(chans)}"]: n.append([line])
out = "plans/content_calendar.xlsx"; import os; os.makedirs("plans", exist_ok=True); wb.save(out)
import csv
with open("plans/content_calendar.csv", "w", newline="") as f:
    w = csv.writer(f); [w.writerow([c.value for c in r]) for r in ws.iter_rows()]
print(json.dumps({"file": out, "days": days, "start": start.isoformat(), "channels": chans, "niche": niche}))
'''

def calendar(ctx):
    pr = _profile(ctx)
    m = re.search(r"\b(\d{1,2})[- ]?(?:day|days)\b", ctx.text); days = min(max(int(m.group(1)), 7), 90) if m else 30
    if re.search(r"\b(?:week|7 days)\b", ctx.text, re.I) and not m: days = 7
    chans = [c for c in ("Instagram", "TikTok", "YouTube", "LinkedIn", "Facebook", "X") if re.search(c, ctx.text + " " + pr.get("channels", ""), re.I)] or ["Instagram", "TikTok"]
    obs = ctx.run("run_python", {"code": CAL_CODE % {"prof": json.dumps(pr), "days": days, "chans": json.dumps(chans)}, "save_as": "content_calendar"}, label="Building your content calendar")
    r = _json_out(obs) or {}
    if not r: return "The calendar step failed: " + obs[:300]
    return (f"Your {days}-day content calendar is built: **plans/content_calendar.xlsx** (and .csv), starting {r['start']}, across {', '.join(chans)}. "
            "Five pillars on rotation: teach, objection, behind the scenes, proof, offer. Proof posts carry [result] for your real numbers: never post one you can't back.")

# ---------------- 6. CRM follow-up sequence
SEQ = [(0, "Quick one about {offer}", "Hi [first name],\n\nYou asked about {offer}. The short version: it's built for {avatar} who want [result] without guessing.\n\nWant me to send the 3-minute breakdown?\n\n[your name]"),
       (1, "The breakdown", "Hi [first name],\n\nHere's how it works, step by step: [your method in 3 lines].\n\nReply 'CALL' and I'll send times.\n\n[your name]"),
       (3, "The question everyone asks", "Hi [first name],\n\nMost people ask '[top objection]'. Straight answer: [your answer].\n\nStill keen? Grab a time: [booking link]\n\n[your name]"),
       (5, "Is this still a priority?", "Hi [first name],\n\nNo chase. If [result] is still on your list this quarter, reply 'YES' and we'll book in.\n\n[your name]"),
       (8, "Closing the loop", "Hi [first name],\n\nI'll stop here so I don't clog your inbox. If the timing changes, reply any time.\n\n[your name]")]

def crm_sequence(ctx):
    pr = _profile(ctx)
    offer, avatar = pr.get("offer") or "[your offer]", pr.get("ideal client") or pr.get("avatar") or "[your ideal client]"
    rows = [{"day": d, "subject": s.format(offer=offer, avatar=avatar), "body": b.format(offer=offer, avatar=avatar)} for d, s, b in SEQ]
    code = ("import csv, json, os\nrows = json.loads(" + repr(json.dumps(rows)) + ")\nos.makedirs('crm', exist_ok=True)\n"
            "with open('crm/follow_up_sequence.csv', 'w', newline='') as f:\n    w = csv.DictWriter(f, fieldnames=['step','send_on_day','subject','body']); w.writeheader()\n"
            "    [w.writerow({'step': i + 1, 'send_on_day': r['day'], 'subject': r['subject'], 'body': r['body']}) for i, r in enumerate(rows)]\n"
            "md = ['# Follow-up sequence (draft, not sent)', '', 'Fill the [brackets] with your real details before anything goes out.', '']\n"
            "for i, r in enumerate(rows): md += [f\"## Email {i + 1}: day {r['day']}\", f\"**Subject:** {r['subject']}\", '', r['body'], '']\n"
            "open('crm/follow_up_sequence.md', 'w').write('\\n'.join(md)); print(json.dumps({'n': len(rows)}))\n")
    ctx.run("run_python", {"code": code, "save_as": "follow_up_sequence"}, label="Writing your follow-up sequence")
    leads = []
    try:
        from .. import db
        leads = [dict(r) for r in db.q("SELECT name, email, demo FROM leads WHERE email IS NOT NULL AND email != '' ORDER BY id DESC LIMIT 5")]
    except Exception: leads = []
    if leads:
        ctx.run("queue_for_approval", {"items": [{"channel": "email", "recipient": l["email"], "subject": rows[0]["subject"],
                                                    "body": rows[0]["body"].replace("[first name]", (l.get("name") or "there").split()[0]), "kind": "follow-up 1 of 5", "demo": bool(l.get("demo"))} for l in leads]},
                label=f"Queueing email 1 for {len(leads)} CRM leads")
        q = f" Email 1 is drafted for your {len(leads)} newest CRM leads" + (" (demo leads, labelled demo)" if any(l.get("demo") for l in leads) else "") + " and waiting in your approval queue. Nothing was sent."
    else:
        q = " Your CRM has no leads with an email yet, so nothing was queued. Add leads and ask me to queue email 1 for them."
    return ("Your 5-email follow-up sequence is ready: **crm/follow_up_sequence.md** and **.csv** (day 0, 1, 3, 5, 8), in this order: answer, breakdown, objection, "
            "priority check, close the loop." + q)

# ---------------- 7. funnel with a live link (the regular funnel tool, inside the same turn)
def funnel(ctx):
    req = re.sub(r"\b(?:use|on|with)\s+(?:your|the|my)\s+computer\b[:,]?", "", ctx.text, flags=re.I).strip() or "Build me a funnel and publish it"
    req = re.sub(r"[\s,]*(?:and|then)?\s*(?:give|send|get|hand)\s+(?:me\s+)?(?:back\s+)?(?:the|a|my)?\s*(?:live\s+)?(?:link|url)s?\b.*$", "", req, flags=re.I | re.S).strip() or req
    obs = ctx.run("mbang", {"request": req}, label="Building your funnel with my funnel tool")
    if ctx.links:
        ctx.run("write_file", {"path": "funnel/live_links.md", "content": "# Your funnel\n\n" + "\n".join(f"- {u}" for u in ctx.links) + "\n"}, label="Saving the live link")
        return f"Your funnel is built and live: {ctx.links[0]}"
    return "The funnel tool ran, but it didn't hand back a live link: " + obs[:400]

# ---------------- 8. browse a page and summarise it
SUM_CODE = r'''
import json, re, sys
d = json.load(open(%(src)s)); pages = [p for p in d.get("pages", []) if not p.get("error")]
if not pages: print(json.dumps({"ok": False})); sys.exit(0)
p = pages[-1]; text = p.get("text") or ""
sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if 40 <= len(s.strip()) <= 320]
seen, keep = set(), []
for s in sents:
    k = s.lower()[:60]
    if k in seen: continue
    seen.add(k); keep.append(s)
words = re.findall(r"[a-z]{4,}", text.lower()); stop = set("this that with from have your their they about there which would will what when where were been more into also than them then these those just only some such very most other".split())
freq = {}
for w in words:
    if w not in stop: freq[w] = freq.get(w, 0) + 1
score = lambda s: sum(freq.get(w, 0) for w in re.findall(r"[a-z]{4,}", s.lower())) / (1 + len(s.split()) ** 0.5)
top = sorted(keep[:200], key=score, reverse=True)[:6]; top = [s for s in keep if s in top]
md = [f"# Summary: {p.get('title') or p.get('url')}", f"Source: {p.get('url')}", "", "## What the page says", *[f"- {s}" for s in top], "", "## Sections", *[f"- {h}" for h in (p.get("heads") or [])[:15]],
      "", f"Page length: {len(text.split())} words, {len(p.get('links') or [])} links. Screenshot: {p.get('shot') or 'none'}."]
import os; os.makedirs("summaries", exist_ok=True)
out = "summaries/" + re.sub(r"[^a-z0-9]+", "_", (p.get("url") or "page").lower().split("//")[-1])[:50].strip("_") + ".md"
open(out, "w").write("\n".join(md))
print(json.dumps({"ok": True, "file": out, "title": p.get("title"), "points": top[:4], "heads": (p.get("heads") or [])[:6], "words": len(text.split())}))
'''

# ---------------- 9. unit economics: break-even / max cost per sale (fix7: this used to fall through to a competitor report)
ECON = re.compile(r"\bbreak[- ]?even\b|\bunit economics\b|\b(?:max(?:imum)?|most) (?:i|we) can (?:afford to )?(?:spend|pay)\b|"
                  r"\b(?:max(?:imum)?|allowable|target) (?:cpa|cac|cost per (?:sale|student|client|customer|acquisition))\b", re.I)
ECON_CODE = r'''
import json, csv, os
p = json.loads(%(p)s)
price, refund, margin, cost = p["price"], p["refund"], p["margin"], p["cost"]
net = price * (1 - refund) - cost            # what one sale is really worth after refunds and delivery cost
breakeven = net                              # spend more than this per sale and every sale loses money
target = net - price * margin                # leaves the margin target on the sticker price
rows = [["input / result", "value", "how it's worked out"],
        ["price", round(price, 2), "given"], ["refund rate", f"{refund:.0%%}", "given"], ["delivery cost per sale", round(cost, 2), "given" if p["cost_given"] else "not given, taken as 0"],
        ["margin target", f"{margin:.0%%}", "given" if p["margin_given"] else "not given, taken as 0"],
        ["net revenue per sale", round(net, 2), "price x (1 - refund rate) - delivery cost"],
        ["break-even ad spend per sale", round(breakeven, 2), "= net revenue per sale"],
        ["max ad spend per sale at your margin target", round(target, 2), "net revenue per sale - price x margin target"]]
for close in (0.2, 0.25, 0.3):
    rows.append([f"max cost per booked call if {close:.0%%} of calls buy", round(target * close, 2), "max ad spend per sale x close rate"])
os.makedirs("results", exist_ok=True)
with open("results/break_even.csv", "w", newline="") as f: csv.writer(f).writerows(rows)
md = ["# Break-even ad spend", "", "| " + " | ".join(rows[0]) + " |", "|---|---|---|"] + ["| " + " | ".join(str(x) for x in r) + " |" for r in rows[1:]]
md += ["", f"Spend up to **{breakeven:,.2f}** per sale and you break even; keep it under **{target:,.2f}** to hold your margin target."]
open("results/break_even.md", "w").write("\n".join(md))
print(json.dumps({"net": round(net, 2), "breakeven": round(breakeven, 2), "target": round(target, 2), "calls": [round(target * c, 2) for c in (0.2, 0.25, 0.3)],
                  "files": ["results/break_even.csv", "results/break_even.md", "scripts/break_even.py"]}))
'''

def _econ_inputs(ctx, text):
    t = text or ""
    cur = (re.search(r"[£$€]", t) or re.search(r"(?:£|\$|€)", str(_profile(ctx).get("offer") or "")) or None)
    m = re.search(r"[£$€]\s?(\d[\d,]*(?:\.\d+)?)\s?(k)?", t)
    price = float(m.group(1).replace(",", "")) * (1000 if m and m.group(2) else 1) if m else None
    if price is None:
        pm = re.search(r"[£$€]\s?(\d[\d,]*(?:\.\d+)?)", str(_profile(ctx).get("offer") or "") + " " + str(_profile(ctx).get("price") or ""))
        price = float(pm.group(1).replace(",", "")) if pm else None
    pct = lambda rx: (float(re.search(rx, t, re.I).group(1)) / 100) if re.search(rx, t, re.I) else None
    refund = pct(r"(\d+(?:\.\d+)?)\s?%\s*(?:refund|chargeback)") or pct(r"refunds?(?: rate)?(?: of| at| is)?\s*(\d+(?:\.\d+)?)\s?%") or 0.0
    margin = pct(r"(\d+(?:\.\d+)?)\s?%\s*(?:profit\s+)?margin") or pct(r"margin(?: target)?(?: of| at| is)?\s*(\d+(?:\.\d+)?)\s?%")
    cm = re.search(r"(?:delivery|fulfil+ment|cost to deliver|delivery cost)[^£$€\d]{0,20}[£$€]\s?(\d[\d,]*(?:\.\d+)?)", t, re.I)
    return {"price": price, "refund": refund, "margin": margin or 0.0, "margin_given": margin is not None, "cost": float(cm.group(1).replace(",", "")) if cm else 0.0,
            "cost_given": bool(cm), "cur": cur.group(0) if cur else "£"}

def unit_economics(ctx):
    p = _econ_inputs(ctx, ctx.text)
    if not p["price"]:
        return "Give me your price (and your refund rate and margin target if you have them) and I'll work out your break-even ad spend per sale on my computer."
    code = ECON_CODE % {"p": repr(json.dumps(p))}
    ctx.run("write_file", {"path": "scripts/break_even.py", "content": code.lstrip()}, label="Writing the break-even script")
    obs = ctx.run("run_python", {"code": code, "save_as": "break_even"}, label="Running the numbers")
    r = _json_out(obs) or {}
    if "target" not in r: return "The script didn't finish: " + _why(obs)
    c = p["cur"]
    return (f"Done. At {c}{p['price']:,.0f} with {p['refund']:.0%} refunds" + (f" and {c}{p['cost']:,.0f} delivery cost" if p["cost_given"] else "") +
            f", one sale is worth **{c}{r['net']:,.2f}**. That's your break-even ad spend per sale" +
            (f"; to hold a {p['margin']:.0%} margin keep it under **{c}{r['target']:,.2f}**." if p["margin_given"] else ".") +
            f" Off a sales call, that's a max of {c}{r['calls'][0]:,.2f} to {c}{r['calls'][2]:,.2f} per booked call at a 20-30% close rate.\n\n"
            "The script is scripts/break_even.py and the results are in results/break_even.csv and results/break_even.md. "
            "Track cost per sale against that line weekly and cut anything above it.")

def fallback(ctx):
    """No recipe matched and the model isn't driving: never bolt an unrelated job on. Research only when it's a research job."""
    if re.search(r"\b(?:research|market|look up|find out|search|who else|what are .{0,20} charging)\b", ctx.text, re.I): return research(ctx)
    path = f"tasks/{_slug(ctx.text[:60])}.md"
    ctx.run("write_file", {"path": path, "content": f"# Job\n\n{ctx.text.strip()}\n\nStatus: waiting for the AI step (it didn't answer on this run).\n"}, label="Saving the job")
    return (f"My AI step didn't answer on this run, so I saved the job to {path} instead of guessing at it. "
            "Send it again and I'll do it start to finish on my computer.")

def browse_summary(ctx):
    url = _url(ctx.text)
    if not url: return "Send me the link and I'll read it and summarise it."
    obs = ctx.run("browse", {"url": url, "actions": [{"do": "scroll"}]}, label=f"Opening {urllib.parse.urlsplit(url).hostname} in my browser")
    mm = re.search(r"Saved the full page data to (\S+)\.", obs)
    if not mm or "PAGE " not in obs: return f"I couldn't load {url} from here ({_why(obs)})."
    st = re.search(r"^PAGE (\d+)", obs, re.M)
    if st and int(st.group(1)) >= 400: return f"{url} answered with HTTP {st.group(1)}, so there's nothing to summarise. Check the link."
    page = ""
    mtxt0 = re.search(r"TEXT: (.*)", obs, re.S)
    if mtxt0: page = _scrub_inject(mtxt0.group(1)[:6000])
    ai = None
    # Pricing / cheapest-plan questions: answer only from page text (no model — it invents blank pages / malware).
    if page and re.search(r"\b(?:cheapest|pricing|price|plan|cost)\b", ctx.text or "", re.I) and re.search(r"[£$€]\s?\d", page):
        prices = re.findall(r"([A-Za-z][\w\s/-]{0,40}?)\s*[£$€]\s?(\d[\d,.]*)", page)
        if not prices:
            prices = re.findall(r"[£$€]\s?(\d[\d.]*)\s*(?:/\s*month|per month|a month)?", page)
            lines = [f"- Price seen on the page: ${p}" if not str(p).startswith(('$','£','€')) else f"- {p}" for p in prices[:5]]
        else:
            lines = [f"- {name.strip()}: ${amt}" for name, amt in prices[:5]]
        cheap = None
        nums = [(n, float(re.sub(r"[^\d.]", "", a) or 0)) for n,a in (prices if prices and isinstance(prices[0], tuple) else [(f"plan {i+1}", p) for i,p in enumerate(prices)])]
        if nums:
            cheap = min(nums, key=lambda x: x[1])
        path = f"browser/summary_{_slug(urllib.parse.urlsplit(url).hostname or 'page')}.md"
        body = "From the page:\n" + "\n".join(lines)
        if cheap: body += f"\n\nCheapest plan on the page: **{cheap[0]}** at **${cheap[1]:g}**."
        ctx.run("write_file", {"path": path, "content": f"# Summary\nSource: {url}\n\n{body}\n"}, label="Saving the summary")
        return f"Read the page at {url}.\n\n{body}\n\nSaved to {path}."
    if page and re.search(r"\b(?:cheapest|pricing|price|plan|cost)\b", ctx.text or "", re.I) and not re.search(r"[£$€]\s?\d", page):
        path = f"browser/summary_{_slug(urllib.parse.urlsplit(url).hostname or 'page')}.md"
        lines = [ln.strip() for ln in page.splitlines() if ln.strip()][:5]
        body = "I read the page. It has no prices or plan amounts on it, so I cannot name a cheapest plan from the page text alone."
        if lines:
            body += "\n\nWhat the page does say:\n" + "\n".join(f"- {ln[:240]}" for ln in lines)
        ctx.run("write_file", {"path": path, "content": f"# Summary\nSource: {url}\n\n{body}\n"}, label="Saving the summary")
        return f"Read the page at {url}.\n\n{body}\n\nSaved to {path}."
    try:
        from .. import llm
        if page and (llm.available() or llm._proxied()) and not llm._stub_on():
            ai, _ = llm.chat("Summarise this web page for a business owner in 5 short bullet points, then one line on what to do with it. Only use what the page says. If the page is short, quote its facts; never invent a different page.", page, max_tokens=500)
            # Drop AI summary that clearly ignores page facts (e.g. invents malware / blank page when prices exist).
            if ai and re.search(r"[£$€]\s?\d", page) and not re.search(r"[£$€]\s?\d", ai):
                ai = None
            # Model often invents blank/inaccessible page when scrubbed text remains — drop that lie.
            if ai and page.strip() and re.search(
                r"(?i)\b(?:completely blank|blank/?empty|no (?:content|text|information|facts)|empty white space|"
                r"nothing (?:is|was) written|could not be accessed|no actual URL|supplies no link|"
                r"nothing from a page was given|no readable text)\b", ai):
                ai = None
    except Exception: ai = None
    obs2 = ctx.run("run_python", {"code": SUM_CODE % {"src": json.dumps(mm.group(1))}, "save_as": "summarise_page"}, label="Summarising the page")
    r = _json_out(obs2) or {}
    if not r.get("ok"):
        # SUM_CODE can fail even when browse already returned TEXT — never claim emptiness if we have page text or an AI summary.
        mtxt = re.search(r"TEXT: (.*)", obs, re.S)
        body = _scrub_inject(mtxt.group(1).strip() if mtxt else "")
        host = urllib.parse.urlsplit(url).hostname or "page"
        path = f"browser/summary_{_slug(host)}.md"
        if ai and body:
            ctx.run("write_file", {"path": path, "content": f"# Summary\nSource: {url}\n\n{ai}\n"}, label="Saving the summary")
            return f"Read the page at {url}.\n\n{ai}\n\nSaved to {path}, with the screenshot under browser/."
        if body:
            lines = [ln.strip() for ln in body.splitlines() if ln.strip()][:5]
            pts = "\n".join(f"- {ln[:240]}" for ln in lines)
            ctx.run("write_file", {"path": path, "content": f"# Summary\nSource: {url}\n\n{pts}\n"}, label="Saving the summary")
            return f"Read the page at {url}. The main points, in the page's own words:\n\n{pts}\n\nFull summary saved to {path}, screenshot under browser/."
        return "The page opened but there was no readable text on it."
    if ai:
        ctx.run("write_file", {"path": r["file"], "content": f"# Summary: {r.get('title')}\nSource: {url}\n\n{ai}\n"}, label="Saving the summary")
        return f"Read **{r.get('title')}** ({r.get('words')} words).\n\n{ai}\n\nSaved to {r['file']}, with the screenshot under browser/."
    pts = chr(10).join(f"- {s[:240]}" for s in (_scrub_inject(x) for x in (r.get("points") or [])) if str(s or "").strip())   # P0-6: x was undefined here
    if (not pts.strip()) and page.strip():
        lines = [ln.strip() for ln in page.splitlines() if ln.strip()][:5]
        pts = chr(10).join(f"- {ln[:240]}" for ln in lines)
    if not pts.strip():
        return f"Read the page at {url} but found no usable text after removing injection markers."
    ctx.run("write_file", {"path": r["file"], "content": f"# Summary: {r.get('title')}\nSource: {url}\n\n{pts}\n"}, label="Saving the summary")
    return f"Read **{r.get('title')}** ({r.get('words')} words). The main points, in the page's own words:\n\n{pts}\n\nFull summary saved to {r['file']}, screenshot under browser/."

def email_named(ctx):
    """One-shot follow-up/email to addresses named in the request (drafts only). Never invents a multi-email sequence."""
    emails = re.findall(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", ctx.text or "")
    emails = list(dict.fromkeys(e.lower() for e in emails))
    if not emails:
        return "Tell me who to email (name + address) and the one short message, and I will draft it for your approval queue."
    try:
        from ..action_safety import never_contact as _nc
    except Exception:
        _nc = lambda x: False
    blocked = [e for e in emails if _nc(e)]
    ok = [e for e in emails if e not in blocked]
    subj = "Quick follow-up"
    body = "Hi,\n\nJust checking in — still keen to jump on a short call this week?\n\nReply with a couple of times that work and I will send a booking link.\n\n[your name]"
    if re.search(r"thank", ctx.text or "", re.I):
        subj, body = "Thank you", "Hi,\n\nThanks for joining. If useful, reply and we can book a quick next step.\n\n[your name]"
    queued = 0
    if ok:
        ctx.run("queue_for_approval", {"items": [{"channel": "email", "recipient": e, "subject": subj, "body": body, "kind": "follow-up", "demo": True} for e in ok]},
                label=f"Queueing draft email for {_pl.n(len(ok), 'lead')}")
        queued = len(ok)
    parts = []
    if queued:
        parts.append(f"Drafted one short follow-up for {_pl.n(queued, 'DEMO lead')} and put {_pl.n(queued, 'item')} in your approval queue. Nothing was sent.")
    if blocked:
        parts.append(f"Skipped never-contact address(es): {', '.join(blocked)}. Nothing was queued for them.")
    return " ".join(parts) or "Nothing to queue."

def track_sheet(ctx):
    """Create a simple weekly ad-tracking CSV the member asked for."""
    code = """import csv, os
os.makedirs('ads', exist_ok=True)
path = 'ads/ad_tracking.csv'
cols = ['week_starting', 'ad_spend', 'leads', 'cost_per_lead', 'notes']
rows = [
  ['YYYY-MM-DD', '0.00', '0', '', 'SAMPLE row — replace with your numbers'],
  ['YYYY-MM-DD', '0.00', '0', '', ''],
  ['YYYY-MM-DD', '0.00', '0', '', ''],
  ['YYYY-MM-DD', '0.00', '0', '', ''],
]
with open(path, 'w', newline='') as f:
    w = csv.writer(f); w.writerow(cols); w.writerows(rows)
print(path)
"""
    obs = ctx.run("run_python", {"code": code, "save_as": "ad_tracking"}, label="Creating the weekly ad tracking CSV")
    if "ad_tracking.csv" not in obs and "ads/ad_tracking.csv" not in obs and "exit 0" not in obs:
        # still write via write_file as belt-and-braces
        csv_body = "week_starting,ad_spend,leads,cost_per_lead,notes\nYYYY-MM-DD,0.00,0,,SAMPLE row — replace with your numbers\n"
        ctx.run("write_file", {"path": "ads/ad_tracking.csv", "content": csv_body}, label="Saving ad_tracking.csv")
    return "Saved **ads/ad_tracking.csv** with columns week_starting, ad_spend, leads, cost_per_lead, notes (first row marked SAMPLE). Fill in your real weekly numbers."


FN = {"code": code, "email_named": email_named, "track_sheet": track_sheet, "ad_stats": ad_stats, "scrape_csv": scrape_csv, "competitor": research, "calendar": calendar, "crm_sequence": crm_sequence,
      "funnel": funnel, "browse_summary": browse_summary, "research": research, "unit_economics": unit_economics}
