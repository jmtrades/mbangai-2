"""Isolate the Page grant from Ads. An owner chooses exactly one Page before it can be used."""

from __future__ import annotations

import time

from . import connections, test_accounts
from .meta_graph import MetaError

CID = "social_meta"
PICK = "_pending_social_page"
TTL = 600


def _allowed(page):
    return not test_accounts.in_scope() or str(page) == test_accounts.meta_page()


def stage(graph, by, started, generation):
    # Feed opaque cursors back to the same endpoint. Never follow a provider's
    # paging URL (it can contain the access token).
    pages = {}
    params = {"fields": "id,name,access_token,instagram_business_account", "limit": 100}
    for _ in range(10):
        response = graph.request("GET", "me/accounts", op="pages", params=params)
        for page in response.get("data") or []:
            pid = str(page.get("id") or "")
            if (
                not pid.isascii()
                or not pid.isdigit()
                or not _allowed(pid)
                or not page.get("access_token")
            ):
                continue
            ig = str((page.get("instagram_business_account") or {}).get("id") or "")
            pages[pid] = {
                "name": str(page.get("name") or "Facebook Page")[:100],
                "token": page["access_token"],
                "ig": ig,
            }
        paging = response.get("paging") or {}
        cursor = (paging.get("cursors") or {}).get("after")
        if not paging.get("next") or not cursor or params.get("after") == cursor:
            break
        params["after"] = cursor
    if not pages:
        raise MetaError(
            "No eligible Page was shared.",
            fix="Choose a Page you manage in Meta and reconnect.",
            kind="permissions",
        )
    with connections.writing():
        vault = connections._load()
        if generation != int((vault.get(connections.GEN_KEY) or {}).get(CID, 0)):
            raise MetaError(
                "The connection changed during login.",
                fix="Reconnect your Page.",
                kind="auth",
            )
        if (vault.get(PICK) or {}).get("started", 0) > started:
            raise MetaError(
                "A newer login is pending.", fix="Check Connections.", kind="auth"
            )
        vault[PICK] = {
            "by": by,
            "started": started,
            "until": time.time() + TTL,
            "generation": generation,
            "pages": pages,
        }
        connections._save(vault)
    return {"ok": True, "choose_page": True}


def _pending(by):
    vault = connections._load()
    saved = vault.get(PICK) or {}
    if not saved or saved.get("by") != by:
        return {}
    if saved["until"] <= time.time() or saved["generation"] != connections.generation(
        CID
    ):
        with connections.writing():
            vault = connections._load()
            if vault.get(PICK) == saved:
                vault.pop(PICK)
                connections._save(vault)
        return {}
    return saved


def choices(by):
    saved = _pending(by)
    return {
        "pages": [
            {"id": pid, "name": p["name"], "instagram": bool(p["ig"])}
            for pid, p in saved.get("pages", {}).items()
            if _allowed(pid)
        ],
        "revision": saved.get("started"),
    }


def select(by, pid, revision):
    from .areas import social_meta

    saved = _pending(by)
    page = saved.get("pages", {}).get(str(pid))
    if not page or not _allowed(pid) or saved["started"] != revision:
        raise ValueError("This selection is no longer available. Reconnect your Page.")
    values = {"page_id": str(pid), "page_access_token": page["token"]}
    if page["ig"]:
        values["ig_user_id"] = page["ig"]
    try:
        ok, _ = social_meta._t(values)
    except Exception:
        ok = False
    if not ok:
        raise ValueError(
            "Page verification failed. Check your Page access and linked Instagram account."
        )
    connections.save_verified(
        CID,
        values,
        by,
        saved["generation"],
        provider="meta",
        account=pid,
        started=saved["started"],
        page_revision=revision,
    )
    return {"ok": True, "instagram": bool(page["ig"])}
