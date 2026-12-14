"""Render drafts with MD4C, then add anchors and restrict resource URLs."""

import ctypes as c
import re
from html import unescape
from urllib.parse import unquote, urlsplit

# md4c.h: GitHub dialect, with raw HTML disabled so only parser-generated
# elements can reach the formatter.
GITHUB = 0x0004 | 0x0008 | 0x0400 | 0x0100 | 0x0200 | 0x0800
NO_HTML = 0x0020 | 0x0040
OUTPUT = c.CFUNCTYPE(None, c.c_void_p, c.c_uint, c.c_void_p)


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


def local_path(document: str, url: str) -> str | None:
    """Resolve relative links, allowing parent references only inside the tree."""
    if not url or url.startswith(("/", "#")):
        return None
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    path = unquote(parts.path)
    if parts.scheme or parts.netloc or not path or path.startswith("/") or "\\" in path or "\0" in path:
        return None
    result = document.split("/")[:-1]
    for part in path.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if not result:
                return None
            result.pop()
        elif part.startswith("."):
            return None
        else:
            result.append(part)
    return "/".join(result) or None


def web_link(url: str) -> bool:
    try:
        parts = urlsplit(url)
        return parts.scheme in ("http", "https") and bool(parts.hostname)
    except ValueError:
        return False


def render(source, document, image, highlight):
    """Transform only MD4C's fixed output syntax. Raw HTML stays escaped."""
    links = {}
    ids = {}

    def heading(match):
        tag, body = match.groups()
        title = unescape(re.sub(r"<[^>]*>", "", body)).lower()
        base = re.sub(r"[^\w -]", "", title).replace(" ", "-")
        slug = base
        i = ids.get(base, 0)
        while slug in ids:
            i += 1
            slug = f"{base}-{i}"
        ids[base] = i
        ids[slug] = 0
        return f'<{tag} id="{slug}">{body}</{tag}>'

    def link(match):
        url = unescape(match[1])
        if url.startswith("#") or web_link(url):
            return match[0]
        path = local_path(document, url)
        if not path:
            return "<a"
        key = f"arboretum-link:{len(links)}"
        links[key] = path
        return f'<a href="{key}"'

    def picture(match):
        path = local_path(document, unescape(match[1]))
        data = image(path) if path else None
        return f'<img src="{data}"' if data else "<img"

    def code(match):
        return "<pre><code>" + highlight(match[1], unescape(match[2])) + "</code></pre>"

    body = _html(source)
    body = re.sub(r"<(h[1-6])>(.*?)</\1>", heading, body, flags=re.S)
    body = re.sub(r'<a href="([^"]*)"', link, body)
    body = re.sub(r'<img src="([^"]*)"', picture, body)
    body = re.sub(r'<pre><code class="language-([^"]+)">(.*?)</code></pre>', code, body, flags=re.S)
    return body, links
