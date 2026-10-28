"""Worker: local faster-whisper transcripts of FREE public podcast audio (show's own RSS enclosure) for the top-names layer.
Claims items from data/topnames/queue.json (lock dir per item), writes data/kb/<corpus>/<id>.txt + .times.json + manifest row
(licence_pending, source_unconfirmed provenance). Audio deleted after transcription. Several workers can run in parallel.
Usage: nice -n 19 $WHISPER_PY scripts/kb_topnames_transcribe.py [--worker N] [--model small.en]"""
import argparse, fcntl, json, os, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
KB = Path(os.environ.get("OPERATOR_KB_DIR", ROOT / "data" / "kb"))
Q = ROOT / "data" / "topnames"
UA = "Mozilla/5.0 (X11; Linux x86_64) OperatorAI-KB/1.0 (research, low rate)"

def log(m):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} topnames_tx: {m}"; print(line, flush=True)
    with open(ROOT / "data" / "logs" / "kb_topnames.log", "a") as f: f.write(line + "\n")

def claim(item):
    d = Q / "claims"; d.mkdir(exist_ok=True)
    try: os.mkdir(d / item["id"]); return True
    except FileExistsError: return False

def have(corpus):
    p = KB / corpus / "manifest.jsonl"
    return {json.loads(l)["id"] for l in p.read_text().splitlines() if l.strip()} if p.exists() else set()

def append(corpus, rec):
    p = KB / corpus / "manifest.jsonl"
    with open(p, "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX); f.write(json.dumps(rec) + "\n"); fcntl.flock(f, fcntl.LOCK_UN)

def main(worker, model_name):
    from faster_whisper import WhisperModel
    import numpy as np
    model = WhisperModel(model_name, device="cpu", compute_type="int8", cpu_threads=2)
    queue = json.loads((Q / "queue.json").read_text()); n = 0
    for e in queue:
        if (Q / "STOP").exists(): log(f"w{worker}: STOP file, exiting"); break
        did = f"{e['id']}-tx"
        if did in have(e["corpus"]) or not claim(e): continue
        try:
            from operator_ai.throttle import wait; wait()
        except Exception: pass
        t0 = time.time(); (KB / e["corpus"]).mkdir(parents=True, exist_ok=True)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                a = Path(tmp) / "ep.audio"
                req = urllib.request.Request(e["audio"], headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=300) as r: a.write_bytes(r.read())
                pcm = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(a), "-f", "s16le", "-ac", "1", "-ar", "16000", "-"],
                                     capture_output=True, check=True).stdout
                a.unlink(missing_ok=True)
            audio = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768.0
            segs, info = model.transcribe(audio, language="en", vad_filter=True, beam_size=1)
            lines, times, buf, start = [], [], [], None
            for s in segs:
                if start is None: start = int(s.start)
                buf.append(s.text.strip())
                if sum(len(x.split()) for x in buf) >= 60: lines.append(" ".join(buf)); times.append(start); buf, start = [], None
            if buf: lines.append(" ".join(buf)); times.append(start or 0)
        except Exception as ex:
            append(e["corpus"], dict(id=did, title=e["title"], url=e["url"], status="error", error=str(ex)[:200], author=e["author"]))
            log(f"w{worker}: {did} ERROR {ex}"); continue
        words = sum(len(l.split()) for l in lines)
        rec = dict(id=did, title=e["title"], url=e["url"], audio_url=e["audio"], doc_type="podcast_transcript", source="podcast",
                   author=e["author"], show=e["show"], published=e["date"], licence_status="licence_pending",
                   ingested=time.strftime("%Y-%m-%dT%H:%M:%S%z"), duration=int(getattr(info, "duration", 0) or 0),
                   note="local transcript (faster-whisper) of the show's own public RSS enclosure audio; audio deleted after transcription; copyright reserved, licence_pending",
                   provenance=dict(method="public_rss_enclosure", model=f"faster-whisper {model_name} int8",
                                   licence="copyright reserved by the show/author; licence_pending for product use"))
        if words >= 150:
            (KB / e["corpus"] / f"{did}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
            (KB / e["corpus"] / f"{did}.times.json").write_text(json.dumps(times))
            rec.update(status="ok", file=f"{did}.txt", words=words, lines=len(lines))
        else: rec.update(status="too_short", words=words)
        append(e["corpus"], rec); n += rec["status"] == "ok"
        log(f"w{worker}: {did} [{e['author']}] {rec['status']} {words} words, {rec['duration']}s audio in {time.time()-t0:.0f}s")
    log(f"w{worker}: finished, {n} ok")

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--worker", type=int, default=1); ap.add_argument("--model", default="small.en")
    a = ap.parse_args(); main(a.worker, a.model)
