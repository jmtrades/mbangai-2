"""Phase 1B sample: one ad pack built from a clearly labelled SAMPLE clip (synthetic test pattern + tone, never a real person's footage).

Runs the real Phase 1B pipeline end to end, offline, in a throwaway data folder and a throwaway client workspace:
  upload (device path) -> transcript -> hooks -> awaiting_confirm with the cost -> Go ahead (confirmed) -> render with intro / b-roll from the
  member's own library / generated music / logo / end card -> credits settled per finished ad.

Honest limits of this sample:
  - The clip has no real speech, so the transcript is SCRIPTED word timings injected in place of speech-to-text (no provider is called).
    The captions and hooks therefore come from that script. With a real upload the words come from xAI speech-to-text.
  - No AI copywriting call is made (OPERATOR_DISABLE_LLM=1): ad copy uses the built-in template.

Usage:  python scripts/sample_footage_pack.py [out_dir]     (default: qa/footage_sample)
Writes: the finished MP4s, one frame per part of each ad, a contact sheet (contact_sheet.jpg) and summary.json.
"""
import json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "qa" / "footage_sample").resolve()
TMP = Path(tempfile.mkdtemp(prefix="footage-sample-"))
os.environ["OPERATOR_DATA_DIR"] = str(TMP / "data"); os.environ["OPERATOR_DEMO_DB"] = str(TMP / "data" / "operator.db")
os.environ["OPERATOR_DISABLE_LLM"] = "1"; os.environ.pop("OPERATOR_BILLING_V2", None)
sys.path.insert(0, str(ROOT))

from operator_ai import db, tenancy, credits, uploads, cost_confirm, video_ads as VA, footage_ads as FA  # noqa: E402

LABEL = "SAMPLE CLIP\nsynthetic test pattern\nnot a real person"   # centred: survives the 9:16 / 4:5 / 1:1 crops
SCRIPT = [("Are you still writing every post by hand?", 0.5), ("Most coaches lose three hours a day to admin.", 3.4),
          ("Here's the one change that fixed it for us.", 6.6), ("Plan the week's content in one sitting.", 9.6),
          ("Then batch the first drafts the same afternoon.", 12.6), ("You only review and approve.", 15.8),
          ("It takes about forty minutes a week.", 18.4), ("Want the checklist we use?", 21.2), ("Tap below and grab it.", 23.6)]


def words():
    out = []
    for text, t in SCRIPT:
        for w in text.split():
            out.append({"w": w, "s": round(t, 2), "e": round(t + 0.26, 2)}); t += 0.32
    return out


def ff(*a, cwd=None): subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", *a], check=True, cwd=cwd)


def make_clip(path, secs, src, label, freq):
    font = VA.font_file(); d = path.parent
    vf = []
    if font:
        shutil.copy(font, d / "font.ttf"); (d / "label.txt").write_text(label, encoding="utf-8")
        vf = ["-vf", "drawtext=fontfile=font.ttf:textfile=label.txt:fontsize=30:line_spacing=8:fontcolor=white:box=1:boxcolor=red@0.8:boxborderw=12:x=(w-text_w)/2:y=h*0.10"]
    ff("-f", "lavfi", "-i", f"{src}=size=1280x720:rate=30:duration={secs}", "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={secs}", *vf,
       "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", path.name, cwd=d)
    return path


