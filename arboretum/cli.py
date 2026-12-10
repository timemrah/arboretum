"""Command line: the same operations as the app (ARCHITECTURE component 7).

Exit codes: 0 fine, 1 error, 3 something needs the user's attention.
"""

from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

from arboretum import __version__, auth, engine, github
from arboretum.disk import DiskReport
from arboretum.syncrules import Mode
from arboretum.trash import TrashError
from arboretum.workspace import NeedsConfirmation, OpError, StatusRow, Workspace

EXIT_OK, EXIT_ERROR, EXIT_ATTENTION = 0, 1, 3


def _print_disk(rep: DiskReport) -> None:
    for p in rep.created:
        print(f"  created   {p}")
    for a, b in rep.moved:
        print(f"  moved     {a} -> {b}")
    for p in rep.removed_empty:
        print(f"  removed   {p} (empty)")
    for p in rep.orphaned:
        print(f"  orphan    {p} (no longer in the tree, kept)")
    for a, b in rep.needs_confirmation:
        print(f"  ask       {a} -> {b} (uncommitted changes; run 'arboretum relocate {a} {b} --yes')")
    for p in rep.problems:
        print(f"  problem   {p}")


def _fmt_row(r: StatusRow) -> str:
    lv = r.effective.level.label
    detail = ""
    if r.error:
        detail = f"error: {r.error}"
    elif r.repo:
        s = r.repo
        bits = [s.branch or "(detached)"]
        if s.upstream:
            bits.append(f"+{s.ahead} -{s.behind}")
        else:
            bits.append("no upstream")
        if s.changed:
            bits.append(f"{s.changed} changed")
        if s.untracked:
            bits.append(f"{s.untracked} untracked")
        if s.conflicted:
            bits.append(f"{s.conflicted} conflicted")
        if s.in_progress:
            bits.append(f"{s.in_progress} in progress")
        detail = "  ".join(bits)
    return f"{r.state.value:<12} {lv:<10} {r.path}  {detail}".rstrip()


def _print_results(results: list[engine.Result]) -> int:
    code = EXIT_OK
    for r in results:
        acts = f" [{', '.join(r.actions)}]" if r.actions else ""
        print(f"{r.outcome:<10} {r.path}  {r.message}{acts}".rstrip())
        if r.outcome == engine.ERROR:
            code = EXIT_ERROR
        elif r.outcome == engine.ATTENTION and code == EXIT_OK:
            code = EXIT_ATTENTION
    if not results:
        print("nothing to do")
    if any(r.message.endswith("login to the remote failed") for r in results):
        print("hint: log in with 'arboretum login'")
    return code


def cmd_init(ws: Workspace, a) -> int:
    adoption, result, rep = ws.init(Path(a.root), a.exclude or [])
    print(f"Root: {ws.root}")
    print(f"Tree: {len(ws.tree.entries)} repos, {len(ws.tree.all_folders())} folders")
    _print_scan(adoption, result)
    _print_disk(rep)
    return EXIT_OK


def _print_scan(adoption, result) -> None:
    for p in adoption.added:
        print(f"  added     {p}")
    for f in adoption.folders_added:
        print(f"  folder    {f}")
    for d, t in adoption.duplicates:
        print(f"  duplicate {d} (the tree places this repo at {t})")
    for p in adoption.conflicts:
        print(f"  conflict  {p}")
    for p in result.projects:
        print(f"  local     {p} (not in git, stays on this machine)")
    for p in result.no_remote:
        print(f"  no-remote {p} (repo without origin, stays on this machine)")
    for p in result.unreadable:
        print(f"  unreadable {p}")


def cmd_scan(ws: Workspace, a) -> int:
    adoption, result = ws.scan()
    _print_scan(adoption, result)
    if not (adoption.added or adoption.folders_added):
        print("tree unchanged")
    return EXIT_OK


def cmd_status(ws: Workspace, a) -> int:
    rows = ws.status(a.path or "", fetch=a.fetch)
    for r in rows:
        print(_fmt_row(r))
    for o in ws.state.orphans:
        print(f"{'orphan':<12} {'-':<10} {o}")
    if not rows:
        print("no repos in the tree")
    return EXIT_OK


def cmd_tree(ws: Workspace, a) -> int:
    t = ws.tree
    items = sorted([(f, "folder") for f in t.all_folders()] + [(p, "repo") for p in t.entries])
    for p, kind in items:
        depth = p.count("/")
        name = p.rpartition("/")[2]
        if kind == "repo":
            state = ws.status(p)[0].state.value if ws.cfg.root else "?"
            print(f"{'  ' * depth}{name}  [{state}] {t.entries[p].remote}")
        else:
            print(f"{'  ' * depth}{name}/")
    return EXIT_OK


def cmd_mkdir(ws, a) -> int:
    for p in a.paths:
        ws.mkdir(p)
        print(f"created {p}")
    return EXIT_OK


def cmd_place(ws, a) -> int:
    e = ws.place(a.remote, a.folder or "", a.name, a.branch)
    print(f"placed {e.path}  ({e.remote})")
    return EXIT_OK


