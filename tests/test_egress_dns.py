"""agentpc-web-v1: public web reads under the box's fake-IP tunnel DNS without a shell env var, still refusing anything private."""
import socket, pytest
from operator_ai import egress_dns as E, browser_service as bs, config, mbang, agent

FAKE = [(socket.AF_INET, 1, 6, "", ("198.18.0.1", 0))]

@pytest.fixture()
def tunnel(monkeypatch, tmp_path):
    monkeypatch.delenv("SAND_EGRESS_TUNNEL_PROXY_ADDR", raising=False)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: FAKE)
    E._MODE[:] = [0.0, None]; E._CACHE.clear()
    dns = {}
    monkeypatch.setattr(E, "_doh", lambda h: dns[h] if not isinstance(dns.get(h), Exception) and h in dns else (_ for _ in ()).throw(dns.get(h, RuntimeError("down"))))
    yield dns
    E._MODE[:] = [0.0, None]; E._CACHE.clear()

def test_tunnel_detected_by_probe_without_env(tunnel): assert E.tunnel_mode()

def test_mode_file_overrides(tunnel, tmp_path):
    (tmp_path / "egress_mode").write_text("direct\n"); E._MODE[:] = [0.0, None]
    assert not E.tunnel_mode()
    with pytest.raises(bs.BrowseError): bs.guard_url("https://example.com/")   # fake answers are not trusted in direct mode
    (tmp_path / "egress_mode").write_text("tunnel"); assert E.tunnel_mode()

def test_no_tunnel_when_invalid_tld_does_not_resolve(monkeypatch, tmp_path):
    monkeypatch.delenv("SAND_EGRESS_TUNNEL_PROXY_ADDR", raising=False); monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    def gai(h, *a, **k): raise socket.gaierror("nx")
    monkeypatch.setattr(socket, "getaddrinfo", gai); E._MODE[:] = [0.0, None]
    assert not E.tunnel_mode(); E._MODE[:] = [0.0, None]

def test_public_site_allowed(tunnel):
    tunnel["example.com"] = (["104.20.23.154", "2606:4700::6812:179a"], 300)
    assert bs.guard_url("https://example.com/x").hostname == "example.com"

@pytest.mark.parametrize("ips", [["127.0.0.1"], ["10.1.2.3"], ["100.101.102.103"], ["169.254.169.254"], ["192.168.1.1"], ["93.184.216.34", "127.0.0.1"],
                                 ["::1"], ["fd00::1"], ["::ffff:127.0.0.1"], ["198.18.0.1"]])
def test_real_private_records_refused(tunnel, ips):
    tunnel["evil.example"] = (ips, 300)
    with pytest.raises(bs.BrowseError): bs.guard_url("https://evil.example/")

def test_rebinding_ttl_and_dns_failure_refused(tunnel):
    tunnel["rebind.example"] = (["93.184.216.34"], 0)
    with pytest.raises(bs.BrowseError, match="rebinding"): bs.guard_url("https://rebind.example/")
    with pytest.raises(bs.BrowseError, match="couldn't be checked"): bs.guard_url("https://nodoh.example/")   # fail closed

@pytest.mark.parametrize("url", ["http://127.0.0.1:8850/health", "http://localhost:8851/", "https://mbang-ai.tail9865a9.ts.net/health", "https://abc.ngrok-free.app/", "https://x.trycloudflare.com/", "http://169.254.169.254/",
                                 "http://example.com:8860/", "http://[::1]/", "http://2130706433/", "http://metadata.google.internal/", "http://127.0.0.1.nip.io/"])
def test_internal_targets_still_refused(tunnel, url):
    tunnel["mbang-ai.tail9865a9.ts.net"] = (["100.90.1.2"], 300)
    with pytest.raises(bs.BrowseError): bs.guard_url(url)

def test_proxy_connects_only_to_tunnel_address(tunnel, monkeypatch, tmp_path):
    from operator_ai.agentpc import egress
    tunnel["example.com"] = (["104.20.23.154"], 300)
    px = egress.Proxy(str(tmp_path))
    assert px._target("example.com", 443, "https") == ("198.18.0.1", 443)
    monkeypatch.setattr(bs, "_resolve", lambda h: {"198.18.0.1", "127.0.0.1"})
    monkeypatch.setattr(bs, "guard_url", lambda u: None)    # even if a check upstream were skipped, a non-tunnel address is refused
    with pytest.raises(ValueError): px._target("example.com", 443, "https")

def test_empty_brackets_survive_scrub():
    assert agent.safe("hits []\nrows = [\n  1]") == "hits []\nrows = [\n  1]"
    assert mbang._deurge("text with [ ] gap") == "text with [ ] gap"
    assert "spots" not in mbang._deurge("Sign up [only 3 spots left]")
