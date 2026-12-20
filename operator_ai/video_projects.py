"""Editable Video Ad timelines.

Every finished video can be reopened as ordered scenes. Scene edits reuse
cached clips. Caption, overlay, music, and trim re-renders use ffmpeg only
and cost no generation credits.
"""
from __future__ import annotations

import json
import re
import shutil
import sqlite3
import subprocess
import time
import uuid
from contextlib import closing
from pathlib import Path

from . import ad_styles as AS
from . import config
from . import media_credits as MC

_BANNED = re.compile(
    r"\b(?:Higgsfield|Kling|Claude|GPT|Grok|Anthropic|OpenAI|xAI|GoHighLevel|GHL|Jeremy Haynes)\b",
    re.I,
)


def root():
    return Path(config.DATA_DIR) / "video-projects"


def store():
    root().mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(root() / "projects.db", timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS projects (
        id TEXT PRIMARY KEY, workspace TEXT, username TEXT, job_id TEXT,
        updated REAL, data TEXT)""")
    db.execute("CREATE INDEX IF NOT EXISTS by_job ON projects(workspace, job_id)")
    return db


def _scope():
    from . import tenancy
    t = tenancy.current()
    return t["id"] if t else "owner"


def _clean(text, n=240):
    return AS.clean_text(_BANNED.sub("", str(text or "")), n)


def _save(db, row):
    db.execute(
        "INSERT OR REPLACE INTO projects(id, workspace, username, job_id, updated, data) VALUES(?,?,?,?,?,?)",
        (row["id"], row.get("workspace") or _scope(), row.get("username") or "", row.get("job_id") or "",
         time.time(), json.dumps(row)),
    )
    db.commit()


def _load(db, pid):
    hit = db.execute("SELECT data FROM projects WHERE id=? AND workspace=?", (pid, _scope())).fetchone()
    return json.loads(hit["data"]) if hit else None


def public(row):
    if not row:
        return None
    scenes = []
    for scene in row.get("scenes") or []:
        # Source paths and signed reference URLs stay in the private project.
        scenes.append({k: scene.get(k) for k in (
            "n", "role", "style_directive", "source_type", "transition",
            "duration_s", "dialogue", "voiceover", "caption_text", "overlay_text", "sfx",
            "clip_ready")})
    return {
        "id": row["id"],
        "job_id": row.get("job_id"),
        "aspect": row.get("aspect") or "9:16",
        "seconds": row.get("seconds"),
        "hook": row.get("hook") or "",
        "cta": row.get("cta") or "",
        "captions": bool(row.get("captions", True)),
        "caption_style": row.get("caption_style") or "centered",
        "music": bool(row.get("music", True)),
        "music_volume": float(row["music_volume"] if row.get("music_volume") is not None else 0.18),
        "sfx": bool(row.get("sfx", True)),
        "voiceover": row.get("voiceover") or "",
        "style_directive": row.get("style_directive") or "",
        "scenes": scenes,
        "versions": [{"n": v.get("n"), "kind": v.get("kind")} for v in row.get("versions") or []],
        "url": row.get("url"),
        "credits": 0,
    }


def create_from_job(job, clip_paths=None):
    """Persist a finished video job as an editable timeline."""
    if not job or job.get("kind") not in ("video", "presenter"):
        return None
    board = job.get("storyboard") or {}
    scenes = []
    paths = list(clip_paths or job.get("scene_clips") or [])
    # A finished movie without cached takes is one playable scene. It already
    # contains any original titles, score and captions. Do not burn them in twice.
    source = _original(job) if not paths or not any(path and Path(path).is_file() for path in paths) else None
    if source:
        paths = [str(source)]
        board = {}
        job = dict(job, hook="", cta="", captions=False, music=False, script="",
                   seconds=job.get("secs") or job.get("seconds"))
    source_scenes = board.get("scenes") or [{
        "n": 1, "duration_s": job.get("seconds") or job.get("secs") or 15,
        "style_directive": job.get("custom_style") or job.get("style_label") or "",
        "source_type": "presenter_avatar" if job.get("kind") == "presenter" else "generated_video",
        "caption_text": job.get("hook") or "", "dialogue": job.get("script") or "",
    }]
    for i, raw in enumerate(source_scenes):
        scene = AS.normalize_scene(raw, i, job.get("ad_style"), board.get("style_directive"))
        clip = paths[i] if i < len(paths) else (paths[-1] if paths else "")
        scene["clip"] = str(clip or "")
        scene["clip_ready"] = bool(clip and Path(clip).is_file())
        scene["prompt"] = raw.get("prompt") or job.get("brief") or ""
        scenes.append(scene)
    pid = "vp-" + uuid.uuid4().hex[:12]
    final = ""
    if job.get("file"):
        from . import creatives
        final = str(creatives.FILES / job["file"])
    row = {
        "id": pid,
        "workspace": job.get("tenant") or _scope(),
        "username": job.get("user") or "",
        "job_id": job.get("id") or "",
        "aspect": job.get("aspect") or board.get("aspect") or "9:16",
        "seconds": job.get("seconds") or job.get("secs") or board.get("seconds") or sum(s["duration_s"] for s in scenes),
        "hook": job.get("hook") or board.get("hook") or "",
        "cta": job.get("cta") or board.get("cta") or "",
        "captions": bool(job.get("captions", True)),
        "caption_style": "centered",
        "music": bool(job.get("music", True)),
        "music_volume": 0.18,
        "sfx": not bool(source),
        "voiceover": board.get("script") or job.get("script") or "",
        "style_directive": board.get("style_directive") or job.get("custom_style") or "",
        "scenes": scenes,
        "final": final,
        "url": f"/api/assistant/creatives/{job['file']}" if job.get("file") else None,
        "versions": [{"n": 1, "kind": "generate", "file": final}],
    }
    with closing(store()) as db:
        # A poll, a worker finishing and two edit tabs can all observe the same
        # completion. Serialize the lookup and insert, never replace saved edits.
        db.execute("BEGIN IMMEDIATE")
        if row["job_id"]:
            existing = _job_row(db, row["workspace"], row["job_id"])
            if existing:
                return public(existing)
        _save(db, row)
    return public(row)


def get(pid):
    with closing(store()) as db:
        return public(_load(db, pid))


def get_raw(pid):
    with closing(store()) as db:
        return _load(db, pid)


def latest():
    with closing(store()) as db:
        hit = db.execute(
            "SELECT data FROM projects WHERE workspace=? ORDER BY updated DESC", (_scope(),)).fetchone()
        return public(json.loads(hit["data"])) if hit else None


def _job_row(db, workspace, job_id):
    from .whitelabel import legacy_id
    for key in dict.fromkeys((job_id, legacy_id(job_id))):
        hit = db.execute(
            "SELECT data FROM projects WHERE workspace=? AND job_id=? ORDER BY updated DESC LIMIT 1",
            (workspace, key)).fetchone()
        if hit:
            return json.loads(hit["data"])
    return None


def by_job(job_id):
    with closing(store()) as db:
        return public(_job_row(db, _scope(), job_id))


def _original(job):
    """Only use the finished asset belonging to this exact server-side job."""
    from . import creatives
    jid, name = job.get("id") or "", job.get("file") or ""
    if not re.fullmatch(r"(?:ad-|hf)[0-9]+", jid):
        return None
    if not re.fullmatch(re.escape(jid) + r"(?:[-_][A-Za-z0-9_-]+)?[.]mp4", name):
        return None
    path = creatives.FILES / name
    try:
        if path.is_file() and not path.is_symlink() and path.stat().st_size:
            return path
    except OSError:
        return None
    return None


def open_for_edit(job_id):
    """An explicit editor open may recover a missing timeline. Never order a render."""
    from . import creative_jobs, tenancy, whitelabel
    tenant = tenancy.current()
    workspace = tenant["id"] if tenant else "owner"
    expected = tenant["id"] if tenant and tenant.get("kind") != "owner" else None
    jobs = creative_jobs._view()
    key = job_id if job_id in jobs else whitelabel.legacy_id(job_id)
    job = jobs.get(key)
    if job and (job.get("tenant") != expected or job.get("id") != key):
        return None
    with closing(store()) as db:
        existing = _job_row(db, workspace, key)
        if existing:
            # Older single-scene projects may have only the original download.
            # Reconnect that missing input without resetting edits or versions.
            scenes = existing.get("scenes") or []
            if (len(scenes) == 1 and not scenes[0].get("clip") and not scenes[0].get("upload")
                    and job and job.get("status") == "done" and (source := _original(job))):
                db.execute("BEGIN IMMEDIATE")
                row = _load(db, existing["id"])
                if row and row.get("scenes") == scenes:
                    row["scenes"][0].update(clip=str(source), clip_ready=True)
                    _save(db, row)
                return public(row)
            return public(existing)
    if (not job or job.get("status") != "done" or job.get("kind") not in ("video", "presenter")
            or not _original(job)):
        return None
    return create_from_job(job)


def owns_export(name):
    """Resolve a finished version only through this workspace's project history."""
    from . import creatives
    match = re.fullmatch(r"(vp-[0-9a-f]{12})-v[0-9]+[.]mp4", name)
    if not match:
        return False
    row = get_raw(match[1])
    path = creatives.FILES / name
    return bool(row and path.is_file() and not path.is_symlink() and any(
        v.get("kind") == "rerender" and v.get("file") == str(path) for v in row.get("versions") or []
    ))


def _renumber(scenes):
    for i, scene in enumerate(scenes):
        scene["n"] = i + 1
    return scenes


def update_scene(pid, index, patch):
    with closing(store()) as db:
        row = _load(db, pid)
        if not row:
            raise KeyError("not found")
        scenes = row["scenes"]
        if index < 0 or index >= len(scenes):
            raise IndexError("no such scene")
        scene = scenes[index]
        for key in ("style_directive", "source_type", "character_ref", "transition", "dialogue",
                    "voiceover", "caption_text", "overlay_text", "sfx", "prompt"):
            if key in patch and patch[key] is not None:
                scene[key] = patch[key] if key in ("source_type", "character_ref", "transition") else _clean(patch[key], 240)
        if "duration_s" in patch or "seconds" in patch:
            scene["duration_s"] = patch.get("duration_s", patch.get("seconds"))
        scene = AS.normalize_scene(scene, index, row.get("style_directive"), scene.get("style_directive"))
        if any(k in patch for k in ("style_directive", "prompt", "source_type", "character_ref", "duration_s", "seconds")):
            scene["dirty"] = True
        scenes[index] = scene
        row["scenes"] = scenes
        _save(db, row)
        return public(row)


def insert_scene(pid, index, scene):
    with closing(store()) as db:
        row = _load(db, pid)
        if not row:
            raise KeyError("not found")
        item = AS.normalize_scene(scene or {}, index, row.get("style_directive"))
        item["clip"] = str((scene or {}).get("clip") or "")
        item["clip_ready"] = bool(item["clip"] and Path(item["clip"]).is_file())
        item["dirty"] = not item["clip_ready"]
        at = max(0, min(len(row["scenes"]), int(index)))
        row["scenes"].insert(at, item)
        row["scenes"] = _renumber(row["scenes"])
        _save(db, row)
        return public(row)


def append_scene(pid, scene):
    row = get_raw(pid)
    if not row:
        raise KeyError("not found")
    return insert_scene(pid, len(row["scenes"]), scene)


def delete_scene(pid, index):
    with closing(store()) as db:
        row = _load(db, pid)
        if not row:
            raise KeyError("not found")
        if len(row["scenes"]) <= 1:
            raise ValueError("A video needs at least one scene.")
        if index < 0 or index >= len(row["scenes"]):
            raise IndexError("no such scene")
        row["scenes"].pop(index)
        row["scenes"] = _renumber(row["scenes"])
        _save(db, row)
        return public(row)


def duplicate_scene(pid, index):
    row = get_raw(pid)
    if not row:
        raise KeyError("not found")
    if index < 0 or index >= len(row["scenes"]):
        raise IndexError("no such scene")
    copy = dict(row["scenes"][index])
    copy["dirty"] = False
    return insert_scene(pid, index + 1, copy)


def reorder(pid, order):
    with closing(store()) as db:
        row = _load(db, pid)
        if not row:
            raise KeyError("not found")
        scenes = row["scenes"]
        if sorted(int(i) for i in order) != list(range(len(scenes))):
            raise ValueError("Reorder must name every scene once.")
        row["scenes"] = _renumber([scenes[int(i)] for i in order])
        _save(db, row)
        return public(row)


def trim_scene(pid, index, seconds):
    return update_scene(pid, index, {"duration_s": seconds})


def attach_upload(pid, index, path, source_type="uploaded_clip", character_ref=""):
    source = source_type if source_type in AS.SOURCE_TYPES else "uploaded_clip"
    with closing(store()) as db:
        row = _load(db, pid)
        if not row:
            raise KeyError("not found")
        if index < 0 or index >= len(row["scenes"]):
            raise IndexError("no such scene")
        scene = row["scenes"][index]
        scene["source_type"] = source
        scene["character_ref"] = str(character_ref or path)[:500]
        scene["upload"] = str(path)
        scene["clip"] = str(path) if source in ("uploaded_clip", "member_real_face") and str(path).lower().endswith((".mp4", ".mov", ".webm")) else scene.get("clip")
        scene["dirty"] = True
        row["scenes"][index] = AS.normalize_scene(scene, index)
        row["scenes"][index]["upload"] = str(path)
        row["scenes"][index]["clip_ready"] = Path(path).is_file()
        row["scenes"][index]["clip"] = scene.get("clip") or ""
        row["scenes"][index]["dirty"] = True
        _save(db, row)
        return public(row)


def update_post(pid, patch):
    with closing(store()) as db:
        row = _load(db, pid)
        if not row:
            raise KeyError("not found")
        for key in ("hook", "cta", "caption_style", "voiceover"):
            if key in patch and patch[key] is not None:
                row[key] = _clean(patch[key], 80)
        for key in ("captions", "music", "sfx"):
            if key in patch and patch[key] is not None:
                row[key] = bool(patch[key])
        if "music_volume" in patch and patch["music_volume"] is not None:
            row["music_volume"] = max(0.0, min(1.0, float(patch["music_volume"])))
        _save(db, row)
        return public(row)


def _still_clip(image, dest, seconds, aspect):
    from .creative_cut import SIZE
    w, h = SIZE.get(aspect, SIZE["9:16"])
    dest = Path(dest)
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", str(image),
         "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
         "-t", f"{float(seconds):.2f}",
         "-vf", f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,fps=30",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(dest)],
        check=True, timeout=60, capture_output=True,
    )
    return dest