def cmd_mv(ws, a) -> int:
    print(f"moved to {ws.move(a.src, a.dst)}")
    return EXIT_OK


def cmd_rm(ws, a) -> int:
    try:
        done = ws.remove(a.path, from_tree=a.tree, force=a.yes)
    except NeedsConfirmation as exc:
        print(f"refused: {exc}", file=sys.stderr)
        for w in exc.warnings:
            print(f"  {w}", file=sys.stderr)
        print("repeat with --yes to go ahead (folders go to the trash)", file=sys.stderr)
        return EXIT_ATTENTION
    for d in done:
        print(d)
    return EXIT_OK


def cmd_relocate(ws, a) -> int:
    try:
        ws.relocate(a.src, a.dst, force=a.yes)
    except NeedsConfirmation as exc:
        print(f"refused: {exc}; repeat with --yes", file=sys.stderr)
        return EXIT_ATTENTION
    print(f"moved {a.src} -> {a.dst}")
    return EXIT_OK


def cmd_level(ws, a) -> int:
    if a.path is None:
        for p, s in sorted(ws.cfg.levels.items()):
            print(f"{p or '(root)'}: {s}")
        if not ws.cfg.levels:
            print("no levels set (everything L0: nothing automatic)")
        return EXIT_OK
    eff = ws.set_level(a.path, a.level, a.clear)
    print(f"{a.path}: {eff.level.label}")
    return EXIT_OK


def cmd_fav(ws, a) -> int:
    if a.remove:
        for p in a.paths:
            ws.set_favorite(p, False)
    else:
        for p in a.paths:
            ws.set_favorite(p, True)
    for f in ws.favorites():
        print(f.path if f.present else f"{f.path}  (not on this computer)")
    if not ws.tree.favorites:
        print("no favorites")
    return EXIT_OK


def cmd_export(ws, a) -> int:
    print(f"wrote {ws.export(Path(a.file))}")
    return EXIT_OK


def cmd_import(ws, a) -> int:
    rep = ws.import_(Path(a.file), Path(a.root) if a.root else None)
    print(f"Root: {rep.root}")
    print(f"Tree: {len(ws.tree.entries)} repos, {len(ws.tree.all_folders())} folders")
    for p in rep.added_from_disk:
        print(f"  added     {p} (found on this machine)")
    for d, t in rep.duplicates:
        print(f"  elsewhere {d} is the repo the tree wants at {t}; "
              f"'arboretum relocate {d} {t}' moves it into place")
    for c in rep.conflicts:
        print(f"  conflict  {c.path}: kept this machine's version")
    _print_disk(rep.disk)
    return EXIT_ATTENTION if rep.conflicts or rep.disk.problems else EXIT_OK


def cmd_get(ws, a) -> int:
    return _print_results(ws.get(a.paths))


def cmd_sync(ws, a) -> int:
    if a.auto and (a.mode or a.message):
        print("error: --auto runs each folder's own automatic setting; no --mode or --message",
              file=sys.stderr)
        return EXIT_ERROR
    mode = Mode(a.mode or ("commit" if a.message else "sync"))
    if mode == Mode.COMMIT and not a.message:
        print("error: --mode commit needs --message", file=sys.stderr)
        return EXIT_ERROR
    return _print_results(ws.sync(a.paths, auto=a.auto, mode=mode, message=a.message))


def cmd_login(ws, a) -> int:
    if a.with_token:
        # Read from the terminal or stdin, never from argv: argv is visible to
        # every process on the machine.
        token = getpass.getpass("Token: ") if sys.stdin.isatty() else sys.stdin.readline()
    else:
        code = github.start_device_flow()
        print(f"Open {code.verification_uri} and enter the code {code.user_code}", flush=True)
        print("Waiting for GitHub...", flush=True)
        token = github.poll_device_flow(code)
    user = ws.login_with_token(token)
    print(f"Logged in to {auth.GITHUB} as {user.login}")
    if not user.can_read_private:
        print("warning: this token cannot read private repos (scope 'repo' missing)")
    return EXIT_OK


def cmd_logout(ws, a) -> int:
    still = ws.logout()
    print("Arboretum's GitHub login removed.")
    if still == "gh":
        print("The GitHub CLI is still logged in and will be used; 'gh auth logout' stops that.")
    return EXIT_OK


def cmd_whoami(ws, a) -> int:
    found = ws.whoami()
    if found is None:
        print(f"{auth.GITHUB}: not logged in")
        return EXIT_ATTENTION
    user, source = found
    print(f"{auth.GITHUB}: {user.login} (from {source})")
    if not user.can_read_private:
        print("warning: this login cannot read private repos (scope 'repo' missing)")
    return EXIT_OK


