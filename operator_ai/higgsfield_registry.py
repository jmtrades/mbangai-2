"""Public API contract snapshot. Catalogue names never enter a member response."""
from __future__ import annotations

import json
import logging
import math
import re
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).parent
LOG = logging.getLogger(__name__)


def _read(name):
    try:
        return json.loads((ROOT / name).read_text(encoding="utf-8"))
    except (ValueError, OSError):
        LOG.error("Creative configuration unavailable: %s", name)
        return {}


def validate(data, prices, approvals):
    if not isinstance(data, dict) or not isinstance(data.get("catalogue"),list) or not isinstance(data.get("endpoints"),list):
        LOG.error("Creative contracts unavailable")
        return {}
    catalogue = {}
    for item in data["catalogue"]:
        if not isinstance(item, dict) or not all(isinstance(item.get(k),str) for k in ("kind","id")):
            continue
        key=(item["kind"],item["id"])
        catalogue[key]=item.get("routes",[]) if key not in catalogue else []
    entries = {}
    modes = set()
    for index, row in enumerate(data.get("endpoints", [])):
        try:
            path, kind = row["path"], row["kind"]
            key = "higgsfield:" + path
            mode = (kind,row.get("mode"))
            table = approvals["quoted_models" if row["quote_required"] else "models"][key]
            price = prices["models"][key]
            if not (row["member_enabled"] is True and row["id"] in catalogue[kind,row["catalogue_id"]]
                    and path == "/" + row["id"] and re.fullmatch(r"/[a-z0-9./_-]+", path) and ".." not in path
                    and path not in entries and key == row["pricing_key"] and kind in table["purpose"]
                    and price["verification"]["verified"] is True and price["verification"]["source"].startswith("https://")
                    and price["unit"]=="job" and price["provider"]=="higgsfield"
                    and price["per_unit"]==row["usd_max"] and 0 < table["max_cost_usd"]<=80
                    and row["poll"] in data["polling"] and row["source"].startswith("https://docs.higgsfield.ai/")
                    and row["output"]=={"video":"video.url","image":"images[].url"}[kind]
                    and row["capabilities"] and len(row["capabilities"])<=24 and isinstance(row["rank"], int)
                    and ("mode" not in row or mode not in modes)
                    and set(row["required"])<=set(row["fields"]) and set(row["roles"].values())<=set(row["fields"])
                    and all(isinstance(f,dict) and f.get("type") for f in row["fields"].values())
                    and row["rate_usd"]>0 and 1<=row["max_units"]<=15):
                raise ValueError
            if row["quote_required"] and (table["max_cost_usd"]!=price["per_unit"] or
                    table["est_usd"]!=price["per_unit"] or table["confirmation"]!="exact_quote"):
                raise ValueError
            entries[path]=row
            modes.add(mode)
        except (KeyError, TypeError, ValueError, AttributeError):
            LOG.error("Disabled inconsistent creative contract at position %d", index)
    return entries


DATA = _read("higgsfield_models.json")
ENTRIES = validate(DATA, _read("ai_pricing.json"), _read("media_approval.json"))
MODES = {(r["kind"], r["mode"]):path for path,r in ENTRIES.items() if r.get("mode")}


def _https(url):
    parsed = urlsplit(str(url))
    if parsed.scheme != "https" or not parsed.hostname or parsed.username is not None or re.search(r"\s",url):
        raise ValueError("Choose a secure media file.")
    return url


def duration(row, requested):
    f = row["fields"]["duration"]
    valid = [int(x) for x in f.get("enum",[]) if 3<=int(x)<=row["max_units"]]
    seconds = max(3,int(requested))
    if valid:
        return min(valid,key=lambda x:abs(x-seconds))
    return max(int(f.get("min",3)),min(row["max_units"],seconds))


def approved_image_settings(row):
    """The standing prices cover these exact settings. Unknown tiers need a new approval."""
    from . import media_approval
    approval = (media_approval.record() or {}).get("models", {}).get(row["pricing_key"]) or {}
    params = approval.get("params") or {}
    if (params.get("resolution"), params.get("quality")) != ("2k", "high"):
        raise ValueError("Image pricing changed. Review the order again.")
    return {"resolution": params["resolution"], "quality": params["quality"]}


