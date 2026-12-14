"""Render Markdown to plain text and styling ranges, without a web engine."""

import ctypes as c
from html.parser import HTMLParser

# md4c.h: GitHub dialect, with raw HTML disabled so only parser-generated
# elements can reach the formatter.
GITHUB = 0x0004 | 0x0008 | 0x0400 | 0x0100 | 0x0200 | 0x0800
NO_HTML = 0x0020 | 0x0040
OUTPUT = c.CFUNCTYPE(None, c.c_void_p, c.c_uint, c.c_void_p)
HEADINGS = ("h1", "h2", "h3", "h4", "h5", "h6")
STYLES = (*HEADINGS, "strong", "em", "del", "code", "pre", "a", "blockquote", "th")


def _html(source: str) -> str:
    render = c.CDLL("libmd4c-html.so.0").md_html
    render.argtypes = (c.c_char_p, c.c_uint, OUTPUT, c.c_void_p, c.c_uint, c.c_uint)
    render.restype = c.c_int
    data = source.encode()
    output = bytearray()

    @OUTPUT
    def collect(ptr, length, _user):
        output.extend(c.string_at(ptr, length))

    if render(data, len(data), collect, None, GITHUB | NO_HTML, 0):
        raise ValueError("Markdown rendering failed")
    return output.decode()


class _Preview(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.length = 0
        self.ranges = []
        self.styles = []
        self.lists = []
        self.pending = 0
        self.pre = False
        self.cells = 0

    def write(self, text):
        if self.pending and self.parts:
            text = "\n" * self.pending + text
        self.pending = 0
        self.parts.append(text)
        self.length += len(text)

    def handle_data(self, data):
        if self.pre:
            self.write(data)
        elif data.strip() or " " in data:
            self.write(data.replace("\n", " "))

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        if tag in (*HEADINGS, "p", "pre", "blockquote", "table", "hr") and not self.lists:
            self.pending = 2
        if tag in STYLES:
            self.styles.append((tag, self.length + (self.pending if self.parts else 0)))
        if tag == "pre":
            self.pre = True
        elif tag in ("ol", "ul"):
            self.lists.append(int(attr.get("start", 1)) if tag == "ol" else None)
        elif tag == "li":
            self.pending = max(self.pending, 1)
            number = self.lists[-1]
            marker = "• " if number is None else f"{number}. "
            if number is not None:
                self.lists[-1] += 1
            self.write("    " * (len(self.lists) - 1) + marker)
        elif tag == "input":
            self.write("☑ " if "checked" in attr else "☐ ")
        elif tag == "img":
            self.write(attr.get("alt") or "▧")
        elif tag == "br":
            self.pending = 1
        elif tag == "hr":
            self.write("────────────")
        elif tag == "tr":
            self.pending = max(1, self.pending)
            self.cells = 0
        elif tag in ("td", "th"):
            if self.cells:
                self.write("  │  ")
            self.cells += 1

    def handle_endtag(self, tag):
        if tag in STYLES:
            style, start = self.styles.pop()
            if start < self.length:
                self.ranges.append((style, start, self.length))
        if tag in ("ul", "ol"):
            self.lists.pop()
        if tag == "pre":
            self.pre = False
        if not self.lists and tag in (*HEADINGS, "p", "pre", "ul", "ol", "table", "blockquote"):
            self.pending = 2


def preview(source: str) -> tuple[str, list[tuple[str, int, int]]]:
    parser = _Preview()
    parser.feed(_html(source))
    parser.close()
    return "".join(parser.parts), parser.ranges