def cmd_repos(ws, a) -> int:
    rows = ws.repos(forks=a.forks, archived=a.archived)
    for row in rows:
        r = row.repo
        flags = [f for f, on in (("private", r.private), ("fork", r.fork), ("archived", r.archived)) if on]
        flag = f" [{', '.join(flags)}]" if flags else ""
        where = ", ".join(row.placed) if row.placed else "not placed"
        print(f"{r.full_name}{flag}  {where}")
    loose = sum(1 for row in rows if not row.placed)
    print(f"{len(rows)} repos, {loose} not placed")
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="arboretum", description="Carry a folder tree of git repositories between machines.")
    ap.add_argument("--version", action="version", version=f"arboretum {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init", help="choose the root folder and adopt what is there")
    p.add_argument("root")
    p.add_argument("--exclude", action="append", help="root-relative folder never to read")
    p.set_defaults(fn=cmd_init)

    p = sub.add_parser("scan", help="add repos and folders found on disk to the tree")
    p.set_defaults(fn=cmd_scan)

    p = sub.add_parser("status", help="state of every repo")
    p.add_argument("path", nargs="?")
    p.add_argument("--fetch", action="store_true", help="fetch before reading status")
    p.set_defaults(fn=cmd_status)

    p = sub.add_parser("tree", help="print the tree")
    p.set_defaults(fn=cmd_tree)

    p = sub.add_parser("mkdir", help="create tree folders")
    p.add_argument("paths", nargs="+")
    p.set_defaults(fn=cmd_mkdir)

    p = sub.add_parser("place", help="assign a remote repo to a folder (no clone)")
    p.add_argument("remote")
    p.add_argument("folder", nargs="?")
    p.add_argument("--name")
    p.add_argument("--branch")
    p.set_defaults(fn=cmd_place)

    p = sub.add_parser("mv", help="move or rename")
    p.add_argument("src")
    p.add_argument("dst")
    p.set_defaults(fn=cmd_mv)

    p = sub.add_parser("rm", help="free a local copy, or remove from the tree with --tree")
    p.add_argument("path")
    p.add_argument("--tree", action="store_true", help="remove from the tree on every machine")
    p.add_argument("--yes", action="store_true", help="go ahead despite unsaved work")
    p.set_defaults(fn=cmd_rm)

    p = sub.add_parser("relocate", help="move an existing repo into its tree position")
    p.add_argument("src")
    p.add_argument("dst")
    p.add_argument("--yes", action="store_true")
    p.set_defaults(fn=cmd_relocate)

    p = sub.add_parser("level", help="show or set the automatic sync setting "
                                     "(L0 off, L2 auto sync, L3 auto commit and sync)")
    p.add_argument("path", nargs="?")
    p.add_argument("level", nargs="?")
    p.add_argument("--clear", action="store_true")
    p.set_defaults(fn=cmd_level)

    p = sub.add_parser("fav", help="list favorite folders, or star / unstar some")
    p.add_argument("paths", nargs="*")
    p.add_argument("--remove", action="store_true", help="unstar the paths given")
    p.set_defaults(fn=cmd_fav)

    p = sub.add_parser("export", help="write the tree file")
    p.add_argument("file")
    p.set_defaults(fn=cmd_export)

    p = sub.add_parser("import", help="set up or update from a tree file")
    p.add_argument("file")
    p.add_argument("--root")
    p.set_defaults(fn=cmd_import)

    p = sub.add_parser("get", help="clone placeholders (Getir)")
    p.add_argument("paths", nargs="*")
    p.set_defaults(fn=cmd_get)

    p = sub.add_parser("sync", help="sync downloaded repos now, or with --auto the timer run")
    p.add_argument("paths", nargs="*")
    p.add_argument("--auto", action="store_true")
    p.add_argument("--mode", choices=[m.value for m in Mode],
                   help="pull: only bring in commits; push: only send your commits; "
                        "sync (default): pull and push; "
                        "commit: commit changes first (needs --message)")
    p.add_argument("-m", "--message", help="commit message for --mode commit")
    p.set_defaults(fn=cmd_sync)

    p = sub.add_parser("login", help="log in to GitHub (device code in the browser)")
    p.add_argument("--with-token", action="store_true",
                   help="read a personal access token from the terminal or stdin")
    p.set_defaults(fn=cmd_login)

    p = sub.add_parser("logout", help="forget Arboretum's GitHub login")
    p.set_defaults(fn=cmd_logout)

    p = sub.add_parser("whoami", help="show the GitHub login in use")
    p.set_defaults(fn=cmd_whoami)

    p = sub.add_parser("repos", help="list your GitHub repos and where they are placed")
    p.add_argument("--forks", action="store_true", help="include forks")
    p.add_argument("--archived", action="store_true", help="include archived repos")
    p.set_defaults(fn=cmd_repos)
    return ap


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    # No arguments, or just a tree file (double-click): the app window.
    # --background: started at login, only the top bar icon (D51).
    if not argv or argv == ["--background"] or (
            len(argv) == 1 and argv[0].endswith(".arboretum") and not argv[0].startswith("-")):
        from arboretum.gui.app import main as gui_main
        return gui_main(argv)
    args = build_parser().parse_args(argv)
    try:
        ws = Workspace.load()
        return args.fn(ws, args)
    except (OpError, TrashError, github.GitHubError, auth.AuthError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    except KeyboardInterrupt:
        print("cancelled", file=sys.stderr)
        return EXIT_ERROR
