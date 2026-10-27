"""Persistent local speech-to-text worker for the in-browser voice agent (faster-whisper 'base', multilingual, int8, CPU).
Loaded ONCE and kept warm so a spoken turn costs ~1 s of transcription instead of a model load. Zero AI spend, no network.
Protocol: one JSON object per line on stdin {"path": "<audio file>", "lang": null|"en"|...} -> one JSON line on stdout
{"text", "lang", "lang_prob", "duration", "ms"} or {"error"}."""
import json, os, subprocess, sys, time
import numpy as np
from faster_whisper import WhisperModel
MODEL = os.environ.get("STT_MODEL", "base")
m = WhisperModel(MODEL, device="cpu", compute_type="int8", cpu_threads=int(os.environ.get("STT_THREADS", "3")))
print(json.dumps({"ready": True, "model": MODEL}), flush=True)
for line in sys.stdin:
    t0 = time.time()
    try:
        req = json.loads(line)
        pcm = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", req["path"], "-f", "s16le", "-ac", "1", "-ar", "16000", "-"],
                             capture_output=True, check=True, timeout=60).stdout
        audio = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768.0
        segs, info = m.transcribe(audio, language=req.get("lang") or None, vad_filter=True, beam_size=1)
        text = " ".join(s.text.strip() for s in segs).strip()
        print(json.dumps({"text": text, "lang": info.language, "lang_prob": round(info.language_probability, 2),
                          "duration": round(info.duration, 2), "ms": int((time.time() - t0) * 1000)}), flush=True)
    except Exception as e:
        print(json.dumps({"error": type(e).__name__ + ": " + str(e)[:200]}), flush=True)