def adapt(path, prompt, options):
    row = ENTRIES[path]
    fields, roles = row["fields"],row["roles"]
    if not isinstance(prompt,str) or not prompt.strip():
        raise ValueError("Add a scene description.")
    body = {"prompt":prompt}
    if "duration" in fields:
        body["duration"] = duration(row, options.get("duration",5))
    if "aspect_ratio" in fields:
        ratios = fields["aspect_ratio"].get("enum", [])
        aspect = options.get("aspect_ratio","9:16")
        if ratios and aspect not in ratios:
            def distance(a):
                x,y=map(int,a.split(":"))
                return abs(x/y - (0.8 if aspect=="4:5" else 1))
            aspect=min((x for x in ratios if ":" in x),key=distance)
            LOG.info("Mapped unsupported placement to %s", aspect)
        body["aspect_ratio"]=aspect
    if "resolution" in fields:
        allowed = fields["resolution"]["enum"]
        res = options.get("resolution")
        if res not in allowed:
            res=next((r for r in ("1080p","2k","4k","720p") if r in allowed),allowed[0])
        body["resolution"]=res
    if "quality" in fields:
        body["quality"]="high"
    if row["kind"] == "image" and not row["quote_required"]:
        # The ordinary owner ladder requests 4K. A quoted member image edit
        # uses the standing image approval even when that ladder supplies settings.
        approved = approved_image_settings(row)
        if body["resolution"] != approved["resolution"]:
            LOG.info("Using approved image resolution for %s", path)
        body.update(resolution=approved["resolution"], quality=approved["quality"])
    if "enhance_prompt" in fields:
        body["enhance_prompt"]=False
    if "multi_shots" in fields:
        body["multi_shots"]=options.get("multi_shots") is True
    if "sound" in fields:
        # The standing member video price covers a silent clip. Presenter orders
        # specify sound explicitly and are charged against their separate binding.
        default_sound = "off" if row.get("mode") in ("std","std_i2v") else "on"
        body["sound"]="off" if options.get("sound",default_sound)=="off" else "on"
    if "generate_audio" in fields:
        body["generate_audio"]=options.get("sound")!="off"
    if "mode" in fields and "pro" in fields["mode"].get("enum",[]):
        body["mode"]="pro"
    for role, neutral in (("start","image_url"),("end","last_image_url"),("references","image_urls"),
                          ("videos","video_urls"),("audio","audio_url"),("audio_tracks","audio_urls")):
        value=options.get(neutral)
        if value and role in roles:
            name=roles[role]
            if fields[name]["type"]=="array":
                if not isinstance(value,list) or not 1<=len(value)<=int(fields[name].get("max_items",1)):
                    raise ValueError("Check the number of reference files.")
                body[name]=[_https(x) for x in value]
            else:
                body[name]=_https(value)
    needed=set(row["required"])
    cap=row["capabilities"][0]
    if cap in ("animate","keyframes"):
        needed.add(roles["start"])
    if cap=="keyframes":
        needed.add(roles["end"])
    if cap=="reference" and not (body.get("image_urls") or body.get("video_urls")):
        raise ValueError("Choose a reference first.")
    if needed.difference(body) or set(body).difference(fields):
        raise ValueError("Missing required creative inputs.")
    for k,value in body.items():
        spec=fields[k]
        if (spec.get("enum") and str(value) not in spec["enum"]) or (spec.get("length") and len(value)>spec["length"]):
            raise ValueError("Unsupported creative setting.")
    return body


