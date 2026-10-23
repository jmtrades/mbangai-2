"""Local whisper transcripts of public Haynes guest-podcast audio (FREE RSS/enclosure only) into ref_ads_funnels_guest.
licence_pending + provenance. Audio deleted after transcription. nice/ionice via the wrapper. No paid APIs, no buys.
Usage: WHISPER_PY=... nice -n 19 ionice -c3 $WHISPER_PY scripts/kb_guest_transcribe.py [--limit N] [--only ID]
"""
import argparse, json, os, re, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
KB = Path(os.environ.get("OPERATOR_KB_DIR", ROOT / "data" / "kb")) / "ref_ads_funnels_guest"
UA = "Mozilla/5.0 (X11; Linux x86_64) OperatorAI-KB/1.0 (research, low rate)"

# The four guest spots listed in docs/SOURCES.md / TRAINING_EXPANSION_23OCT.md (public enclosure URLs).
EPISODES = [
    dict(id="guest-masters-leadgen-17631690",
         title="Masters of Lead Generation: Copy This $10,000,000 Funnel System w/ Jeremy Haynes",
         url="https://www.buzzsprout.com/2467142/episodes/17631690",
         audio="https://www.buzzsprout.com/2467142/episodes/17631690-copy-this-10-000-000-funnel-system-w-jeremy-haynes.mp3",
         show="Masters of Lead Generation", host="Masters of Lead Generation"),
    dict(id="guest-max-tornow-293",
         title="#293 How To Scale To $1M/Month With Jeremy Haynes",
         url="https://maxtornow.podbean.com/e/293-how-to-scale-to-1mmonth-with-jeremy-haynes/",
         audio="https://mcdn.podbean.com/mf/web/myenuedau9bp32fy/_293_-_Jeremy_Haynes_-_Podcast6xt7r.mp3",
         show="The Max Tornow Podcast", host="Max Tornow"),
    dict(id="guest-robin-bouwman-2",
         title="Jeremy Haynes - Working with Grant Cardone, Secrets to Effective Marketing, and Becoming Top 1% Marketer",
         url="https://robinjohannesbouwman.podbean.com/e/2-jeremy-haynes-working-with-grant-cardone-secrets-to-effective-marketing-and-becoming-top-1-marketer/",
         audio="https://mcdn.podbean.com/mf/web/2spw27/Robin_Jeremy_-_audiob6ic3.mp3",
         show="Robin Bouwman Podcast", host="Robin Bouwman"),
    dict(id="guest-founders-playbook-058",
         title="#058 - He Helped Build 42 Businesses To $1M/Months (Jeremy Haynes)",
         url="https://feeds.captivate.fm/founders-playbook/",
         audio="https://episodes.captivate.fm/episode/e877f0fc-3aa2-4783-ba4a-f6d1451381bf.mp3",
         show="Founder's Playbook", host="Founder's Playbook"),
]

def log(m):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} guest_tx: {m}"; print(line, flush=True)
    (ROOT / "data" / "logs").mkdir(parents=True, exist_ok=True)
    with open(ROOT / "data" / "logs" / "kb_ingest.log", "a") as f: f.write(line + "\n")

def get_bytes(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=300) as r: return r.read()

def done():
    p = KB / "manifest.jsonl"
    return {json.loads(l)["id"] for l in p.read_text().splitlines() if l.strip()} if p.exists() else set()

def throttle():
    try:
        from operator_ai.throttle import wait; wait()
    except Exception: pass

def main(limit, only):
    from faster_whisper import WhisperModel
    import numpy as np
    KB.mkdir(parents=True, exist_ok=True)
    model = WhisperModel("small.en", device="cpu", compute_type="int8", cpu_threads=2)
    have = done()
    todo = [e for e in EPISODES if f"{e['id']}-tx" not in have and (not only or e["id"] == only)]
    log(f"{len(todo)} guest episodes to transcribe (of {len(EPISODES)}); taking {min(limit, len(todo))}")
    n = 0
    for e in todo[:limit]:
        throttle()
        t0 = time.time()
        did = f"{e['id']}-tx"
        log(f"downloading {e['id']} …")
        with tempfile.TemporaryDirectory() as tmp:
            a = Path(tmp) / "ep.mp3"
            a.write_bytes(get_bytes(e["audio"]))
            log(f"{e['id']}: audio {a.stat().st_size // (1024*1024)} MB; decoding")
            pcm = subprocess.run(
                ["ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(a),
                 "-f", "s16le", "-ac", "1", "-ar", "16000", "-"],
                capture_output=True, check=True).stdout
            audio = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768.0
            a.unlink(missing_ok=True)
            log(f"{e['id']}: transcribing {len(audio)/16000/60:.1f} min audio")
            segs, info = model.transcribe(audio, language="en", vad_filter=True, beam_size=1)
            lines, times, buf, start = [], [], [], None
            for s in segs:
                if start is None: start = int(s.start)
                buf.append(s.text.strip())
                if sum(len(x.split()) for x in buf) >= 60:
                    lines.append(" ".join(buf)); times.append(start); buf, start = [], None
            if buf: lines.append(" ".join(buf)); times.append(start or 0)
        words = sum(len(l.split()) for l in lines)
        rec = dict(
            id=did, title=e["title"], url=e["url"], audio_url=e["audio"],
            doc_type="podcast_transcript", source="guest_podcast",
            author="Jeremy Haynes", show=e["show"], host=e["host"],
            licence_status="licence_pending",
            ingested=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            note="local transcript (faster-whisper small.en) of public RSS/enclosure audio; audio deleted after transcription; guest appearance (not own show)",
            duration=int(getattr(info, "duration", 0) or 0),
            provenance=dict(method="public_rss_enclosure", model="faster-whisper small.en int8",
                            licence="copyright reserved by show/guest; licence_pending for product use"),
        )
        if words >= 150:
            (KB / f"{did}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
            (KB / f"{did}.times.json").write_text(json.dumps(times))
            rec.update(status="ok", file=f"{did}.txt", words=words, lines=len(lines))
        else:
            rec.update(status="too_short", words=words)
        with open(KB / "manifest.jsonl", "a") as f: f.write(json.dumps(rec) + "\n")
        n += rec["status"] == "ok"
        log(f"{did} {rec['status']} {words} words, {rec.get('duration',0)}s audio in {time.time()-t0:.0f}s")
        time.sleep(3)
    log(f"batch finished, {n} ok"); return n

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=4)
    ap.add_argument("--only", default="")
    a = ap.parse_args(); main(a.limit, a.only)
