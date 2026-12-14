"""Small UTF-8 documents for the embedded editor. Paths are checked by Workspace."""

from __future__ import annotations

import codecs
import os
import re
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path

# Bound both the synchronous read and the amount of text laid out by GTK.
LIMIT = 2 * 1024 * 1024
CONTROL = re.compile(rb"[\x00-\x08\x0b\x0e-\x1f]")


class FileChanged(Exception):
    """The original is no longer safe to replace."""


@dataclass(frozen=True)
class Document:
    root: Path
    path: str
    original: bytes

    @property
    def text(self) -> str:
        return self.original.decode("utf-8-sig")

    def encode(self, text: str) -> bytes:
        # GtkTextBuffer retains existing separators. Match CRLF for new lines too.
        if b"\r\n" in self.original and b"\n" not in self.original.replace(b"\r\n", b""):
            text = text.replace("\r\n", "\n").replace("\n", "\r\n")
        encoding = "utf-8-sig" if self.original.startswith(codecs.BOM_UTF8) else "utf-8"
        return text.encode(encoding)


def read_bytes(target: Path) -> bytes | None:
    if not target.is_file() or target.stat().st_size > LIMIT:
        return None
    with target.open("rb") as stream:
        data = stream.read(LIMIT + 1)
    if len(data) > LIMIT or CONTROL.search(data):
        return None
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return data


def replace(target: Path, original: bytes, data: bytes) -> None:
    # Write beside the original so an interrupted save cannot truncate it.
    info = target.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not os.access(target, os.W_OK):
        raise PermissionError(str(target))
    stream = tempfile.NamedTemporaryFile(dir=target.parent, prefix=".arboretum-", delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        current = target.lstat()
        if not os.path.samestat(info, current) or current.st_size != len(original):
            raise FileChanged
        if target.read_bytes() != original:
            raise FileChanged
        temp.chmod(stat.S_IMODE(current.st_mode) & 0o777)
        os.replace(temp, target)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise
