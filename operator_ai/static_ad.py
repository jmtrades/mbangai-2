"""Exact typography for paid stills. The image and text occupy disjoint regions."""
from __future__ import annotations

import re

from . import brand_kit, creative_gate

SIZES = {"1:1": (1080,1080), "4:5": (1080,1350), "9:16": (1080,1920), "16:9": (1920,1080)}


def plan(job):
    from .ad_direction import copy_line
    from .provider_scrub import creative_text as scrub
    cp, direction = job.get("copy") or {}, job.get("direction") or {}
    show = direction.get("text") is not False
    def field(name, limit, override=None):
        value = direction.get(override) or cp.get(name)
        if not show or not value:
            return ""
        line = copy_line(value, limit, exact=True)
        if not line or scrub(line) != line or re.search(r"\bDEMO\b|\[.*?\]", line, re.I):
            raise ValueError("Shorten the copy and remove placeholders before rendering.")
        return line
    aspect = job.get("want_aspect") or job["aspect"]
    head, cta = field("headline", 90, "hook"), field("cta", 48, "cta")
    result = {"aspect":aspect, "headline":head, "cta":cta, "sub":field("sub", 115) if head else "",
              "angle":direction.get("angle") or cp.get("angle") or "mechanism", "show":show}
    if not creative_gate.safe_ad_lines(result):
        raise ValueError("Review the claims in the headline and next step before rendering.")
    return result


def compose(src, dest, copy, kit, seed=""):
    from . import inhouse_basic
    return inhouse_basic.compose_photo(src,dest,copy,kit,SIZES,seed)


def deliver(job, src, dest):
    kit = brand_kit.for_design(job["user"],brand_kit.subject_key(job.get("for_client")))
    return compose(src,dest,job["static_plan"],kit,job.get("brief",""))