def _scene_clip(row, scene, work):
    from . import video_long as VL
    seconds = float(scene.get("duration_s") or 3)
    source = scene.get("source_type")
    upload = scene.get("upload") or ""
    clip = scene.get("clip") or ""
    dest = work / f"scene-{scene['n']}.mp4"
    if source in ("uploaded_image", "member_real_face") and upload and Path(upload).suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
        return _still_clip(upload, dest, seconds, row.get("aspect") or "9:16")
    src = upload if upload and Path(upload).is_file() and Path(upload).suffix.lower() in (".mp4", ".mov", ".webm") else clip
    if not src or not Path(src).is_file():
        raise ValueError(f"Scene {scene['n']} has no clip yet.")
    VL.trim_clip(src, dest, seconds)
    return dest if dest.is_file() else Path(src)


def rerender(pid):
    """ffmpeg-only assembly. Generation credits: 0."""
    from . import ad_finish, video_long as VL
    with closing(store()) as db:
        row = _load(db, pid)
        if not row:
            raise KeyError("not found")
        work = root() / pid
        work.mkdir(parents=True, exist_ok=True)
        clips = [str(_scene_clip(row, scene, work)) for scene in row["scenes"]]
        joined = work / "joined.mp4"
        VL.stitch(clips, joined)
        finished = work / f"v{len(row.get('versions') or []) + 1}.mp4"
        script = " ".join(
            (s.get("caption_text") or s.get("dialogue") or "") for s in row["scenes"]
        ) or row.get("voiceover") or ""
        ad_finish.finish(
            joined, finished, aspect=row.get("aspect") or "9:16", script=script,
            hook=row.get("hook") or "", cta=row.get("cta") or "",
            captions=bool(row.get("captions", True)), music=bool(row.get("music", True)),
            sfx=bool(row.get("sfx", True)), music_volume=row.get("music_volume"), strict=True,
        )
        # Copy into the creatives folder so the existing download route can serve it.
        from . import creatives
        creatives.FILES.mkdir(parents=True, exist_ok=True)
        name = f"{pid}-{finished.name}"
        shutil.copy(finished, creatives.FILES / name)
        row["final"] = str(creatives.FILES / name)
        row["url"] = f"/api/assistant/creatives/{name}"
        row["seconds"] = round(sum(float(s.get("duration_s") or 0) for s in row["scenes"]), 2)
        row.setdefault("versions", []).append({"n": len(row.get("versions") or []) + 1, "kind": "rerender", "file": row["final"]})
        for scene in row["scenes"]:
            scene["dirty"] = False
        _save(db, row)
        out = public(row)
        out["credits"] = 0
        return out


