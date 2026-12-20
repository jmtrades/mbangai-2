"""Read a completed image or movie without sharing credentials or ordering a new job."""

import time
from urllib.parse import urlsplit

import httpx

from .live import net

MAX_FILE = 128 * 1024 * 1024
CHUNK = 64 * 1024


def _read_file(url, deadline):
    from . import workspace

    if (not isinstance(url, str) or len(url) > 8192 or "\\" in url
            or any(ord(ch) <= 32 for ch in url)):
        raise ValueError("Invalid media address.")
    u = urlsplit(url)
    if (u.scheme != "https" or not u.hostname or u.port not in (None, 443)
            or u.username is not None or u.password is not None or u.fragment):
        raise ValueError("Expected a secure media address.")
    # Use a fixed host for the service's CDN. For a provider-selected storage
    # host, resolve once and connect only to the checked public address.
    if u.netloc == "cdn.higgsfield.ai":
        target = httpx.URL(url)
    else:
        _, ip = workspace.check_pinned(url)
        target = httpx.URL(url).copy_with(host=ip)
    net.bucket(f"render|{u.hostname}", rate=2.0).take()
    timeout = min(30, deadline - time.monotonic())
    if timeout <= 0:
        raise TimeoutError
    with httpx.Client(transport=net._TRANSPORT, follow_redirects=False, timeout=timeout, trust_env=False) as client:
        with client.stream("GET", target, headers={"Host": u.hostname, "Accept-Encoding": "identity"},
                           extensions={"sni_hostname": u.hostname}) as r:
            if r.status_code != 200:
                if r.status_code in {404, 408, 500, 502, 503, 504}:
                    raise OSError("File not ready.")
                raise ValueError("File not available.")
            if (int(r.headers.get("content-length", "0")) > MAX_FILE
                    or r.headers.get("content-encoding", "identity").lower() != "identity"):
                raise ValueError("Unexpected media size or encoding.")
            data = bytearray()
            for chunk in r.iter_bytes(chunk_size=CHUNK):
                if time.monotonic() > deadline:
                    raise TimeoutError
                if len(data) + len(chunk) > MAX_FILE:
                    raise ValueError("File too large.")
                data.extend(chunk)
            if not data:
                raise OSError("Empty file.")
            return bytes(data)


def retrieve(url):
    """Retry only reads. Never include a signed media URL in errors."""
    deadline = time.monotonic() + 180
    for attempt in range(3):
        try:
            return _read_file(url, deadline)
        except (httpx.TransportError, OSError):
            if attempt == 2 or time.monotonic() >= deadline:
                break
            net._SLEEP(2 ** attempt)
        except (ValueError, httpx.HTTPError, httpx.InvalidURL):
            break
    raise ValueError("The completed media could not be retrieved.") from None
