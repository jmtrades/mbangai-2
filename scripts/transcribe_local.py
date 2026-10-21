"""Local transcription of one audio file (faster-whisper small.en, int8, CPU, via ffmpeg decode). Zero AI spend, no network.
Usage: <python with faster_whisper> scripts/transcribe_local.py <audio> -> JSON {"lines": [{"start": s, "text": t}], "duration": d}"""
import json, subprocess, sys
import numpy as np
from faster_whisper import WhisperModel
pcm = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", sys.argv[1], "-f", "s16le", "-ac", "1", "-ar", "16000", "-"], capture_output=True, check=True).stdout
audio = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768.0
segs, info = WhisperModel("small.en", device="cpu", compute_type="int8", cpu_threads=2).transcribe(audio, language="en", vad_filter=True, beam_size=1)
print(json.dumps({"lines": [{"start": round(s.start, 1), "text": s.text.strip()} for s in segs], "duration": round(info.duration, 1)}))