def main():
    caps = VA.capabilities()
    if caps["ffmpeg"] != "available": sys.exit("ffmpeg is not installed: the sample can't be built (nothing faked).")
    OUT.mkdir(parents=True, exist_ok=True); work = TMP / "src"; work.mkdir()
    with db.use(db.DB): db.init()
    tenancy.provision("sample1b", "SAMPLE Workspace (Phase 1B)", "client", owner_username="sample_member", owner_password="sample-only-" + os.urandom(6).hex())
    user = "sample_member"
    VA.STT = lambda mp3: {"text": " ".join(x for x, _ in SCRIPT), "words": words()}   # scripted timings (see the docstring)
    started = []; VA.start_render = lambda u, pid: started.append(pid)               # rendered below, in this process
    with tenancy.use("sample1b"):
        credits.set_plan("growth"); credits._wallet(); bal0 = float(credits.balance()["balance"])
        main_clip = make_clip(work / "SAMPLE_talking_clip.mp4", 27, "testsrc2", LABEL, 300)
        broll = make_clip(work / "SAMPLE_broll.mp4", 8, "smptebars", "SAMPLE B-ROLL\nsynthetic", 500)
        logo_png = work / "sample_logo.png"
        ff("-f", "lavfi", "-i", "color=c=0x1f6feb:s=400x160", "-frames:v", "1", "-vf",
           "drawtext=fontfile=font.ttf:text='SAMPLE LOGO':fontsize=48:fontcolor=white:x=(w-text_w)/2:y=(h-text_h)/2", logo_png.name, cwd=work)
        up = uploads.save_video(user, "SAMPLE_talking_clip.mp4", shutil.copy(main_clip, work / "u1.bin"))
        uploads.save_video(user, "SAMPLE_broll.mp4", shutil.copy(broll, work / "u2.bin"))
        uploads.save(user, "sample_logo.png", logo_png.read_bytes(), "image/png")

        pkg = VA.create(user, up, uploads.file_path(user, up["id"]), thread_id=1)
        pkg = VA.analyse(pkg, {"website": "example.com/sample", "offer": "SAMPLE Programme"}, words_cache=uploads.file_path(user, up["id"]).with_suffix(".words.json"))
        pkg = FA.await_confirm(user, pkg); quote_before = dict(pkg["quote"])
        assert pkg["status"] == "awaiting_confirm" and not started, "something rendered before Go ahead"
        top = pkg["hooks"][0]["n"]
        keys = [v["key"] for v in pkg["variants"] if v["hook"] == top][:3] or [pkg["variants"][0]["key"]]
        opts = {"intro": "frame", "end_card": True, "cta": "Get the checklist", "music": "generated", "broll": "library", "logo": True}
        try: FA.start(user, pkg["id"], opts, keys); confirm_needed = False
        except cost_confirm.ConfirmCost as e: confirm_needed = e.body()
        tok = cost_confirm.set_header(confirm_needed["credits"] if confirm_needed else 0)
        try: FA.start(user, pkg["id"], opts, keys)
        finally: cost_confirm.reset(tok)
        t0 = time.time(); out = VA.render_all(user, pkg["id"]); secs = round(time.time() - t0, 1)
        bal1 = float(credits.balance()["balance"])

        frames, ads = [], []
        for v in out["variants"]:
            if v["key"] not in keys: continue
            row = {k: v.get(k) for k in ("key", "aspect", "status", "final_duration", "parts_summary", "parts", "error")}
            if v["status"] == "done":
                src = VA.file(user, pkg["id"], v["file"]); dst = OUT / f"{v['key']}.mp4"; shutil.copy(src, dst); row["file"] = dst.name
                info = VA.probe(dst); row["probe"] = {k: info.get(k) for k in ("width", "height", "duration", "has_audio")}
                for i, p in enumerate(v["parts"]):
                    if p["what"].startswith("Music"): continue   # audio only: nothing to show in a frame
                    at = round((p["from"] + min(p["to"], p["from"] + 1.2)) / 2, 2)
                    fr = OUT / f"{v['key']}-{i}-{p['source'].replace('+', '_')}.jpg"
                    ff("-ss", f"{at}", "-i", str(dst), "-frames:v", "1", "-vf", "scale=-2:480", str(fr)); frames.append((fr, p, v["key"]))
            ads.append(row)
        sheet = None
        if frames and VA.font_file():
            lab = TMP / "lab"; lab.mkdir(); shutil.copy(VA.font_file(), lab / "font.ttf"); tiles = []
            for i, (fr, p, key) in enumerate(frames):
                who = {"yours": "YOURS", "ai": "MADE BY AI", "yours+ai": "YOURS + AI"}[p["source"]]
                (lab / f"t{i}.txt").write_text(f"{key}  {p['from']:.1f}-{p['to']:.1f}s  {who}", encoding="utf-8")
                t = lab / f"tile{i}.jpg"
                ff("-i", str(fr), "-vf", f"scale=270:480:force_original_aspect_ratio=decrease,pad=270:520:(ow-iw)/2:(480-ih)/2:black,drawtext=fontfile=font.ttf:textfile=t{i}.txt:fontsize=13:fontcolor=white:x=6:y=494", str(t), cwd=lab)
                tiles.append(t)
            cols = min(6, len(tiles)); rows = -(-len(tiles) // cols)
            args = []
            for t in tiles: args += ["-i", str(t)]
            layout = "|".join(f"{(i % cols) * 270}_{(i // cols) * 520}" for i in range(len(tiles)))
            sheet = OUT / "contact_sheet.jpg"
            ff(*args, "-filter_complex", "".join(f"[{i}:v]" for i in range(len(tiles))) + f"xstack=inputs={len(tiles)}:layout={layout}:fill=black" if len(tiles) > 1 else "null",
               "-frames:v", "1", "-q:v", "4", str(sheet))
        summary = {"sample": LABEL.replace(chr(10), " - "), "built": time.strftime("%Y-%m-%d %H:%M:%S"), "transcript": "SCRIPTED word timings (no real speech in a synthetic clip; no provider called)",
                   "source": {"name": up["name"], "duration": out["source"]["duration"], "size": [out["source"]["width"], out["source"]["height"]]},
                   "hooks": [{k: h[k] for k in ("n", "s", "text", "reason")} for h in out["hooks"]],
                   "quote_before_go_ahead": quote_before, "confirm_step": confirm_needed, "rendered_ads": keys, "render_seconds": secs,
                   "credits": {"before": bal0, "after": bal1, "charged": round(bal0 - bal1, 2), "per_ad": quote_before["per_ad"],
                               "holds": [{k: h.get(k) for k in ("ads", "charged_ads")} for h in out.get("holds", [])]},
                   "finish": out["finish"], "ads": ads, "other_variants_not_rendered": sum(1 for v in out["variants"] if v["status"] == "not_selected"),
                   "contact_sheet": sheet.name if sheet else None}
        (OUT / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps({k: summary[k] for k in ("rendered_ads", "render_seconds", "credits", "contact_sheet")}, indent=2))
        for a in ads: print(a["key"], a["status"], a.get("final_duration"), "|", a.get("parts_summary") or a.get("error"))
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
