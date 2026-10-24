"""Caption-gap filler (24 Oct order): local whisper transcripts of the SAME talk published as public podcast audio
(the show's own RSS/enclosure or its host's public API), for YouTube videos the box cannot caption (bot check, see
data/kb/BLOCKED) and the Mac lane has not delivered. FREE public audio only; no YouTube, no transcript-scraper sites,
nothing gated or paid. Audio deleted after transcription. Each row records the YouTube video it stands in for
(fills_video), so scripts/yt_tally.py can count it. nice/ionice via scripts/kb_altcopy_job.sh.
Usage: WHISPER_PY ... scripts/kb_altcopy_transcribe.py [--limit N] [--only ID]"""
import argparse, json, os, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
KB = Path(os.environ.get("OPERATOR_KB_DIR", ROOT / "data" / "kb"))
UA = "Mozilla/5.0 (X11; Linux x86_64) OperatorAI-KB/1.0 (research, low rate)"
FL = dict(corpus="ref_webinars_guest", author="Jason Fladlien", lang="en")
EPISODES = [
    dict(FL, id="guest-jtfoxx-perfect-webinar", fills_video="DQkQ_hoV0xQ",
         title="How to Create the Perfect Webinar: It Made Him over $100 Million | Jason Fladlien",
         url="https://podcasters.spotify.com/pod/show/jt-foxx/episodes/How-to-Create-the-Perfect-Webinar-It-Made-Him-over-100-Million--Jason-Fladlien-e3m4uoq",
         audio="https://anchor.fm/s/158e1f74/podcast/play/122894554/https%3A%2F%2Fd3ctxlq1ktw2nl.cloudfront.net%2Fstaging%2F2026-6-15%2F428039242-44100-2-c1f4ca7f11713.mp3",
         feed="https://anchor.fm/s/158e1f74/podcast/rss", show="1% of the 1% Podcast", host="JT Foxx"),
    dict(FL, id="guest-2000books-415", fills_video="bTcpQ-bgRrc",
         title="415 [Marketing] Webinar Secrets | Author Interview Jason Fladlien - One to Many",
         url="https://2000books.libsyn.com/415marketing-webinar-secrets-author-interview-jason-fladlien-one-to-many",
         audio="https://pdcn.co/e/traffic.libsyn.com/secure/2000books/webinar_secrets_podcast.mp3?dest-id=380666",
         feed="https://rss.libsyn.com/shows/81777/destinations/380666.xml", show="2000 Books", host="Mani Vaya"),
    dict(FL, id="guest-headsmack-16425571", fills_video="_2xqFkVF078",
         title="Jason Fladlien / Webinar GOAT. Author. Creator of a $57million webinar",
         url="https://headsmack.buzzsprout.com/2352873/episodes/16425571-jason-fladlien-webinar-goat-author-creator-of-a-57million-webinar",
         audio="https://www.buzzsprout.com/2352873/episodes/16425571-jason-fladlien-webinar-goat-author-creator-of-a-57million-webinar.mp3",
         feed="https://rss.buzzsprout.com/2352873.rss", show="Headsmack: Conversations with Misfits", host="Paul Povolni"),
    dict(FL, id="guest-colegordon-19402504", fills_video="rfykHUf8xQY",
         title="Meet The Genius That Industry Leaders Hire For $100M Launches",
         url="https://www.buzzsprout.com/2624998/episodes/19402504",
         audio="https://www.buzzsprout.com/2624998/episodes/19402504-meet-the-genius-that-industry-leaders-hire-for-100m-launches.mp3",
         feed="https://rss.buzzsprout.com/2624998.rss", show="Cole Gordon Podcast", host="Cole Gordon"),
    dict(FL, id="guest-dsh-1921", fills_video="x3VAdYIXJms",
         title="How Jason Fladlien Scaled to Millions Without Followers... DSH #1921",
         url="https://seankelly.io/jason-fladlien-digital-social-hour/",
         audio="https://pdcn.co/e/podgo.simplecastaudio.com/3cc8a577-57bc-473b-8cc8-358a1c940782/episodes/5b233230-5582-4467-9228-cb2c0f28d960/audio/128/default.mp3",
         feed="https://api.simplecast.com/podcasts/3cc8a577-57bc-473b-8cc8-358a1c940782/episodes (public)", show="Digital Social Hour", host="Sean Kelly"),
    dict(corpus="owner_guest", author="Programme owner (MBang)", lang="nl", id="guest-lotgenoten-334", fills_video="f-GlpngnaFw",
         title="Hoe Deze 24-Jarige Ex-Voetballer €300K Per Maand Verdient Vanaf Zijn Laptop | Joel Mbang - #334",
         url="https://podcasts.apple.com/nl/podcast/lotgenoten-podcast/id1495089454",
         audio="https://traffic.megaphone.fm/LOTGENOTENPODCAST1249047655.mp3?updated=1734596919",
         feed="https://feeds.megaphone.fm/LOTGENOTENPODCAST9050755971", show="Lotgenoten Podcast", host="Jaro Knoppert & Koen Stam"),
]

