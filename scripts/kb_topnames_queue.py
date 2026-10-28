"""Build the transcription queue for the top-names layer (27 Oct) from FREE public podcast RSS feeds (show's own feed/enclosure).
No paid content, no YouTube, no bot-check routes. Output: data/topnames/queue.json (priority order, round-robin across people).
Usage: .venv/bin/python scripts/kb_topnames_queue.py --feeds /workspace/topnames_feeds"""
import argparse, json, re, hashlib
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent

# feed key -> (corpus, author, show, keyword regex for relevance, max episodes, max minutes per episode)
PLAN = {
    "belfort_sales_school": ("ref_sales_line", "Jordan Belfort", "Sales School with Jordan Belfort",
        r"straight line|tonal|loop|objection|certain|script|clos|rapport|qualif|prospect|second|two.call|referral|listen|pitch|gatekeeper|buyer|sales|threshold|syntax|anchor|funnel|lead|language|body|presentation|persuasi|voicemail|waterline|negotiat|text|influence|first impression|standards|belief|state",
        260, 40),
    "belfort_wolfs_den": ("ref_sales_line", "Jordan Belfort", "The Wolf's Den",
        r"voss|negotiat|charisma|closer|brunson|tai lopez|serhant|marketing|advertising|storytelling|sales",
        8, 75),
    "gadzhi": ("ref_agency", "Iman Gadzhi", "Iman Gadzhi (podcast feed)",
        r"smma|agency|client|outreach|offer|proposal|sales|prospect|onboard|retention|objection|cold|close|services|industr|online biz|business model|\$10,000|10k",
        28, 90),
    "tai": ("ref_scale", "Tai Lopez", "The Tai Lopez Show",
        r"sales|clos|objection|scal|lever|ads|views|story|hire|team|social media|100k|million|deal|marketing|brand",
        22, 70),
    "brunson": ("ref_funnels_story", "Russell Brunson", "The Russell Brunson Show",
        r"#sales|offer|funnel|high.ticket|webinar|closer|copy|conversion|belfort|klaff|scaling online|q&a|story",
        22, 70),
    "kennedy": ("ref_direct_response", "Dan Kennedy (Magnetic Marketing podcast)", "Dan Kennedy's Magnetic Marketing Podcast",
        r"clos|sales|selling|objection|offer|high ticket|copy|direct response|referral|lead|close|four.box|affluent|marketing & sales|choreographed|psycholog",
        22, 70),
}
SKIP = re.compile(r"crypto|bitcoin|coronavirus|election|dating|women|testosterone|politic|propaganda|venture capital|farm|city|cities|onlyfans|breakup|mormon", re.I)

def main(feeds):
    per = {}
    for key, (corpus, author, show, kw, cap, maxmin) in PLAN.items():
        eps = json.load(open(Path(feeds) / f"{key}.json")); rx = re.compile(kw, re.I); picked = []
        for i, e in enumerate(eps):
            if not e["audio"] or SKIP.search(e["title"]): continue
            if e["dur"] and e["dur"] > maxmin * 60: continue
            score = len(rx.findall(e["title"])) * 3 + len(rx.findall(e["desc"]))
            if key != "belfort_sales_school" and score < 3: continue
            if key == "belfort_sales_school" and score == 0: score = 0.5   # whole free training programme: keep every episode
            eid = re.sub(r"[^a-z0-9]+", "-", e["title"].lower())[:60].strip("-") + "-" + hashlib.sha1((e["guid"] or e["audio"]).encode()).hexdigest()[:6]
            picked.append(dict(id=eid, corpus=corpus, author=author, show=show, feed=key, title=e["title"], url=e["link"] or e["audio"],
                               audio=e["audio"], date=e["date"], dur=e["dur"], score=score, recency=i))
        picked.sort(key=lambda x: (-x["score"], x["recency"]))
        per[key] = picked[:cap]
        print(key, len(picked), "->", len(per[key]), "eps,", sum(x["dur"] for x in per[key]) // 60, "min")
    # round-robin so every person gets coverage first; Belfort's short Sales School episodes get 3 slots per round
    order, keys = [], list(per)
    while any(per.values()):
        for k in keys:
            for _ in range(3 if k == "belfort_sales_school" else 1):
                if per[k]: order.append(per[k].pop(0))
    out = ROOT / "data" / "topnames" / "queue.json"; out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(order, indent=1)); print(len(order), "queued,", sum(x["dur"] for x in order) // 3600, "h audio ->", out)

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--feeds", default="/workspace/topnames_feeds"); main(ap.parse_args().feeds)
