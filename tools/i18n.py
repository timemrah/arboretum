"""Compile po/*.po into build/locale/<lang>/LC_MESSAGES/arboretum.mo and
extract msgids from the GUI into po/arboretum.pot.

Debian's gettext tools are not needed: the formats are simple.
  python3 tools/i18n.py extract   # refresh po/arboretum.pot
  python3 tools/i18n.py compile   # build .mo files
  python3 tools/i18n.py check     # every msgid in the code has a Turkish msgstr
"""

from __future__ import annotations

import ast
import struct
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PO = REPO / "po"
DOMAIN = "arboretum"


def _unquote(s: str) -> str:
    return ast.literal_eval(s)


def parse_po(path: Path) -> dict[str | tuple[str, str], str | list[str]]:
    """msgid -> msgstr, or (msgid, msgid_plural) -> [msgstr[0], ...]."""
    out: dict = {}
    cur: dict[str, object] = {}
    field = None

    def flush():
        if "msgid" in cur:
            if "msgid_plural" in cur:
                forms = [cur[k] for k in sorted(k for k in cur if k.startswith("msgstr["))]
                out[(cur["msgid"], cur["msgid_plural"])] = forms
            else:
                out[cur["msgid"]] = cur.get("msgstr", "")
        cur.clear()

    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            if not line:
                flush()
                field = None
            continue
        if line.startswith('"'):
            cur[field] = cur[field] + _unquote(line)
            continue
        key, _, rest = line.partition(" ")
        if key == "msgid" and "msgid" in cur and ("msgstr" in cur or "msgstr[0]" in cur):
            flush()
        field = key
        cur[key] = _unquote(rest)
    flush()
    return out


def write_mo(catalog: dict, dest: Path) -> None:
    pairs = []
    for k, v in catalog.items():
        if isinstance(k, tuple):
            if not all(v):
                continue
            pairs.append(((k[0] + "\0" + k[1]).encode(), "\0".join(v).encode()))
        elif v or k == "":
            pairs.append((k.encode(), v.encode()))
    pairs.sort()
    n = len(pairs)
    ids = b"".join(k + b"\0" for k, _ in pairs)
    strs = b"".join(v + b"\0" for _, v in pairs)
    header = 7 * 4
    o_ids, o_strs = header, header + n * 8
    o_data = o_strs + n * 8
    id_tab, str_tab = [], []
    pos = o_data
    for k, _ in pairs:
        id_tab.append((len(k), pos))
        pos += len(k) + 1
    for _, v in pairs:
        str_tab.append((len(v), pos))
        pos += len(v) + 1
    data = struct.pack("<7I", 0x950412DE, 0, n, o_ids, o_strs, 0, 0)
    data += b"".join(struct.pack("<2I", *t) for t in id_tab)
    data += b"".join(struct.pack("<2I", *t) for t in str_tab)
    data += ids + strs
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)


def extract() -> list[str | tuple[str, str]]:
    """msgids of _("...") and ngettext("...", "...", n) calls in the GUI."""
    found: list = []
    for py in sorted((REPO / "arboretum" / "gui").rglob("*.py")):
        tree = ast.parse(py.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
                continue
            args = node.args
            if node.func.id == "_" and args and isinstance(args[0], ast.Constant):
                key = args[0].value
            elif node.func.id == "ngettext" and len(args) >= 2 and all(
                    isinstance(a, ast.Constant) for a in args[:2]):
                key = (args[0].value, args[1].value)
            else:
                continue
            if key not in found:
                found.append(key)
    return found


def _q(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else "compile"
    if cmd == "extract":
        lines = ['msgid ""', 'msgstr "Content-Type: text/plain; charset=UTF-8\\n"', ""]
        for k in extract():
            if isinstance(k, tuple):
                lines += [f"msgid {_q(k[0])}", f"msgid_plural {_q(k[1])}", 'msgstr[0] ""',
                          'msgstr[1] ""', ""]
            else:
                lines += [f"msgid {_q(k)}", 'msgstr ""', ""]
        (PO / f"{DOMAIN}.pot").write_text("\n".join(lines), encoding="utf-8")
        return 0
    if cmd == "check":
        tr = parse_po(PO / "tr.po")
        missing = [k for k in extract() if not tr.get(k)]
        for k in missing:
            print(f"untranslated: {k!r}")
        return 1 if missing else 0
    for po in sorted(PO.glob("*.po")):
        write_mo(parse_po(po), REPO / "build" / "locale" / po.stem / "LC_MESSAGES" / f"{DOMAIN}.mo")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
