"""Original animated stories. A reference contributes format and pacing, never source media."""

import json
import math
import re
from urllib.parse import urlsplit

from . import link_reader, voice

_URL = re.compile(r"https?://[^\s<>\[\]\"']+", re.I)
_TIKTOK = re.compile(
    r"https://(?:(?:www|vm|vt|m)\.)?tiktok\.com/(?:@[^/\s]+/video/\d+|(?:t/)?[a-zA-Z0-9_-]+)(?:/|\?|$)",
    re.I,
)
_ANIM = re.compile(
    r"\b(?:animated (?:video|reel|ad|commercial|story|characters?|dialogue|short|film|skit|conversation)|(?:2d|3d|character|cartoon|clay|stop[- ]motion|anime) (?:animated|animation|story|characters?|film|short|video|ad)|animations?|cartoons?|claymation|anime|fictional characters?|talking (?:animals?|characters?))\b",
    re.I,
)
_VISUAL = re.compile(
    r"\b(?:videos?|reels?|films?|tiktoks?|shorts?|animations?|animated (?:story|ads?|skit)|commercials?)\b",
    re.I,
)
_CREATE = re.compile(
    r"\b(?:create|make|produce|build|generate|render|film|turn|give me|want|need|animate)\b",
    re.I,
)
_SKIP = re.compile(
    r"\b(?:scripts?|outlines?|storyboards? only|hooks? only|copy only|transcribe|summari[sz]e|critique|audit|review|publish|schedule|upload|run (?:ads|campaigns)|campaign|ad account|connect|analytics|spend|how (?:to|can i|do i)|do not|don.t)\b",
    re.I,
)
_SHORT = re.compile(
    r"\b(?:single[- ](?:shot|clip)|one (?:shot|clip)|[1-5]\s*-?\s*(?:seconds?|secs?|s)|(?:motion|quick) preview|talking head|presenter|spokesperson|ugc)\b",
    re.I,
)
_STORY = re.compile(
    r"\b(?:dialogue|back[- ]and[- ]forth|animated|characters?|skit|story[- ]?driven|storytelling|multi[- ]?scene|short film|cartoon|animation|story ad)\b",
    re.I,
)
STYLES = ("auto", "cinematic", "animation", "3d_animated_story", "ugc_presenter",
          "hybrid_story_to_lifestyle", "cinematic_product_demo", "podcast_interview",
          "fast_cut_montage", "custom")
VOICES = voice.STOCK_VOICES


def link(text):
    for token in _URL.findall(text):
        u = token.rstrip(".,!?;:)]}")
        if _TIKTOK.match(u):
            return u
    return ""


def intent(text):
    """Explicit multi-scene creation outranks browsing, ad copy and social publishing."""
    from . import dm_reply   # v5 P0-2: a pasted message never orders a film
    words = _URL.sub(" ", dm_reply.own_words(text))
    if _SKIP.search(words) or _SHORT.search(words) or not _CREATE.search(words):
        return False
    if link(text) and re.search(
        r"\b(?:like this|similar to|one like|one of these|inspired by)\b", words, re.I
    ):
        return True
    if not (_VISUAL.search(words) or _ANIM.search(words)):
        return False
    return bool(
        link(text)
        or _ANIM.search(words)
        or _STORY.search(words)
        or re.search(r"\b(?:[6-9]|[1-9]\d)\s*-?\s*(?:seconds?|secs?|s)\b", words, re.I)
    )


def _public(url, suffix):
    u = urlsplit(url)
    return (
        u.scheme == "https"
        and (u.hostname == suffix or (u.hostname or "").endswith("." + suffix))
        and not u.username
        and not u.password
        and u.port in (None, 443)
    )


