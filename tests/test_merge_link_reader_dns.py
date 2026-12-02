"""Merged line (2 Dec 2026): master's link reader called a name that doesn't resolve "an internal or private address". With DNS down
a member pasting a Loom link was told that instead of being asked for the one-time video consent (test_ji07 went red in CI)."""
import socket
import pytest
from operator_ai import link_reader as LR


def test_a_name_that_does_not_resolve_is_not_called_a_private_address(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: (_ for _ in ()).throw(socket.gaierror("no DNS in tests")))
    with pytest.raises(LR.LinkError) as e:
        LR._guard("https://www.loom.com/share/abc")
    assert e.value.reason == "no_answer" and e.value.msg == LR.NO_ANSWER


def test_internal_addresses_are_still_refused():
    for url in ("https://127.0.0.1/share/abc.mp4", "http://localhost/x", "https://intranet/x"):
        with pytest.raises(LR.LinkError) as e:
            LR._guard(url)
        assert e.value.reason == "blocked_address" and e.value.msg == LR.BLOCKED_ADDR
