"""t972u: hmac.compare_digest / secrets.compare_digest raise TypeError for a str with a non-ASCII character. Every signature, token and
key check in the app compares a value the caller supplied (a header, a URL piece, a cookie), so "/api/widget/é/messages" or a webhook
signature header with an accented character was an HTTP 500 instead of a refusal. This wraps both once, at import: str arguments are
compared as UTF-8 bytes (same constant-time compare), everything else goes straight through."""
import hmac, secrets
_orig = hmac.compare_digest
def compare_digest(a, b):
    if isinstance(a, str) and isinstance(b, str):
        try: a.encode("ascii"); b.encode("ascii")
        except UnicodeEncodeError: a, b = a.encode("utf-8", "surrogatepass"), b.encode("utf-8", "surrogatepass")
    return _orig(a, b)
if getattr(hmac.compare_digest, "__name__", "") != "compare_digest" or hmac.compare_digest is _orig:
    hmac.compare_digest = compare_digest
    secrets.compare_digest = compare_digest