def log(m):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} altcopy_tx: {m}"; print(line, flush=True)
    with open(ROOT / "data" / "logs" / "kb_ingest.log", "a") as f: f.write(line + "\n")

def done(corpus):
    p = KB / corpus / "manifest.jsonl"
    return {json.loads(l)["id"] for l in p.read_text().splitlines() if l.strip()} if p.exists() else set()

def main(limit, only):
    from faster_whisper import WhisperModel
    import numpy as np
    thr = int(os.environ.get("WHISPER_THREADS", "3")); models = {}
    todo = [e for e in EPISODES if f"{e['id']}-tx" not in done(e["corpus"]) and (not only or e["id"] == only)]
    log(f"{len(todo)} alternate-copy episodes to transcribe; taking {min(limit, len(todo))}")
    for e in todo[:limit]:
        t0 = time.time(); did = f"{e['id']}-tx"; d = KB / e["corpus"]; d.mkdir(parents=True, exist_ok=True)
        mname = "small.en" if e["lang"] == "en" else "small"
        if mname not in models: models[mname] = WhisperModel(mname, device="cpu", compute_type="int8", cpu_threads=thr)
        with tempfile.TemporaryDirectory() as tmp:
            a = Path(tmp) / "ep.mp3"
            with urllib.request.urlopen(urllib.request.Request(e["audio"], headers={"User-Agent": UA}), timeout=600) as r: a.write_bytes(r.read())
            log(f"{e['id']}: audio {a.stat().st_size // (1024*1024)} MB; decoding")
            pcm = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(a), "-f", "s16le", "-ac", "1", "-ar", "16000", "-"],
                                 capture_output=True, check=True).stdout
            a.unlink(missing_ok=True)
        audio = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768.0; del pcm
        log(f"{e['id']}: transcribing {len(audio)/16000/60:.1f} min ({mname}, lang {e['lang']})")
        segs, info = models[mname].transcribe(audio, language=e["lang"], vad_filter=True, beam_size=1)
        lines, times, buf, start = [], [], [], None
        for s in segs:
            if start is None: start = int(s.start)
            buf.append(s.text.strip())
            if sum(len(x.split()) for x in buf) >= 60: lines.append(" ".join(buf)); times.append(start); buf, start = [], None
        if buf: lines.append(" ".join(buf)); times.append(start or 0)
        words = sum(len(l.split()) for l in lines)
        rec = dict(id=did, title=e["title"], url=e["url"], audio_url=e["audio"], feed=e["feed"], fills_video=e["fills_video"],
                   youtube_url=f"https://www.youtube.com/watch?v={e['fills_video']}", language=e["lang"],
                   doc_type="podcast_transcript", source="guest_podcast", author=e["author"], show=e["show"], host=e["host"],
                   licence_status="licence_pending", ingested=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                   note=f"local transcript (faster-whisper {mname}) of the same talk's public podcast audio; stands in for YouTube "
                        f"{e['fills_video']} (box YouTube lane blocked by bot check, not bypassed); audio deleted after transcription"
                        + ("; original Dutch kept, no translation" if e["lang"] != "en" else ""),
                   duration=int(getattr(info, "duration", 0) or 0),
                   provenance=dict(method="public_podcast_alternate_copy", model=f"faster-whisper {mname} int8", date=time.strftime("%Y-%m-%d"),
                                   licence="copyright reserved by show/guest; licence_pending for product use"))
        if words >= 150:
            (d / f"{did}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8"); (d / f"{did}.times.json").write_text(json.dumps(times))
            rec.update(status="ok", file=f"{did}.txt", words=words, lines=len(lines))
        else: rec.update(status="too_short", words=words)
        with open(d / "manifest.jsonl", "a") as f: f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        log(f"{did} {rec['status']} {words} words, {rec['duration']}s audio in {time.time()-t0:.0f}s")
        time.sleep(3)

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--limit", type=int, default=10); ap.add_argument("--only", default="")
    a = ap.parse_args(); main(a.limit, a.only)
