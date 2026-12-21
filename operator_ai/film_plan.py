"""Per-client director's treatment and review checks shared by the studio and agent."""

import random
import re
import secrets

from . import (
    ad_direction,
    ad_research,
    creative_brief,
    creatives,
    film_edit,
    film_direction,
    film_story,
    llm,
    member_context,
    member_method,
)
from .creative_cut import SIZE

SYSTEM = """Direct a finished social commercial. Use the brief as creative direction and approved facts as
the only source for business claims. Respect language and art direction. Find the buyer's concrete obstacle,
demonstrate the mechanism with specific tools, materials and believable motion, close on one action.
If a different concept is requested, change the premise, setting, action and composition, not just copy.
Use the supplied editorial idea only if compatible. No stock office filler, invented proof, testimonials,
scarcity, income figures, guarantees, named people, visible humans, or generated typography.
Return JSON {title,world,style,accent,cta,narration,shots:[{prompt,caption,position}]}.
world (<=220 chars) is a continuity sheet: exact hero object, physical location, light direction and palette.
Each prompt (<=480 chars) is a distinct single take in that world. Specify opening frame, a single motivated
camera move, lens, physical action and ending frame for the next cut. Leave negative space for the caption.
Start on the action, no logo intro. First caption is a specific hook. Keep captions <=8 words, optional
between cuts. position is top or bottom. CTA <=6 words. Narration <=2 words/sec for the whole film.
style is Editorial, Bold or Clean. accent is #rrggbb. Output the requested number of shots exactly."""
IDEAS = (
    (
        "Trace one material back to its origin",
        "Open on a detail of the finished piece",
        "Track backwards to the raw material",
        "Return to the finished piece in use",
    ),
    (
        "A demonstration in real time",
        "Start mid-action on the difficult part",
        "Follow the mechanism at work from the side",
        "Hold on the visible detail that explains it",
    ),
    (
        "A sensory portrait",
        "Begin inside a reflection or silhouette",
        "Move along the surface to reveal scale",
        "Pull clear to show the whole object in context",
    ),
    (
        "A field documentary",
        "Establish the actual environment in a wide view",
        "Observe a single step at eye level",
        "Reframe the result through a foreground object",
    ),
    (
        "A visual puzzle",
        "Isolate a partial shape with a hard side light",
        "Reveal the interlocking parts from overhead",
        "Match the opening shape in a wide reveal",
    ),
)
MOVES = (
    "85mm locked camera, shallow focus shift",
    "24mm low tracking shot",
    "50mm slow dolly in",
    "35mm arc left",
    "100mm macro slide",
    "40mm overhead drift",
    "28mm tilt down",
    "65mm rack focus through foreground",
    "50mm lateral track",
    "85mm slow pull back",
)
BEATS = (
    "Show what starts the process",
    "Isolate the part that changes",
    "Follow the movement to its source",
    "Cut across the direction of travel",
    "Hold on the texture under raking light",
    "Reveal the tool that makes the change",
    "Move through the environment",
    "Find a matching shape",
    "Resolve the movement in the finished object",
    "Return to the opening angle at a new scale",
)


def field(obj, key, n, required=True):
    s = obj.get(key, "")
    if not isinstance(s, str) or len(s) > n or (required and not s.strip()):
        raise ValueError(f"Check {key}. Use {'1' if required else '0'}–{n} characters.")
    return s.strip()


