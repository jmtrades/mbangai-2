"""Preset -> Higgsfield public API model endpoint (master prompt P7.1). One table, fail closed.
Endpoints come from media_providers.ENDPOINTS (the locked creatives presets). A model the account can't use answers
404/423/503; the client then marks it unavailable for the process and the build falls back."""
from .media_providers import ENDPOINTS

MODELS = {
    # key: (kind, endpoint path, app-level timeout seconds, purpose notes)
    "image_flare": ("image", ENDPOINTS.get(("image", "flare")), 300, "GPT Image 2.5 Flare: ad creatives, thumbnails, hero backgrounds"),
    "image_sunburst": ("image", ENDPOINTS.get(("image", "sunburst")), 300, "GPT Image 2.5 Sunburst: retry-ladder variant"),
    "video_kling_4k": ("video", ENDPOINTS.get(("video", "4k")), 900, "Kling 3.0 4K: short ad video and VSL b-roll (silent)"),
}
MODELS = {k: row for k, row in MODELS.items() if row[1]}
PRESET_TO_MODEL = {("gpt_image_2_5", "flare"): "image_flare", ("gpt_image_2_5", "sunburst"): "image_sunburst", ("kling3_0", "4k"): "video_kling_4k"}
_UNAVAILABLE = set()


def path(key):
    if key not in MODELS: raise KeyError(f"unknown Higgsfield model {key}")
    if key in _UNAVAILABLE: raise LookupError(f"{key} isn't available to this Higgsfield account right now")
    return MODELS[key][1]


def timeout(key): return MODELS[key][2]
def kind(key): return MODELS[key][0]
def mark_unavailable(key): _UNAVAILABLE.add(key)
def reset_availability(): _UNAVAILABLE.clear()
