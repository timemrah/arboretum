"""Remote URL normalization.

The same repository shows up as https://github.com/o/r.git, git@github.com:o/r,
ssh://git@github.com/o/r.git, with or without .git, with different case. Two
URLs name the same repository when their keys are equal.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit, urlunsplit

# Hosts whose owner/repo part is case-insensitive.
_CASE_INSENSITIVE_HOSTS = {"github.com", "gitlab.com", "bitbucket.org", "codeberg.org"}

_SCP_LIKE = re.compile(r"^(?:(?P<user>[^@/]+)@)?(?P<host>[^:/]+):(?P<path>(?!//).*)$")


def _strip(path: str) -> str:
    path = path.rstrip("/")
    if path.endswith(".git"):
        path = path[:-4]
    return path.rstrip("/")


def key(url: str) -> str:
    """Comparison key for a remote URL: "host/path" or "file:/abs/path"."""
    url = url.strip()
    if "://" in url:
        parts = urlsplit(url)
        scheme = parts.scheme.lower()
        if scheme == "file":
            return "file:" + _strip(parts.path)
        host = (parts.hostname or "").lower()
        path = _strip(parts.path).lstrip("/")
    elif url.startswith("/") or url.startswith("."):
        return "file:" + _strip(url)
    else:
        m = _SCP_LIKE.match(url)
        if not m:
            return _strip(url)
        host = m.group("host").lower()
        path = _strip(m.group("path")).lstrip("/")
    if host in _CASE_INSENSITIVE_HOSTS:
        path = path.lower()
    return f"{host}/{path}"


def same(a: str, b: str) -> bool:
    return key(a) == key(b)


def redact(url: str) -> str:
    """URL safe to log or store: credentials removed."""
    if "://" not in url:
        return url
    parts = urlsplit(url)
    if parts.username is None and parts.password is None:
        return url
    netloc = parts.hostname or ""
    if parts.port:
        netloc += f":{parts.port}"
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


def repo_name(url: str) -> str:
    """Last path component without .git, used as the default folder name."""
    k = key(url)
    return k.rstrip("/").rpartition("/")[2] or k
