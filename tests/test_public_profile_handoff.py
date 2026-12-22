"""Offline checks for first-party links. Neither the shop nor a social network is fetched."""
from types import SimpleNamespace

import pytest

from operator_ai import agent_web, browser_service as bs, link_reader as lr, turn_evidence


SHOP = "https://demo-shop.example/"
NETWORK = "//www.instagram.com/demo_store/"
LINK = "https:" + NETWORK
OTHER = "https://www.instagram.com/unlisted_shop/"
ANCHOR = f'<a href="{NETWORK}">Instagram</a>'
BODY = "<main>" + ("Handmade ceramic mugs for coffee. " * 18) + "</main>"


def plain(monkeypatch, html, final_url=SHOP):
    monkeypatch.setattr(lr, "get", lambda url: lr.Resp(200, final_url, html))


def test_browse_fallback_passes_only_observed_profile_to_turn(monkeypatch):
    def offline(*args, **kwargs):
        raise bs.BrowseError("Offline DEMO", "network")

    monkeypatch.setattr(bs, "run_in_thread", offline)
    plain(monkeypatch, BODY + '<a href="/mugs">Shop</a>' * 187 + ANCHOR)
    turn = SimpleNamespace(user_text="Which account is linked by the shop?", step=lambda *a, **k: None)
    result = agent_web.t_browse(turn, 1, {"url": SHOP}, None)
    assert result["linked_profiles"] == [LINK]
    evidence = turn_evidence.Evidence(1)
    evidence.result("browse", result)
    assert LINK in evidence.check("Shop link " + LINK)
    assert OTHER not in evidence.check("Shop link " + OTHER)


@pytest.mark.parametrize("start,final,base,expected", [
    ("http://demo-shop.example/", SHOP, "", [LINK]),
    (SHOP, "http://demo-shop.example/", "", []),
    (SHOP, SHOP, '<base href="/shop/">', [LINK]),
    (SHOP, SHOP, '<base href="http://demo-shop.example/"><base href="/">', []),
    (SHOP, SHOP, '<base href="https://[bad/">', []),
])
def test_final_page_and_first_base_determine_scheme(monkeypatch, start, final, base, expected):
    plain(monkeypatch, base + BODY + ANCHOR, final)
    assert lr._plain(start)["linked_profiles"] == expected


def test_unchanged_strict_validator_and_scan_limits(monkeypatch):
    assert bs.html_profiles(ANCHOR) == []
    assert bs.linked_profiles([NETWORK]) == []
    hidden = f'<script>{ANCHOR}</script><!-- {ANCHOR} -->'
    rejected = ["//instagram.com.example/demo_store/", "//instagram.com/share/",
                "//instagram.com/p/123", "//instagram.com/login", "/demo_store/",
                NETWORK + "?ref=store", "http:" + NETWORK, "///instagram.com/demo_store/",
                "//other.example@instagram.com/demo_store/", "//instagram.com/demo_store/#test"]
    plain(monkeypatch, BODY + hidden + ''.join(f'<a href="{link}">x</a>' for link in rejected))
    assert lr._plain(SHOP)["linked_profiles"] == []
    plain(monkeypatch, BODY + '<a href="/cart">x</a>' * 500 + ANCHOR)
    assert lr._plain(SHOP)["linked_profiles"] == []
    plain(monkeypatch, BODY + ANCHOR + f'<a href="{LINK}">Again</a>' +
          ''.join(f'<a href="//instagram.com/demo_{i}">x</a>' for i in range(14)))
    profiles = lr._plain(SHOP)["linked_profiles"]
    assert profiles == [LINK] + [f"https://instagram.com/demo_{i}" for i in range(11)]


def test_page_result_keeps_explicit_link(monkeypatch):
    plain(monkeypatch, BODY + f'<a href="{LINK}">Store</a>')
    assert lr.read_page(SHOP).get("linked_profiles") == [LINK]
    assert "linked_profiles" not in lr.read_page(SHOP, source="zoom")


def test_render_handoff_uses_only_selected_page(monkeypatch):
    plain(monkeypatch, f'<a href="{OTHER}">Loading shop</a>')
    monkeypatch.setattr(bs, "read_page", lambda *a, **kw: {
        "text": "View the full collection online. " * 20, "final_url": SHOP,
        "linked_profiles": [LINK, "https://instagram.com/p/123", LINK], "status": 200})
    assert lr.read_page(SHOP).get("linked_profiles") == [LINK]


def test_login_wall_cannot_become_profile_evidence(monkeypatch):
    plain(monkeypatch, "Loading " + ANCHOR)
    monkeypatch.setattr(bs, "read_page", lambda *a, **kw: {
        "wall": "login_wall", "text": "Log in", "linked_profiles": [LINK]})
    with pytest.raises(lr.LinkError) as exc:
        lr.read_page(SHOP)
    assert exc.value.reason == "login_wall"
