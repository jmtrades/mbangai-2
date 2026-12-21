"""Reuse the compressed bytes of immutable build files after the normal access checks."""
from functools import lru_cache
import gzip
import re

from starlette.responses import FileResponse, Response

_BUNDLE = re.compile(r"[\w.-]+-[\w-]{8}\.(?:js|css)")
_MAX_BYTES = 1536 * 1024


@lru_cache(maxsize=12)
def _gzip(path, identity):
    # Never retain a request, response, cookie, user record or dynamic page.
    # Both timestamps and inode are used so a replaced file invalidates the entry.
    raw = path.read_bytes()
    if len(raw) != identity[0]:
        raise OSError("Build file changed during read")
    return gzip.compress(raw, compresslevel=6, mtime=0)


def bundle_response(path, request, headers):
    """Use the regular file response for ranges, revalidation and other encodings."""
    if (request is None or request.method != "GET" or not _BUNDLE.fullmatch(path.name)
            or any(h in request.headers for h in ("range", "if-range", "if-none-match", "if-modified-since"))
            or "gzip" not in (item.strip().lower() for item in request.headers.get("accept-encoding", "").split(","))):
        return FileResponse(path, headers=headers)
    try:
        stat = path.stat()
        if not 4096 <= stat.st_size <= _MAX_BYTES:
            return FileResponse(path, headers=headers)
        key = (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_dev, stat.st_ino)
        body = _gzip(path, key)
    except OSError:
        return FileResponse(path, headers=headers)
    # Vary and visibility are set on every request, even on a byte cache hit.
    meta = FileResponse(path, headers=headers, stat_result=stat).headers
    meta["content-length"] = str(len(body))
    meta["content-encoding"] = "gzip"
    meta["etag"] = meta["etag"].rstrip('"') + '-gzip"'
    meta.add_vary_header("Accept-Encoding")
    return Response(body, headers=dict(meta))
