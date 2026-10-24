"""Redo pass (24 Oct audit) for Fladlien-show transcripts the audit flagged as very short / too short for their audio length.
Same public RSS enclosure as scripts/kb_podcast_transcribe.py; re-transcribed WITHOUT the VAD filter (the VAD dropped speech over
a music bed). The manifest row is replaced in place only if the new text is longer; a .bak of the manifest is kept. Audio deleted.
Usage: WHISPER_PY ... scripts/kb_podcast_redo.py GID [GID ...]"""
import json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT / "scripts"))
import kb_podcast_transcribe as P

def main(gids):
    from faster_whisper import WhisperModel
    import numpy as np
    model = WhisperModel("small.en", device="cpu", compute_type="int8", cpu_threads=int(os.environ.get("WHISPER_THREADS", "3")))
    eps = {e["gid"]: e for e in P.episodes()}; mp = P.KB / "manifest.jsonl"
    for gid in gids:
        e = eps.get(gid); did = f"{gid}-tx"
        if not e: P.log(f"redo {gid}: not in feed"); continue
        t0 = time.time()
        with tempfile.TemporaryDirectory() as tmp:
            a = Path(tmp) / "ep.mp3"; a.write_bytes(P.get(e["audio"], binary=True))
            pcm = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(a), "-f", "s16le", "-ac", "1", "-ar", "16000", "-"],
                                 capture_output=True, check=True).stdout; a.unlink()
        audio = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768.0
        segs, info = model.transcribe(audio, language="en", vad_filter=False, beam_size=5)
        lines, times, buf, start = [], [], [], None
        for s in segs:
            if start is None: start = int(s.start)
            buf.append(s.text.strip())
            if sum(len(x.split()) for x in buf) >= 60: lines.append(" ".join(buf)); times.append(start); buf, start = [], None
        if buf: lines.append(" ".join(buf)); times.append(start or 0)
        words = sum(len(l.split()) for l in lines); dur = int(info.duration)
        rows = [json.loads(l) for l in mp.read_text().splitlines() if l.strip()]
        old = next((r for r in rows if r["id"] == did), None); oldw = int((old or {}).get("words") or 0)
        P.log(f"redo {did}: {words} words (was {oldw}) for {dur}s audio in {time.time()-t0:.0f}s")
        ok = words >= 150 or (dur < 120 and words >= 20)
        if not ok or (words <= oldw and (old or {}).get("status") == "ok"): continue
        (P.KB / f"{did}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8"); (P.KB / f"{did}.times.json").write_text(json.dumps(times))
        new = dict(old or dict(id=did, title=e["title"], url=e["url"], doc_type="podcast_transcript", source="podcast",
                               author="Jason Fladlien", licence_status="licence_pending"))
        new.update(status="ok", file=f"{did}.txt", words=words, lines=len(lines), duration=dur, redone=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                   note="local transcript (faster-whisper small.en, no VAD, beam 5; redo after 24 Oct audit) of the public RSS audio; audio deleted after transcription")
        shutil.copy(mp, mp.with_suffix(".jsonl.bak-redo"))
        mp.write_text("".join(json.dumps(new if r["id"] == did else r) + "\n" for r in rows))
        time.sleep(3)

if __name__ == "__main__": main(sys.argv[1:])
