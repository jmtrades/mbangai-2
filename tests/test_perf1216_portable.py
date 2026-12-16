"""Perfection round 16 Dec 2026, section 2: things that only worked on Linux.

1. pin_proxy._relay used select.poll(), which Windows does not have: every page read through the proxy died there.
2. challenge_build used the glibc-only %-d / %-I strftime codes: "build me a 5-day challenge" crashed on Windows.
3. browser_service.pdf_text needs the pdftotext program: with none installed a text PDF read back as ''.
"""
import datetime as dt
import socket
import threading
import zlib

from operator_ai import browser_service as bs
from operator_ai import challenge_build, pin_proxy


def _pair():
    srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1)
    a = socket.create_connection(srv.getsockname()); b, _ = srv.accept(); srv.close()
    return a, b


def test_relay_copies_both_ways_and_ends_when_one_side_closes():
    client, proxy_in = _pair(); proxy_out, site = _pair()
    t = threading.Thread(target=pin_proxy._relay, args=(proxy_in, proxy_out), daemon=True); t.start()
    try:
        client.sendall(b"GET / HTTP/1.1\r\n\r\n"); site.settimeout(5); assert site.recv(100) == b"GET / HTTP/1.1\r\n\r\n"
        site.sendall(b"HTTP/1.1 200 OK\r\n\r\n"); client.settimeout(5); assert client.recv(100) == b"HTTP/1.1 200 OK\r\n\r\n"
        client.close(); t.join(5); assert not t.is_alive()
    finally:
        for s in (client, proxy_in, proxy_out, site):
            try: s.close()
            except OSError: pass


def test_relay_gives_up_after_the_idle_time(monkeypatch):
    monkeypatch.setattr(pin_proxy, "IDLE_S", 0.2)
    a, b = _pair(); c, d = _pair()
    t = threading.Thread(target=pin_proxy._relay, args=(b, c), daemon=True); t.start(); t.join(5)
    try: assert not t.is_alive()
    finally:
        for s in (a, b, c, d): s.close()


def test_challenge_day_label_has_no_leading_zero_and_a_12_hour_clock():
    assert challenge_build._day_label(dt.datetime(2026, 12, 7, 9, 0)) == "Mon 7 Dec, 9am"
    assert challenge_build._day_label(dt.datetime(2026, 12, 17, 19, 0)) == "Thu 17 Dec, 7pm"
    assert challenge_build._day_label(dt.datetime(2026, 1, 1, 0, 0)) == "Thu 1 Jan, 12am"
    assert challenge_build._day_label(dt.datetime(2026, 1, 1, 12, 0)) == "Thu 1 Jan, 12pm"


def _pdf(stream, head=b""):
    return (b"%PDF-1.4\n4 0 obj<</Length " + str(len(stream)).encode() + head + b">>stream\n" + stream + b"\nendstream endobj\n%%EOF")


def test_plain_pdf_reader_reads_plain_and_packed_text_streams():
    plain = _pdf(b"BT /F1 12 Tf 10 50 Td (Price list 997) Tj T* [(Call) -20 (back \\(free\\))] TJ ET")
    assert bs._pdf_text_plain(plain) == "Price list 997\nCallback (free)"
    packed = _pdf(zlib.compress(b"BT (Packed page \\243500) Tj ET"), b"/Filter/FlateDecode")
    assert bs._pdf_text_plain(packed) == "Packed page \xa3500"


def test_plain_pdf_reader_returns_nothing_rather_than_noise():
    assert bs._pdf_text_plain(b"") == "" and bs._pdf_text_plain(b"not a pdf") == ""
    assert bs._pdf_text_plain(_pdf(b"BT (\\001\\002\\003\\004\\005\\006\\007\\010ab) Tj ET")) == ""           # a font with its own code table
    assert bs._pdf_text_plain(_pdf(b"\xff\xd8\xff image bytes", b"/Filter/DCTDecode")) == ""                       # a picture, not text
    assert bs._pdf_text_plain(_pdf(b"broken", b"/Filter/FlateDecode")) == ""


def test_pdf_text_uses_the_plain_reader_only_when_the_program_is_missing(monkeypatch):
    def gone(*a, **k): raise FileNotFoundError("pdftotext")
    monkeypatch.setattr(bs.subprocess, "run", gone)
    assert bs.pdf_text(_pdf(b"BT (Read without the program) Tj ET")) == "Read without the program"
    def slow(*a, **k): raise bs.subprocess.TimeoutExpired("pdftotext", 30)
    monkeypatch.setattr(bs.subprocess, "run", slow)
    assert bs.pdf_text(_pdf(b"BT (Never from a timed-out run) Tj ET")) == ""


# ---- the role sweep judges the path that was sent; a path that does arrive with dots is refused by the paywall itself
def test_an_unpaid_member_is_refused_any_path_that_arrives_with_dot_segments():
    from operator_ai import paywall
    for path in ("/api/credits/resume/..", "/api/auth/../credits", "/api/credits/./", "/api/credits//x", "/api/credits/%2e%2e/x"):
        assert paywall.member_may(path, "GET") is False, path
    assert paywall.member_may("/api/credits/", "GET") is True and paywall.member_may("/api/credits", "GET") is True
    assert paywall.member_may("/api/credits", "POST") is False


def test_the_test_client_folds_dot_segments_before_sending():
    import httpx
    assert httpx.URL("http://testserver/api/credits/resume/..").path == "/api/credits"
