"""Known-signature check for uploaded files.

What this is: a refusal list. A file whose bytes (or whose extracted text) contain a listed signature is refused before it is stored,
parsed, sent to a model or shown back. The list holds the industry test signature every scanner must detect (the EICAR test file), so
the upload path can be proved end to end without real malware.

What this is NOT: antivirus. It finds only what is listed here; it does not unpack archives beyond what the upload parsers already
read, and it knows nothing about new malware. Uploads are also never executed or served as active content (stored under the data dir,
served with nosniff + a sandbox CSP). A real scanner (clamd) belongs in front of this, not instead of it.

The signature is assembled from parts so that this source file, the tests and the repository never contain it whole: a scanner on a
developer's machine or in CI would otherwise quarantine the checkout."""

_EICAR = ("X5O!P%@AP[4" + chr(92) + "PZX54(P^)7CC)7}$" + "EICAR" + "-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*").encode("ascii")
SIGNATURES = (("EICAR test file", _EICAR),)
_LONGEST = max(len(s) for _, s in SIGNATURES)

# Said to the person. Never names or repeats the matched bytes.
MSG = "That file matches a known malware test signature, so it was not saved. Nothing from it was read or kept."


class KnownBad(ValueError):
    """A ValueError so the generic API wrappers (ValueError -> 400) refuse it without knowing about this module."""
    def __init__(self, label=""):
        super().__init__(MSG); self.label = label


def match(data):
    """The label of the first listed signature found in bytes or text, else None."""
    if not data: return None
    b = data.encode("utf-8", "ignore") if isinstance(data, str) else bytes(data)
    for label, sig in SIGNATURES:
        if sig in b: return label
    return None


def check(*parts):
    """Raise KnownBad when any of the given byte strings / texts holds a listed signature."""
    for p in parts:
        label = match(p)
        if label: raise KnownBad(label)


def check_file(path, chunk=1 << 20):
    """The same check for a file already on disk (streamed video): read in pieces with an overlap, never the whole file in memory."""
    tail = b""
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b: return
            label = match(tail + b)
            if label: raise KnownBad(label)
            tail = b[-(_LONGEST - 1):]