def validate(data):
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("aspect"), str)
        or data.get("aspect") not in SIZE
        or data.get("style") not in ("Editorial", "Bold", "Clean")
    ):
        raise ValueError("Choose a supported format and caption style.")
    p = {
        k: field(data, k, n, k != "narration")
        for k, n in dict(
            title=100, world=240, aspect=5, style=12, accent=7, cta=60, narration=1200
        ).items()
    }
    if not re.fullmatch("#[0-9a-fA-F]{6}", p["accent"]):
        raise ValueError("Choose an accent colour.")
    if "titles" in data:
        p["titles"] = film_direction.validate(data["titles"])
    if "cast" in data:
        p["cast"] = film_story.check_cast(data["cast"])
    shots = data.get("shots")
    if not isinstance(shots, list) or not 2 <= len(shots) <= 12:
        raise ValueError("Choose 2 to 12 scenes.")
    p["shots"] = []
    seen = set()
    for i, s in enumerate(shots, 1):
        if (
            not isinstance(s, dict)
            or type(s.get("seconds")) is not int
            or not (2 if p.get("cast") else 3) <= s["seconds"] <= 15
            or s.get("position") not in ("top", "bottom")
        ):
            raise ValueError(f"Check scene {i} duration and placement.")
        prompt = field(s, "prompt", 500)
        key = re.sub(r"\W", "", prompt.casefold())
        if not key or key in seen:
            raise ValueError(f"Give scene {i} a distinct visual action.")
        seen.add(key)
        shot = dict(
            prompt=prompt,
            seconds=s["seconds"],
            caption=field(s, "caption", 88, False),
            position=s["position"],
        )
        if "cast" in p:
            film_story.check_line(s, shot, i, p["cast"])
        p["shots"].append(shot)
        film_edit.slate(p, shot, i == len(shots))
    if sum(s["seconds"] for s in p["shots"]) < 6:
        raise ValueError("Use at least six seconds across your scenes.")
    if len(creative_brief.one_action_check(p["cta"])["actions"]) > 1:
        raise ValueError("Keep a single call to action.")
    ok, _ = ad_research.preflight(
        {
            "headline": p["title"],
            "cta": p["cta"],
            "vo": p["narration"],
            "bullets": [s["caption"] for s in p["shots"]],
        }
    )
    direction = " ".join([p["world"]] + [s["prompt"] for s in p["shots"]])
    if "cast" in p:
        from . import higgsfield

        extra = " ".join(
            [v["look"] for v in p["cast"]] + [s["line"] for s in p["shots"]]
        )
        direction += " " + extra
        if higgsfield._DENY.search(direction) or higgsfield._STYLE_OF.search(direction):
            raise ValueError(
                "Use original fictional characters without real identities or impersonation."
            )
        if any(len(film_story.prompt(p, s)) > 900 for s in p["shots"]):
            raise ValueError(
                "Shorten the scene or cast descriptions so they fit the render brief."
            )
    if (
        not ok
        or creatives._BANNED.search(direction)
        or not ad_research.preflight({"primary_text": direction})[0]
    ):
        raise ValueError(
            "Remove restricted claims, endorsements or names from the storyboard."
        )
    return p


def prompt(p, s):
    if p.get("cast"):
        return film_story.prompt(p, s)
    return (
        f'{s["prompt"]} Continuity: {p["world"]}. Keep {s["position"]} clear. '
        "Single unbroken take. Realistic optics and physics. No cuts, words, graphics or typography."
    )


def facts_for(user):
    ctx = member_context.get(user, "ad")
    excluded = (ctx.get("client") or {}).get("unverified", [])
    return {
        k: str(v)[:320]
        for k, v in member_context.public(ctx).items()
        if k
        in (
            "business_name",
            "offer",
            "avatar",
            "mechanism",
            "brand_style",
            "tone",
            "niche",
            "audience_language",
            "target_country",
            "pain",
            "objections",
            "result",
            "funnel",
            "deliverables",
            "messaging",
        )
        and k not in excluded
        and v
    }


