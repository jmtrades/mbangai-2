"""fix5q: domain prices come from Porkbun in USD; members see an approximate £ figure plus the labelled US$ price."""
from operator_ai import domains

class _R:
    def __init__(self, j): self._j = j
    def json(self): return self._j

class _C:
    def __init__(self, rate): self.rate = rate
    def post(self, *a, **k): return _R({"status": "SUCCESS", "pricing": {"com": {"registration": "11.08", "renewal": "11.08"}}})
    def get(self, *a, **k):
        if self.rate is None: raise RuntimeError("offline")
        return _R({"date": "2026-10-30", "rates": {"GBP": self.rate}})

def _reset():
    domains._price_cache.update(at=0, p={}); domains._fx.update(at=0, rate=None, date="")

def test_gbp_shown_with_usd_label():
    _reset()
    p = domains.price("mybrand.com", client=_C(0.75))
    assert p["currency"] == "USD" and p["gbp_registration"] == "8.31"
    assert p["display"].startswith("about £8.31 (US$11.08) first year") and "renews about £8.31 (US$11.08)" in p["display"]
    assert "$11.08" not in p["display"].replace("US$11.08", "")      # never a bare $ figure

def test_no_rate_labels_usd_never_guesses():
    _reset()
    p = domains.price("mybrand.com", client=_C(None))
    assert "gbp_registration" not in p and p["display"] == "US$11.08 first year · renews US$11.08"

def test_cached_row_uses_cached_rate():
    _reset(); domains.price("x.com", client=_C(0.8))
    assert domains.price_cached("y.com")["display"].startswith("about £8.86")

def test_chat_wording_reads_cleanly():
    _reset()
    s = domains.say_price(domains.price("a.com", client=_C(0.75)))
    assert s == " (about £8.31 for the first year, US$11.08, at Porkbun, which charges in US dollars; same price to renew)"
    _reset()
    assert domains.say_price(domains.price("a.com", client=_C(None))) == " (US$11.08 for the first year at Porkbun; same price to renew)"
    assert domains.say_price(None) == ""
