"""G1.3: no test may open a socket to a real network host. Loopback (the in-process client, local fake servers, the
127.0.0.1:9 proxy trick of the gate) stays allowed."""
import asyncio
import socket
import threading

import pytest

MSG = "real network call blocked in tests"


def test_create_connection_to_a_real_host_is_blocked(net_guard):
    with pytest.raises(RuntimeError, match=MSG):
        socket.create_connection(("example.com", 80), timeout=2)
    assert net_guard.violations and "example.com" in net_guard.violations[-1]
    net_guard.violations.clear()


def test_socket_connect_to_a_real_address_is_blocked(net_guard):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with pytest.raises(RuntimeError, match=MSG):
            s.connect(("93.184.216.34", 80))
        with pytest.raises(RuntimeError, match=MSG):
            s.connect_ex(("93.184.216.34", 80))
    finally:
        s.close()
    net_guard.violations.clear()


def test_udp_connect_to_a_real_address_is_blocked(net_guard):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        with pytest.raises(RuntimeError, match=MSG):
            s.connect(("8.8.8.8", 53))
    finally:
        s.close()
    net_guard.violations.clear()


def test_asyncio_create_connection_to_a_real_host_is_blocked(net_guard):
    async def go():
        loop = asyncio.get_running_loop()
        await loop.create_connection(asyncio.Protocol, "example.com", 80)
    with pytest.raises(RuntimeError, match=MSG):
        asyncio.run(go())
    net_guard.violations.clear()


def test_loopback_is_allowed(net_guard):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0)); srv.listen(1)
    port = srv.getsockname()[1]
    got = []
    def accept():
        c, _ = srv.accept(); got.append(c.recv(4)); c.close()
    t = threading.Thread(target=accept, daemon=True); t.start()
    c = socket.create_connection(("localhost", port), timeout=5)
    c.sendall(b"ping"); c.close(); t.join(5); srv.close()
    assert got == [b"ping"]
    assert net_guard.violations == []
    for host in ("127.0.0.1", "::1", "localhost", "LOCALHOST", "127.8.9.1", "app.localhost", b"127.0.0.1"):
        assert net_guard.local(host), host
    for host in ("example.com", "10.0.0.5", "192.168.1.1", "169.254.169.254", "localhost.example.com", "8.8.8.8"):
        assert not net_guard.local(host), host


def test_a_swallowed_real_call_is_still_recorded_for_teardown(net_guard):
    """Code under test often catches every exception around a network call. The guard records the attempt and the autouse
    fixture fails the test at teardown, so a swallowed call is still a red."""
    before = len(net_guard.violations)
    try:
        socket.create_connection(("example.org", 443), timeout=1)
    except Exception:
        pass
    assert len(net_guard.violations) == before + 1
    assert MSG in net_guard.failure_text()
    net_guard.violations.clear()
    assert net_guard.failure_text() == ""
