"""Local transcription of The Jason Fladlien Show (public RSS enclosures) into the ref_webinars_podcast corpus (licence_pending).
The feed publishes audio for download and no transcripts, so this downloads ONE episode at a time from the feed's own enclosure
URL, transcribes it on the box CPU (faster-whisper small.en, int8, 2 threads, nice 19), writes <guid>-tx.txt + a timestamp sidecar,
and deletes the audio. Zero AI spend, no paid APIs. Resumable: episodes already in the manifest are skipped. Webinar topics first.
Run via scripts/kb_podcast_job.sh (flock + log). Usage: <python with faster_whisper> scripts/kb_podcast_transcribe.py [--limit N]"""
import argparse, html, json, os, re, sys, tempfile, time, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
KB = Path(os.environ.get("OPERATOR_KB_DIR", ROOT / "data" / "kb")) / "ref_webinars_podcast"
RSS = "https://anchor.fm/s/b397ec54/podcast/rss"; UA = "Mozilla/5.0 (X11; Linux x86_64) OperatorAI-KB/1.0 (research, low rate)"
PRI = [(r"webinar", 6), (r"pitch|present|close|offer|sell|sales", 4), (r"copy|email|launch|funnel|price", 2)]

def _throttle():
    # pause between episodes while free memory < 2 GB or load is high (operator_ai/throttle.py; runs in another venv)
    try:
        import sys as _s, pathlib as _p; _s.path.insert(0, str(_p.Path(__file__).resolve().parent.parent))
        from operator_ai.throttle import wait; wait()
    except Exception: pass

def log(m):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} podcast_tx: {m}"; print(line, flush=True)
    with open(ROOT / "data" / "logs" / "kb_ingest.log", "a") as f: f.write(line + "\n")

def get(url, binary=False):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=120) as r:
        b = r.read(); return b if binary else b.decode("utf-8", "ignore")

def cdata(x): return re.sub(r"<!\[CDATA\[|\]\]>", "", x or "").strip()

def episodes():
    out = []
    for it in re.findall(r"<item>(.*?)</item>", get(RSS), re.S):
        g = re.search(r"<guid[^>]*>(.*?)</guid>", it, re.S); e = re.search(r'<enclosure[^>]*url="([^"]+)"', it)
        t = html.unescape(cdata((re.search(r"<title>(.*?)</title>", it, re.S) or [None, ""])[1]))
        link = cdata((re.search(r"<link>(.*?)</link>", it, re.S) or [None, ""])[1])
        if g and e: out.append(dict(gid=re.sub(r"[^A-Za-z0-9_-]", "", cdata(g.group(1)))[:40], audio=html.unescape(e.group(1)), title=t, url=link,
                                    pri=sum(w for rx, w in PRI if re.search(rx, t, re.I))))
    return sorted(out, key=lambda x: -x["pri"])

def done():
    p = KB / "manifest.jsonl"
    return {json.loads(l)["id"] for l in p.read_text().splitlines() if l.strip()} if p.exists() else set()

def main(limit):
    from faster_whisper import WhisperModel
    model = WhisperModel("small.en", device="cpu", compute_type="int8", cpu_threads=2)
    have = done(); todo = [e for e in episodes() if f"{e['gid']}-tx" not in have]
    log(f"{len(todo)} episodes to transcribe; taking {min(limit, len(todo))}"); n = 0
    for e in todo[:limit]:
        _throttle()
        t0 = time.time()
        with tempfile.TemporaryDirectory() as tmp:
            a = Path(tmp) / "ep.mp3"; a.write_bytes(get(e["audio"], binary=True))
            import subprocess, numpy as np    # decode with ffmpeg (the venv's PyAV build can't open files directly)
            pcm = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(a), "-f", "s16le", "-ac", "1", "-ar", "16000", "-"],
                                 capture_output=True, check=True).stdout
            audio = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768.0; a.unlink()
            segs, info = model.transcribe(audio, language="en", vad_filter=True, beam_size=1)
            lines, times, buf, start = [], [], [], None
            for s in segs:
                if start is None: start = int(s.start)
                buf.append(s.text.strip())
                if sum(len(x.split()) for x in buf) >= 60: lines.append(" ".join(buf)); times.append(start); buf, start = [], None
            if buf: lines.append(" ".join(buf)); times.append(start or 0)
        did = f"{e['gid']}-tx"; words = sum(len(l.split()) for l in lines)
        rec = dict(id=did, title=e["title"], url=e["url"], doc_type="podcast_transcript", source="podcast", author="Jason Fladlien",
                   licence_status="licence_pending", ingested=time.strftime("%Y-%m-%dT%H:%M:%S%z"), priority=e["pri"],
                   note="local transcript (faster-whisper small.en) of the public RSS audio; audio deleted after transcription",
                   duration=int(info.duration))
        if words >= 150:
            (KB / f"{did}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8"); (KB / f"{did}.times.json").write_text(json.dumps(times))
            rec.update(status="ok", file=f"{did}.txt", words=words, lines=len(lines))
        else: rec.update(status="too_short", words=words)
        with open(KB / "manifest.jsonl", "a") as f: f.write(json.dumps(rec) + "\n")
        n += rec["status"] == "ok"; log(f"{did} {rec['status']} {words} words, {int(info.duration)}s audio in {time.time() - t0:.0f}s")
        time.sleep(3)
    log(f"batch finished, {n} ok"); return n

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--limit", type=int, default=10); main(ap.parse_args().limit)
