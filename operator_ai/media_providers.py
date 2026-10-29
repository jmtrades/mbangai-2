"""Higgsfield is the ONLY image/video generation provider this app may use.

Audit (29 Oct 2026, grow-v1): the app had no other image/video generation path. llm.py only calls xAI /chat/completions
(text). This module makes that permanent. Every outbound HTTP layer (live/net.request, llm.chat) calls guard_url / guard_model,
which refuse any known non-Higgsfield image/video generation endpoint or model (xAI grok-imagine / grok image, OpenAI
images/videos/DALL-E/Sora, Stability, Replicate, fal, Runway, Midjourney, Ideogram, Leonardo, Luma, Pika, Google Imagen/Veo).
Higgsfield itself is reached only through the box-side runner (MCP connector), see creatives.py."""
import re

PROVIDER = "higgsfield"

class BlockedProvider(RuntimeError):
    pass

MSG = ("Image/video generation is Higgsfield-only in this app. {what} is disabled. "
       "Queue the job with creatives.queue() and the box-side Higgsfield runner will generate it (scripts/creative_runner.md).")

_URL = re.compile(
    r"api\.x\.ai/v\d+/(?:images?|videos?)\b|/images/(?:generations|edits|variations)\b|"
    r"api\.openai\.com/v\d+/(?:images|videos)|api\.stability\.ai|api\.replicate\.com|(?:queue|fal)\.run\b|fal\.ai|"
    r"api\.dev\.runwayml\.com|runwayml\.com/v\d|api\.midjourney|api\.ideogram\.ai|cloud\.leonardo\.ai|api\.lumalabs\.ai|"
    r"api\.pika\.art|generativelanguage\.googleapis\.com/.*(?:imagen|veo)|aiplatform\.googleapis\.com/.*(?:imagen|veo)", re.I)
_MODEL = re.compile(r"imagine|grok-\d[\w.-]*-image|\bimage\b|-image\b|image-|video|dall-?e|sora|gpt-image|imagen|veo|flux|stable-diffusion|sdxl|midjourney", re.I)

def guard_url(url):
    if url and _URL.search(str(url)):
        raise BlockedProvider(MSG.format(what=f"Endpoint {re.sub(r'[?#].*', '', str(url))[:80]}"))

def guard_model(model):
    if model and _MODEL.search(str(model)):
        raise BlockedProvider(MSG.format(what=f"Model '{model}'"))

def generate(kind, prompt, provider=PROVIDER, **settings):
    """The one entry point for image/video generation inside the app: Higgsfield via the runner queue, or a refusal."""
    if str(provider).lower() != PROVIDER:
        raise BlockedProvider(MSG.format(what=f"Provider '{provider}'"))
    if kind not in ("image", "video"):
        raise ValueError("kind must be image or video")
    from . import creatives
    return creatives.queue([prompt], kind, **{k: v for k, v in settings.items() if k in ("run_id", "aspect")})