def regenerate_scene(pid, index, generate=None):
    """Regenerate one scene. Untouched scenes keep their cached clips."""
    row = get_raw(pid)
    if not row:
        raise KeyError("not found")
    if index < 0 or index >= len(row["scenes"]):
        raise IndexError("no such scene")
    scene = row["scenes"][index]
    need = MC.scene_credits(scene)
    blocked = MC.gate(need)
    if blocked:
        return blocked
    work = root() / pid
    work.mkdir(parents=True, exist_ok=True)
    if scene.get("source_type") in MC.FREE_SOURCES:
        clip = _scene_clip(row, scene, work)
    elif generate:
        clip = generate(scene)
    else:
        clip = _generate_scene(row, scene, work)
    with closing(store()) as db:
        row = _load(db, pid)
        row["scenes"][index]["clip"] = str(clip)
        row["scenes"][index]["clip_ready"] = Path(clip).is_file()
        row["scenes"][index]["dirty"] = False
        _save(db, row)
    out = rerender(pid)
    out["credits"] = need
    out["regenerated"] = index + 1
    return out


def _generate_scene(row, scene, work):
    """Order one generated scene through the existing video job path."""
    from . import creative_jobs
    prompt = scene.get("prompt") or scene.get("style_directive") or row.get("style_directive") or "Continue the ad."
    job = creative_jobs.start(
        "video", row.get("aspect") or "9:16", prompt, user=row.get("username") or "-",
        sync=True, fallback=False, pro=bool(row.get("workspace") and row.get("workspace") != "owner"),
        seconds=max(5, int(round(float(scene.get("duration_s") or 5)))),
        style="custom", custom_style=scene.get("style_directive") or "custom",
        reference_image=scene.get("character_ref") if str(scene.get("character_ref") or "").startswith("https://") else None,
    )
    if not job or job.get("status") != "done" or not job.get("file"):
        raise RuntimeError((job or {}).get("message") or "That scene didn't finish. The other scenes were kept.")
    from . import creatives
    src = creatives.FILES / job["file"]
    dest = work / f"regen-{scene['n']}.mp4"
    shutil.copy(src, dest)
    return dest