def _cues(video):
    """Only extract cue times. Caption text is never returned to the writer."""
    try:
        subs = video.get("subtitleInfos") or []
        url = subs[0].get("Url", "") if subs else ""
        if (
            not url
            or not _public(url, "tiktokcdn.com")
            and not _public(url, "tiktokcdn-eu.com")
            and not _public(url, "tiktok.com")
        ):
            return []
        resp = link_reader.get(url, timeout=4, max_bytes=64000)
        if resp.status != 200 or not _public(resp.url, urlsplit(url).hostname):
            return []
        cues = re.findall(r"(?m)^(\d{2}):(\d{2}):(\d{2})[.,](\d{3})\s+-->", resp.text)[
            :120
        ]
        return [
            round(int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000, 2)
            for h, m, s, ms in cues
        ]
    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        link_reader.LinkError,
    ):
        return []


def reference(text):
    url = link(text)
    if not url:
        return {}
    if link_reader._net_off():
        return {"status": "unavailable"}
    try:
        resp = link_reader.get(url, timeout=5, max_bytes=1_800_000)
        if resp.status == 200 and _public(resp.url, "tiktok.com"):
            m = re.search(
                r'<script[^>]*id=["\']__UNIVERSAL_DATA_FOR_REHYDRATION__["\'][^>]*>(.*?)</script>',
                resp.text,
                re.S,
            )
            if m:
                item = json.loads(m[1])["__DEFAULT_SCOPE__"]["webapp.video-detail"][
                    "itemInfo"
                ]["itemStruct"]
                v = item["video"]
                seconds = float(v["duration"])
                w, h = int(v["width"]), int(v["height"])
                if 1 <= seconds <= 10800 and min(w, h) > 0:
                    cues = [x for x in _cues(v) if 0 <= x < seconds]
                    animated = bool(
                        re.search(
                            r"#(?:ai)?(?:animation|animated|cartoon|claymation)|#3danimation",
                            str(item.get("desc", "")),
                            re.I,
                        )
                    )
                    return dict(
                        status="metadata",
                        seconds=round(seconds),
                        aspect="9:16" if h > w else "16:9" if w > h else "1:1",
                        animated=animated,
                        cues=cues,
                    )
    except (
        ValueError,
        TypeError,
        KeyError,
        OverflowError,
        AttributeError,
        RecursionError,
        link_reader.LinkError,
    ):
        pass
    return {"status": "unavailable"}


def prepare(body):
    """Read public format hints once, keeping explicit creative choices in control."""
    text = body.get("brief")
    mode = body.get("treatment", "auto")
    from . import ad_styles
    style = ad_styles.resolve(body.get("style") or mode, body.get("custom_style"), text)
    if style:
        mode = ad_styles.spec(style)["treatment"]
        body = dict(body, style=style, treatment=mode if mode in ("auto", "cinematic", "animation") else "auto")
        mode = body["treatment"]
    if (
        mode not in ("auto", "cinematic", "animation")
        or not isinstance(text, str)
        or not 1 <= len(text.strip()) <= 2400
    ):
        raise ValueError(
            "Add a film brief of up to 2,400 characters and choose a visual style."
        )
    ref = reference(text) if not body.get("script") else {}
    clean = text.strip() if body.get("script") else _URL.sub(" ", text).strip()
    animated = (
        mode == "animation"
        or mode == "auto"
        and (bool(_ANIM.search(clean)) or ref.get("animated", False))
    )
    result = dict(
        body,
        brief=clean or "Create an original film for the selected offer.",
        treatment="animation" if animated else "cinematic",
    )
    if ref:
        result["reference"] = ref
        if ref.get("seconds") and body.get("match_timing") is True:
            result["duration"] = max(6, min(180, ref["seconds"]))
        if ref.get("aspect") and body.get("match_format") is True:
            result["aspect"] = ref["aspect"]
    else:
        result.pop("reference", None)
    return result


def roles(text):
    return (
        3
        if re.search(
            r"\b(?:(?:3|three|third)[- ](?:speakers?|roles?|voices?|characters?|people|friends?|actors?)|trio)\b",
            text,
            re.I,
        )
        else 2
    )