def draft(user, request, *, saved=None, used=()):
    brief = field(request, "brief", 2400)
    aspect = field(request, "aspect", 5)
    duration = request.get("duration")
    if aspect not in SIZE or type(duration) is not int or not 6 <= duration <= 180:
        raise ValueError("Choose a format and 6–180 seconds.")
    lines = [s.strip() for s in brief.splitlines() if s.strip()]
    shot_max = 15 if duration > 60 else 5
    count = len(lines) if request.get("script") else (duration + shot_max - 1) // shot_max
    if count < 2 or count > 12 or not 3 * count <= duration <= shot_max * count:
        raise ValueError("Use 2–12 lines, with enough seconds available for each.")
    animated = request.get("treatment") == "animation"
    cues = request.get("reference", {}).get("cues", [])
    if animated and not request.get("script"):
        count = max(count, min(len(cues) or round(duration / 4), 12, duration // 3))
    facts = facts_for(user)
    steps = [
        s.strip()
        for s in re.split(r"→|->|[;•\n]", facts.get("mechanism", ""))
        if s.strip()
    ]
    if not request.get("script"):
        # Prefer one shot per action within the chosen runtime and the provider's limits.
        count = max(count, min(len(steps), 12, duration // 3))
    cast_size = film_story.roles(brief) if animated else 0
    if animated and not request.get("script") and duration <= 60:
        count = max(cast_size, count)
        lengths = film_story.beats(duration, count, request.get("reference", {}))
    else:
        lengths = [duration // count + int(i < duration % count) for i in range(count)]
    rng = random.Random(secrets.randbits(96))
    avoid = field(request, "avoid", 900, False)
    identity = film_direction.identity(
        user, facts, brief, avoid, saved=saved, used=used
    )
    choices = [idea for idea in IDEAS if idea[1] not in avoid]
    idea = rng.choice(choices or IDEAS)
    if (
        not request.get("script")
        and not llm.budget_zero()
        and (llm.available() or llm._proxied())
    ):
        try:
            # Only use the selected client's matching market research. Patterns
            # describe the format and angle, never a competitor's wording.
            refs = ad_direction.plan(user).get("references", [])
            from . import market_patterns, audience_locale
            structure = market_patterns.direction(market_patterns.collect(user, brief=brief))
            if structure:
                refs = [{"pattern": structure}, *refs]
            notes = member_method.writer_notes("video", brief)
            out, _ = member_method.writer_chat(
                notes,
                film_story.SYSTEM if animated else SYSTEM,
                dict(
                    customer_language=audience_locale.guidance(*audience_locale.resolve(facts, brief)),
                    continuity=(
                        "Keep spoken words and captions in the audience language. Maintain a consistent subject, "
                        "wardrobe, props and lighting across connected shots. Show the actual work at least once. "
                        "Specify the change in action, camera position and sound at each cut. Avoid generic stock scenes, "
                        "fake dashboards, artificial testimonials and text baked into the generated footage."
                    ),
                    brief=brief,
                    facts=facts,
                    reference_structures=[
                        r["pattern"] for r in refs if r.get("pattern")
                    ][:5],
                    aspect=aspect,
                    duration=duration,
                    shot_count=count,
                    cast_size=cast_size,
                    seconds=lengths,
                    idea=None if animated else idea,
                    timing_hints=request.get("reference", {}),
                    camera_suggestion=identity["direction"],
                    brand_accent=identity["accent"],
                    avoid=avoid,
                ),
                json_mode=True,
                max_tokens=4200,
                temperature=0.85,
            )
            if isinstance(out, dict) and len(out.get("shots", [])) == count:
                for s, t in zip(out["shots"], lengths):
                    s["seconds"] = t
                if animated:
                    if len(out.get("cast") or []) != cast_size or not set(
                        "ABC"[:cast_size]
                    ).issubset({s.get("speaker") for s in out["shots"]}):
                        raise ValueError("Give every character a speaking turn.")
                    out["narration"] = ""
                    for s in out["shots"]:
                        if s.get("line") and not s.get("caption"):
                            s["caption"] = s["line"][:88]
                else:
                    out.pop("cast", None)
                checked = validate(
                    dict(
                        out,
                        aspect=aspect,
                        titles=identity["titles"],
                        accent=identity["accent"],
                        style=identity["style"],
                    )
                )
                if (
                    avoid
                    and checked["shots"][0]["prompt"].casefold() in avoid.casefold()
                ):
                    raise ValueError("The opening repeated the previous film.")
                return checked, "guided" if notes else "writer"
        except Exception as exc:
            from . import swallowed

            swallowed.note("film_plan.draft", exc)
    if animated:
        out = film_story.outline(brief, facts, lengths, rng, avoid)
        if request.get("script"):
            for s, line in zip(out["shots"], lines):
                s.update(prompt=line, line="", speaker="", caption="")
        return validate(
            dict(
                out,
                aspect=aspect,
                style=identity["style"],
                titles=identity["titles"],
                accent=identity["accent"],
            )
        ), "script" if request.get("script") else "outline"
    subject = facts.get("offer") or facts.get("business_name") or lines[0]
    palette = facts.get("brand_style") or rng.choice(
        (
            "early daylight, natural colours and tactile surfaces",
            "hard afternoon sun, warm highlights and long shadows",
            "cool ambient skylight with a single warm practical",
        )
    )
    if not request.get("script") and not facts.get("brand_style"):
        palette = identity["direction"].split(".")[0]
    world = f"{subject[:90]}. {palette[:125]}"
    if not request.get("script"):
        world = f"{subject[:55]}. {brief[:110]}. {palette[:65]}"
    beats = (
        [idea[1]]
        + ([idea[2]] if count > 2 else [])
        + rng.sample(BEATS, max(count - 3, 0))
        + [idea[3]]
    )
    # A confirmed process takes precedence over a generic camera brief.
    # Distribute the steps through the cut, preserving the maker's order.
    details = [""] * count
    if len(steps) > count:
        # A short spot needs the payoff as well as the setup. Spread the selected
        # actions across the entire method, including the final result.
        steps = [steps[round(i * (len(steps) - 1) / (count - 1))] for i in range(count)]
    for i, step in enumerate(steps):
        idx = (
            round(i * (count - 1) / (len(steps) - 1)) if len(steps) > 1 else count // 2
        )
        details[idx] = step[:170]
    if not details[0]:
        details[0] = (facts.get("messaging") or facts.get("pain") or "")[:170]
    if not details[-1]:
        details[-1] = facts.get("deliverables", "")[:170]
    # A sequential demonstration should never ask the camera to reverse the
    # process or start with the finished piece while showing the first step.
    if len(steps) >= 2:
        beats[0] = "Establish the starting conditions in a single clear view"
        beats[-1] = "Hold on the visible result in the same setting"
        for i in range(1, count - 1):
            if details[i]:
                beats[i] = "Isolate the next action and show the change as it happens"
    moves = rng.sample(MOVES, len(MOVES))
    if avoid and not request.get("script"):
        unused = next(
            (move for move in moves if move.casefold() not in avoid.casefold()), None
        )
        if unused:
            moves.remove(unused)
            moves.insert(0, unused)
    shots = []
    for i, t in enumerate(lengths):
        line = (
            lines[i] if request.get("script") else f"{beats[i]}. {moves[i%len(moves)]}."
        )
        if not request.get("script") and not facts.get("brand_style") and i == 0:
            line += " " + identity["direction"]
        if not request.get("script") and details[i]:
            line = f"{line} Focus on {details[i]}."
        shots.append(
            dict(
                prompt=line,
                seconds=t,
                caption=subject[:65] if i == 0 else "",
                position="top" if i == 0 else "bottom",
            )
        )
    cta = facts.get("funnel", "")
    p = dict(
        title=subject[:85],
        aspect=aspect,
        world=world,
        shots=shots,
        titles=identity["titles"],
        style=identity["style"],
        accent=identity["accent"],
        cta=cta
        if len(cta) <= 60 and creative_brief.one_action_check(cta)["ok"]
        else "Learn more",
        narration="",
    )
    return validate(p), "script" if request.get("script") else "outline"


MAX_STORYBOARD_SECONDS = 12 * 15  # This editor supports twelve scenes. Longer films use the chained renderer.


def requested(text):
    """Preserve explicit requests for a single clip, presenter and motion preview."""
    if re.search(
        r"\b(?:presenter|spokesperson|talking head|preview|ugc|single[- ](?:shot|clip)|one (?:shot|clip)|[1-5]\s*-?\s*(?:seconds?|secs?|s))\b",
        text,
        re.I,
    ):
        return False
    return film_story.intent(text) or bool(
        re.search(
            r"\b(?:video ad(?:vert(?:isement)?)?|ad video|multi[- ](?:scene|shot)|full (?:film|commercial)|(?:[6-9]|[1-9]\d)\s*-?\s*(?:seconds?|secs?|s)\s+(?:video|reel))\b",
            text,
            re.I,
        )
    )


def for_chat(turn, sid, user, aspect):
    from . import film_studio

    text = turn.user_text
    from . import video_long
    requested_seconds = video_long.runtime(text)
    duration = max(6, min(MAX_STORYBOARD_SECONDS, requested_seconds or 15))
    turn.step(sid, label="Planning the video storyboard", status="running")
    client = member_context.FOR_CLIENT.get() or ""
    try:
        if re.fullmatch(
            r"\s*(?:make|create|generate|render)(?: me)? (?:a |an |the )?video ad[.! ]*",
            text,
            re.I,
        ) and not facts_for(user).get("offer"):
            raise ValueError(
                "Add the offer and a visual brief to start your film. Nothing was charged."
            )
        from . import ad_styles
        f = film_studio.create(
            user,
            dict(
                brief=text,
                duration=duration,
                aspect=aspect,
                style=ad_styles.infer(text),
                match_timing=requested_seconds is None,
                match_format=not re.search(
                    r"\b(?:9:16|16:9|1:1|square|landscape|vertical|wide|horizontal|portrait)\b",
                    text,
                    re.I,
                ),
            ),
        )
    except (ValueError, LookupError) as exc:
        turn.step(sid, label="Check your film brief", status="blocked")
        turn.say(str(exc))
        turn.emit(
            {
                "t": "card",
                "kind": "film_plan",
                "client": client,
                "film": "",
                "title": "Open film studio",
            }
        )
        return dict(
            tool="creative",
            kind="video",
            status="unavailable",
            message=str(exc),
            final=True,
        )
    duration = sum(s["seconds"] for s in f["plan"]["shots"])
    msg = f"Saved a {duration}-second storyboard with {len(f['plan']['shots'])} scenes. Review the shots and cost before rendering. No footage has been ordered."
    if f.get("reference", {}).get("status") == "unavailable":
        msg += " TikTok didn't provide reference details. Review the draft against your example before ordering."
    if f["plan"].get("cast"):
        msg += (
            " Edit the cast and lines, then enable dialogue if you want spoken audio."
        )
    turn.step(sid, label="Storyboard saved", status="done")
    turn.emit(
        {
            "t": "card",
            "kind": "film_plan",
            "client": client,
            "film": f["id"],
            "title": f["plan"]["title"],
        }
    )
    turn.say(msg)
    return dict(
        tool="creative", kind="video", status="planned", message=msg, final=True
    )