def estimate_edit(pid, index=None):
    row = get_raw(pid)
    if not row:
        raise KeyError("not found")
    if index is None:
        return {"credits": 0, "rerender_credits": 0, "unit": "credits"}
    scene = row["scenes"][int(index)]
    return {"credits": MC.scene_credits(scene), "rerender_credits": 0, "unit": "credits"}


def apply_chat(pid, text):
    """Plain-language timeline edits. Returns the updated public project."""
    blob = str(text or "")
    row = get_raw(pid)
    if not row:
        raise KeyError("not found")
    last = len(row["scenes"]) - 1
    m = re.search(r"\btrim\s+scene\s+(\d+)\s+to\s+(\d+(?:\.\d+)?)\s*(?:s|sec|seconds)?\b", blob, re.I)
    if m:
        trim_scene(pid, int(m.group(1)) - 1, float(m.group(2)))
    if re.search(r"\b(?:real face|my face)\b", blob, re.I):
        target = last if re.search(r"\blast scene\b", blob, re.I) else last
        update_scene(pid, target, {"source_type": "member_real_face", "style_directive": "Member speaking directly to camera"})
        if re.search(r"\badd\b", blob, re.I):
            append_scene(pid, {
                "source_type": "member_real_face",
                "style_directive": "Member speaking directly to camera",
                "duration_s": 4,
                "dialogue": row.get("cta") or "Get started below.",
                "caption_text": row.get("cta") or "GET STARTED BELOW",
            })
    hook = re.search(r"\bhook(?: caption)?\s*(?:to|:)\s*[\"']?(.+?)[\"']?\s*$", blob, re.I)
    if hook:
        update_post(pid, {"hook": hook.group(1)})
    cta = re.search(r"\b(?:cta|call to action)\s*(?:to|:)\s*[\"']?(.+?)[\"']?\s*$", blob, re.I)
    if cta:
        update_post(pid, {"cta": cta.group(1)})
    if re.search(r"\bre-?render\b", blob, re.I) and not re.search(r"\bregenerat", blob, re.I):
        return rerender(pid)
    return get(pid)