def beats(duration, count, ref):
    """Choose legal cuts near speech starts. Long pauses still need visual coverage."""
    cues = [t * duration / ref["seconds"] for t in ref.get("cues", []) if t > 0]
    if len(cues) < 2:
        return [duration // count + int(i < duration % count) for i in range(count)]
    # A cut can land between lines or inside a long silence. Avoid splitting
    # a rapid exchange just to make all shots the same length.
    from functools import lru_cache

    @lru_cache(None)
    def best(start, left):
        if left == 1:
            return 0, [duration - start]
        options = []
        for length in range(2, 6):
            end = start + length
            if not 2 * (left - 1) <= duration - end <= 5 * (left - 1):
                continue
            following, tail = best(end, left - 1)
            distance = min(abs(t - end) for t in cues)
            penalty = min(distance, 1.5) + 0.07 * (length - duration / count) ** 2
            options.append((following + penalty, [length] + tail))
        return min(options)

    return best(0, count)[1]


SYSTEM = """Direct an original character-driven animated short for this client's offer. Respect the requested visual medium and art direction.
The cast must be invented adult animation characters. No real people, celebrities, borrowed characters, impersonation, testimonials,
income or performance claims. Use only approved facts for business details. Use the requested number of shots exactly.
Return JSON {title,world,cta,cast:[{look,voice},{look,voice}],shots:[{prompt,caption,position,speaker,line}]}.
world <=220 chars specifies animation craft, location, key prop, lighting and screen direction.
Each look <=82 chars uniquely identifies a fictional character by silhouette, palette and clothing. Choose distinct stock voices from eve,ara,rex,sal,leo.
Use exactly the requested cast_size. Use A, B and, only for a third character, C as identifiers. Preserve appearance, eyelines, screen direction and prop state across cuts.
Build a fresh premise for this business. Start in the middle of an interesting problem. Let one character challenge the other.
Show the unexpected solution in action. Finish on a visual callback and one very specific invitation. No generic sales banter.
For each scene write a different self-contained prompt <=320 chars describing blocking, a camera move and a physical change.
Use one speaker from the cast per shot and one natural line of at most two words per second. Use empty speaker and line for a silent reaction.
Use at least one speaking turn for each character. Cut to a listener reaction. Alternate close shots with an over-the-shoulder demonstration. Only include characters in the frame when needed. No words drawn into the footage. Keep dialogue human, compact and specific. Do not draw false product evidence or dashboards.
Caption <=7 words, use the line itself or a concise subtitle. Position top or bottom. CTA <=6 words.
Reference cue times are speech rhythms, not shot boundaries. Do not recreate any existing scene, character or dialogue."""


def check_cast(raw):
    if not isinstance(raw, list) or len(raw) not in (2, 3):
        raise ValueError("Set two or three fictional character descriptions.")
    result = []
    for entry in raw:
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("look"), str)
            or not 1 <= len(entry["look"].strip()) <= 82
            or entry.get("voice") not in VOICES
        ):
            raise ValueError(
                "Give each character a look of up to 82 characters and a stock voice."
            )
        result.append({"look": entry["look"].strip(), "voice": entry["voice"]})
    if any(
        len({c[key].casefold() for c in result}) != len(result)
        for key in ("voice", "look")
    ):
        raise ValueError("Use distinct descriptions and voices for each character.")
    return result


def check_line(s, shot, i, cast):
    speaker = s.get("speaker", "")
    line = s.get("line", "")
    if (
        not isinstance(line, str)
        or len(line) > 100
        or speaker not in ("", *"ABC"[: len(cast)])
        or bool(speaker) != bool(line.strip())
        or (speaker and not voice.speakable(line))
    ):
        raise ValueError(
            f"Choose a speaker and a line or leave both empty in scene {i}."
        )
    if len(line.split()) > math.floor(shot["seconds"] * 2.5):
        raise ValueError(
            f"Shorten the line in scene {i} to {int(shot['seconds']*2.5)} words."
        )
    if len(shot["prompt"]) > 320:
        raise ValueError(
            f"Shorten scene {i} to 320 characters so the cast descriptions fit."
        )
    shot.update(speaker=speaker, line=line.strip())