def quote(path, seconds=1):
    """Price in whole existing credit-book units, rounded up against the baseline USD rate."""
    from . import media_credits
    row = ENTRIES[path]
    video=row["kind"]=="video"
    count=duration(row,seconds) if video else 1
    amount=round(row["rate_usd"]*count,6)
    four="/4k/" in path
    action=("video_4k" if four else "video_1080p") if video else "image"
    qty=count if four else max(count, math.ceil(amount/(.1071 if video else .1) - 1e-8))
    credits=media_credits._cost(action,qty,450 if four else 100 if video else 140)
    return {"credits":credits,"usd":amount,"units":count,"action":action,"qty":qty}


def requests_audio(text):
    text = str(text or "").lower()
    if re.search(r"\b(?:silent|muted|(?:no|without) (?:native )?(?:audio|sound))\b", text):
        return False
    return bool(re.search(r"\b(?:native audio|dialogue scene|sound effects|with sound)\b", text))


def ranking(kind, capability, seconds, aspect, *, premium=False, with_audio=False, video_input=False):
    matches=[]
    for path,row in ENTRIES.items():
        if kind!=row["kind"] or capability not in row["capabilities"]:
            continue
        if not premium and row["quote_required"]:
            continue
        # Capability in the catalogue does not imply permission to order it.
        # Standard sound is bound to the separate presenter approval.
        if with_audio and ("native_audio" not in row["capabilities"] or
                           row.get("mode") in ("std", "std_i2v") or
                           not {"sound", "generate_audio"}.intersection(row["fields"])):
            continue
        if kind=="video" and duration(row,seconds)!=seconds:
            continue
        ratios=row["fields"].get("aspect_ratio",{}).get("enum",[])
        if ratios and aspect not in ratios:
            continue
        # Only a dedicated, explicitly priced video-input contract. Optional
        # video-conditioning tariffs on mixed-media routes are not inferred.
        if ("video_urls" in row["required"]) != video_input:
            continue
        matches.append(path)
    return sorted(matches,key=lambda x: (not ENTRIES[x].get("mode"),ENTRIES[x]["rate_usd"],ENTRIES[x]["rank"]))


def choose(kind, text, seconds, aspect, has_frame=False):
    """Return a list only for an explicit advanced request. Regular ads retain the locked route."""
    text=str(text or "").lower()
    with_audio = kind == "video" and requests_audio(text)
    cap="static" if kind=="image" else "animate" if has_frame else "text_video"
    if kind=="video" and re.search(r"\b(4k|2160p|uhd)\b",text):
        preference=("kling-video/v3.0/4k/",)
    elif kind=="video" and re.search(r"\b(cinematic commercial|cinema quality|premium video|dolly|orbit|crash zoom|fpv)\b",text):
        preference=("kling-video/v3.0/pro/","bytedance/seedance-2.5/","alibaba/wan-3.0-prime/")
    elif kind=="video" and re.search(r"\b(fast preview|quick draft|rough cut)\b",text):
        preference=("kling-video/v3.0-turbo/","kling-video/v4.5-preview/")
    elif kind=="video" and re.search(r"\b(product film|live.action commercial|narrative film|character animation|premium commercial)\b",text):
        preference=("alibaba/happy-wan-prime/","bytedance/seedance-2.5/","alibaba/happy-horse/")
    elif with_audio:
        preference=("alibaba/wan-3.0-prime/","bytedance/seedance-2.0/","kling-video/v3.0/pro/")
    elif kind=="image" and re.search(r"\b(editorial illustration|illustrated ad|graphic illustration|line drawing)\b",text):
        preference=("recraft/v4.1/pro/","recraft/v4.1/utility/pro/","z-image/")
    else:
        return []
    paths=ranking(kind,cap,seconds,aspect,premium=True,with_audio=with_audio)
    best=[p for slug in preference for p in paths if p[1:].startswith(slug)]
    if not best or "/4k/" in best[0]:
        return best
    # Offer an equivalent route only when it can deliver the same format within the initial quote.
    features=set(ENTRIES[best[0]]["capabilities"]) & {"native_audio"}
    ceiling=quote(best[0],seconds)["credits"]
    options=list(dict.fromkeys(best+paths))
    return [p for p in options if features.issubset(ENTRIES[p]["capabilities"]) and
            quote(p,seconds)["credits"]<=ceiling]
