"""Sentence boundaries for generated prose, including dialogue in feedback."""
import re

_QUOTES = re.compile(r'["“”‘]|(?<!\w)[\x27]|[\x27’](?!\w)')
_CLOSE = {'"': '"', '“': '”', '‘': '’', "'": "'"}


def opening(text):
    start = None
    for match in _QUOTES.finditer(text):
        if start is None:
            if match[0] == "'" and match.start() and text[match.start()-1].isalnum():
                continue
            if match[0] in _CLOSE:
                start = match.start()
        elif match[0] == _CLOSE[text[start]]:
            start = None
    return start


def balanced(text):
    start = opening(text)
    if start is None:
        return text
    end = max(text.rfind(c, start) for c in ".!?")
    if end > start:
        return text[:end+1] + _CLOSE[text[start]]
    return text[:start].rstrip(" :,-\n")


def sentences(text, boundary):
    """Keep each caller's boundary rules outside a quote."""
    pos = 0
    for match in boundary.finditer(text):
        if opening(text[pos:match.start()]) is None:
            yield text[pos:match.start()]
            pos = match.end()
    yield text[pos:]