def prompt(p, s):
    cast = " ".join(f"{key}: {c['look']}. " for key, c in zip("ABC", p["cast"]))
    who = s.get("speaker")
    beat = f"{who} speaks naturally." if who else "Silent reaction beat."
    return (
        f"Animation. {cast}{p['world']}. {s['prompt']} "
        f"{beat} One take. Keep {s['position']} clear."
    )


def _premise(brief, facts, product, avoid):
    """Select an editable blocking exercise when no writer can produce a full script."""
    # Prefer an explicit subject over the account's usual business.
    context = brief.lower()
    if not re.search(
        r"\b(?:fragrance|scent|perfume|parfum|cologne|aroma|pottery|woodturning|ceramics?|workshop|software|app|website|landing page)\b",
        context,
    ):
        context += " " + (product + " " + facts.get("niche", "")).lower()
    if re.search(r"\b(?:fragrance|scent|perfume|parfum|cologne|aroma)\b", context):
        return (
            "Dusk at a perfumer's bench, amber vials and white blotters. Use changing reflections to mark time.",
            "Discover the fragrance",
            [
                (
                    "A reaches to discard a blotter. B catches its tip. Macro push to the paper snagged between two fingers.",
                    "A",
                    "This one goes.",
                ),
                (
                    "B quietly flips a tiny brass hourglass. Close on the grains falling against blue dusk.",
                    "B",
                    "Wait. Smell it later.",
                ),
                (
                    "A holds up two identical strips, one in each hand. Cut to B lifting one eyebrow.",
                    "A",
                    "They smell the same.",
                ),
                (
                    "B slips one strip under a glass bell and leaves the other exposed. Slide across the bench.",
                    "B",
                    "Give this one air.",
                ),
                (
                    "A cracks a window. The loose blotter flutters. Follow a curtain billowing into the room.",
                    "A",
                    "How long?",
                ),
                (
                    "The last grain falls. An amber pool of lamplight replaces the sun on the bench.",
                    "",
                    "",
                ),
                (
                    "B lifts the bell and passes the first strip to A. Push in for a tiny nose wrinkle.",
                    "B",
                    "Try the first.",
                ),
                (
                    "A smells the exposed strip. A smile creeps in as the hand freezes. Close across the wrist.",
                    "A",
                    "Hang on.",
                ),
                (
                    "B brings the waste bin into frame with a teasing glance. The camera settles on A.",
                    "B",
                    "Still throwing it away?",
                ),
                (
                    "A shields the strip and gently slides the bin off the table. Reverse angle.",
                    "A",
                    "Absolutely not.",
                ),
                (
                    "A places the saved strip around a plain amber vial. Follow the curl as it springs open.",
                    "A",
                    "This one stays.",
                ),
                (
                    "Return to the opening angle. B catches the same strip, this time to offer it forward.",
                    "B",
                    "Your turn. Take a moment.",
                ),
            ],
        )
    if not re.search(
        r"\b(?:software|app|website|landing page)\b", context
    ) and re.search(
        r"\b(?:pottery|woodturning|ceramics?|workshop|craft|clay|designers?|makers?|studio)\b",
        context,
    ):
        return (
            "Workshop before opening time. A marked workbench, sawtooth window light and one revolving display plinth.",
            "Explore the workshop",
            [
                (
                    "A hastily covers a handmade piece with both hands. Dolly from the turning plinth to A.",
                    "A",
                    "Don't look yet.",
                ),
                (
                    "B crouches until eye level with the plinth and tilts sideways. Low angle.",
                    "B",
                    "Why hide that side?",
                ),
                (
                    "A slowly uncovers the piece. Framed between two fingertips is a tiny uneven edge.",
                    "A",
                    "I slipped right here.",
                ),
                (
                    "B turns the display by a quarter turn. A white highlight moves across the edge.",
                    "B",
                    "Follow the light.",
                ),
                (
                    "A turns it back and forth. A shadow stretches across the bench. Over the shoulder.",
                    "A",
                    "There?",
                ),
                (
                    "B slides a sheet of white card behind the piece, isolating the silhouette. Push closer.",
                    "B",
                    "Just there.",
                ),
                (
                    "A traces the edge in the air. Focus follows the moving fingertip.",
                    "A",
                    "It makes a curve.",
                ),
                (
                    "The display turns against the card. Macro on the changing crescent of light.",
                    "",
                    "",
                ),
                (
                    "B draws a matching curve in dust on the bench with a knuckle. Overhead.",
                    "B",
                    "Could you repeat it?",
                ),
                (
                    "A takes a fresh piece of material. Cut in on a deliberate grip.",
                    "A",
                    "Let me try.",
                ),
                (
                    "A sets a second study beside the first, edges aligned. Pull back as daylight floods in.",
                    "A",
                    "Same move, different shape.",
                ),
                (
                    "A starts to cover the work again. B nudges the plinth towards the open door instead.",
                    "B",
                    "Let them see both.",
                ),
            ],
        )
    if (
        re.search(
            r"\b(?:ads?|campaigns?|marketing|sales|shop|software|app|online|website|landing page)\b",
            context,
        )
        or "toppling pile" in avoid
    ):
        return (
            "After hours in a design booth. Cobalt pools of light, a desk monitor with abstract shapes and a ticking mechanical timer.",
            "Review your first step",
            [
                (
                    "A slams a mechanical timer next to a glowing monitor. Snap focus to B's startled glance.",
                    "A",
                    "You have three seconds.",
                ),
                (
                    "B looks from a jumble of unlabeled tiles to the timer. Short push over A's shoulder.",
                    "B",
                    "Where do I start?",
                ),
                (
                    "A stops the timer mid-tick. Punch in on a raised eyebrow reflected in glass.",
                    "A",
                    "That's the problem.",
                ),
                (
                    "B shifts a single coloured tile ahead of the others. Overhead sweep from desk to screen.",
                    "B",
                    "What if this leads?",
                ),
                (
                    "A slides a second tile into view. Tilt to B shaking their head.",
                    "A",
                    "And this?",
                ),
                (
                    "B covers the second tile with a palm. Low angle past the brass timer.",
                    "B",
                    "Save that for later.",
                ),
                (
                    "A drags the spare shapes aside, leaving one strong shape in the centre. Screen glow brightens.",
                    "A",
                    "Ready?",
                ),
                (
                    "The timer resets. Close-up of the red hand jumping back to the pin.",
                    "",
                    "",
                ),
                (
                    "B pulls the chair back and squints at the reduced layout. Dolly back with the chair.",
                    "B",
                    "Again. From back here.",
                ),
                (
                    "A releases the clock. Cut across the table to a single coloured reflection.",
                    "A",
                    "Go.",
                ),
                (
                    "B touches the matching tile at once. Pan back to the ticking hand.",
                    "B",
                    "This one.",
                ),
                (
                    "Return to the initial angle. A slides the timer to B with an amused half-smile.",
                    "A",
                    "Now try yours.",
                ),
            ],
        )
    return None


