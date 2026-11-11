"""A tiny DOM built on the standard library's html.parser (no lxml or bs4 dependency in production)."""
from html.parser import HTMLParser
import re

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class Node:
    __slots__ = ("tag", "attrs", "children", "parent", "text")

    def __init__(self, tag, attrs=None, parent=None):
        self.tag, self.attrs, self.children, self.parent, self.text = tag, dict(attrs or {}), [], parent, []

    def cls(self): return (self.attrs.get("class") or "").lower()
    def ident(self): return f"{self.attrs.get('id') or ''} {self.cls()} " + " ".join(f"{k}" for k in self.attrs if k.startswith("data-"))

    def iter(self):
        yield self
        for c in self.children:
            if isinstance(c, Node): yield from c.iter()

    def find_all(self, *tags):
        return [n for n in self.iter() if n.tag in tags and n is not self]

    def get_text(self, sep=" "):
        out = []
        def walk(n):
            if n.tag in ("script", "style", "template", "noscript"): return
            for c in n.children:
                if isinstance(c, Node): walk(c)
                else: out.append(c)
        walk(self)
        return re.sub(r"\s+", " ", sep.join(out)).strip()


class _P(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#root"); self.cur = self.root

    def handle_starttag(self, tag, attrs):
        n = Node(tag, [(k, v or "") for k, v in attrs], self.cur)
        self.cur.children.append(n)
        if tag not in VOID: self.cur = n

    def handle_startendtag(self, tag, attrs):
        self.cur.children.append(Node(tag, [(k, v or "") for k, v in attrs], self.cur))

    def handle_endtag(self, tag):
        n = self.cur
        while n is not None and n.tag != tag: n = n.parent
        if n is not None and n.parent is not None: self.cur = n.parent

    def handle_data(self, d):
        self.cur.children.append(d)


def parse(html):
    p = _P(); p.feed(html or ""); p.close()
    return p.root