def outline(brief, facts, lengths, rng, avoid=""):
    """A deliberately editable, silent-by-default fallback when the writer is offline."""
    look_a, look_b = rng.choice(
        [
            (
                "Tall adult artist in a paprika apron, black curls, oval spectacles",
                "Short adult designer, silver bob, teal jacket, square glasses",
            ),
            (
                "Adult with a mustard jacket and long dark braid, angular silhouette",
                "Stocky adult in a violet pullover and round lime frames",
            ),
            (
                "Lanky adult in blue coveralls, cropped ginger hair",
                "Adult with coiled hair in two buns, sunflower yellow hoodie",
            ),
        ]
    )
    aesthetic = next(
        (
            v
            for k, v in (
                ("clay", "Clay stop motion"),
                ("anime", "Hand-drawn anime"),
                ("2d", "Flat ink animation"),
                ("puppet", "Felt puppets"),
            )
            if k in brief.lower()
        ),
        "Stylized 3D animation",
    )
    product = (facts.get("offer") or facts.get("business_name") or brief)[:48]
    steps = [
        x.strip()[:65]
        for x in re.split(r"→|->|[;•\n]", facts.get("mechanism", ""))
        if x.strip()
    ]
    setting = rng.choice(
        [
            "tilted drafting table under a warm task lamp",
            "sunlit studio with a cork board",
            "miniature workshop with a long blue counter",
        ]
    )
    beats = [
        (
            "A catches a toppling pile of paper prototypes. Push into a worried sideways glance.",
            "A",
            "What did I miss?",
        ),
        (
            "B plucks the smallest card from the bottom. Arc to the blank space left behind.",
            "B",
            "Where does it start?",
        ),
        (
            "A points to three competing paths on a physical model. Overhead detail, fingers pause.",
            "A",
            "I gave them three choices.",
        ),
        (
            "B folds two paths under, leaving one. Follow the fold in profile.",
            "B",
            "Try one clear choice.",
        ),
        (
            "A nudges a paper token down the single track. Track past B leaning in.",
            "A",
            "Right here?",
        ),
        (
            "B points to the turn where the token sticks. Cutaway to a tiny folded edge.",
            "B",
            "Watch that corner.",
        ),
        (
            "A smooths the fold, releasing the token. Rack focus from the crease to B.",
            "A",
            "I see it now.",
        ),
        ("The token rounds the bend. Side dolly following its momentum.", "", ""),
        (
            "A stops reaching for another card. Close in on the raised eyebrow.",
            "A",
            "Leave the rest out?",
        ),
        (
            "B slides the spare cards into a drawer. Hold a low angle beside the model.",
            "B",
            "Save it for later.",
        ),
        (
            "A opens a gap for one final card. A slow tilt reveals the clear route.",
            "A",
            "One next step.",
        ),
        (
            "Return to the original angle. B catches a single card and turns it towards A.",
            "B",
            "Show me yours.",
        ),
    ]
    premise = _premise(brief, facts, product, avoid)
    cta = "See how it works"
    if premise:
        setting, cta, beats = premise
    if beats[0][0][:55] in avoid:
        beats[0] = (
            f"Cold open on B's reaction, then whip to A. {beats[0][0]}",
            "A",
            beats[0][2],
        )
    world = f"{aesthetic}. {setting} A left, B right. {product}. {(facts.get('brand_style') or brief)[:65]}"
    cast = [dict(look=look_a, voice="ara"), dict(look=look_b, voice="rex")]
    if roles(brief) == 3:
        cast.append(
            dict(
                look="Adult in a cobalt waistcoat, close cropped silver hair, arched brows",
                voice="leo",
            )
        )
    idx = [round(i * 11 / (len(lengths) - 1)) for i in range(len(lengths))]
    shots = []
    for i, (k, t) in enumerate(zip(idx, lengths)):
        action, speaker, line = beats[k]
        if i == 1 and len(lengths) > 2:
            action, speaker, line = beats[1]
        if i == 1 and len(cast) == 3:
            speaker = "C"
            action = action.replace("B ", "C ", 1)
        if i == len(lengths) - 1 and not any(x["speaker"] == "B" for x in shots):
            speaker = "B"
            action = "B steps into the foreground. " + action
        if i and i < len(lengths) - 1 and steps:
            action += (
                " Show this step visually. "
                + steps[
                    min(
                        len(steps) - 1, (i - 1) * len(steps) // max(1, len(lengths) - 2)
                    )
                ]
                + "."
            )
        shots.append(
            dict(
                seconds=t,
                prompt=action,
                speaker=speaker,
                line=line,
                caption=line,
                position="bottom",
            )
        )
    return dict(
        title=product,
        world=world[:240],
        cast=cast,
        shots=shots,
        narration="",
        cta=cta,
    )
