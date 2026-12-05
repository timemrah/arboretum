# Architecture

Status: **proposal**, settled where DECISIONS says so. Parts that depend on an
open question name it (Qn, see OPEN-QUESTIONS.md).

## Overview

```
 GitHub (later SSH servers) ── source of truth for code
      ▲  clone · fetch · merge --ff-only        (never push)
      │
 machine A: Arboretum ── root ~/PROJECTS/...  (placeholders + fetched repos)
      │  export
      ▼
   my-tree.arboretum ── carried by the user (USB, mail, any sync) ──▶ machine B: import
```

No account, no server, no mirror (D14). The tree file is the only thing that
moves between machines, and the user moves it (D15).

## Components

| # | Part | Job |
|---|---|---|
| 1 | core | tree model, path rules, URL normalization, plan = diff(tree, disk), status model. Pure, unit-tested |
| 2 | gitops | wrapper over `git` CLI: clone, fetch, `status --porcelain=v2 --branch`, `merge --ff-only`. Env `GIT_TERMINAL_PROMPT=0`, ssh `BatchMode=yes`, timeouts |
| 3 | scanner | walk root, find repos (dir with `.git`; do not descend into a repo), read `origin`, emit entries with relative paths |
| 4 | treefile | export / import / re-import of `.arboretum` files, validation, merge into the active tree |
| 5 | auth | per remote host: get credentials, store in libsecret, hand them to git without argv or files (Q10) |
| 6 | sources | list the user's repos for the "clone here" picker: GitHub REST first, SSH later (Q5) |
| 7 | CLI `arboretum` | scan, import, export, plan, apply, get, status, sync. Claude verifies through it; a background job can run it |
| 8 | GTK4/Adw app | first run: pick root. File browser over root (D21): navigate, new folder, rename, "clone a repo here" with GitHub repo picker, entry state, Getir (one / whole folder), import wizard, export, settings |
| 9 | background | periodic fetch + notifications (Q6, Q7) |

The GUI holds no logic the CLI lacks. Everything testable lives in 1-6.

## Data

### Tree file `<name>.arboretum`

```json
{
  "format": "arboretum-tree",
  "version": 1,
  "root_hint": "~/PROJECTS",
  "folders": ["TEST"],
  "entries": [
    {"path": "WEB/example-site", "remote": "https://github.com/someone/example-site.git"},
    {"path": "DESKTOP/player", "remote": "https://github.com/someone/music-player.git",
     "branch": null, "clone": {"filter": null}}
  ]
}
```

- `path`: POSIX, relative to root, unique key. The local name may differ from
  the remote's repo name.
- `branch`: null = remote default branch.
- `folders`: extra folders that hold no repo (Q12). Ancestors of entries are
  implied, not listed.
- `root_hint`: suggestion only; the importing machine chooses its root.
- Written sorted by path, indent 2, trailing newline.
- Never contains credentials, machine ids, or local state. It does reveal repo
  names and URLs, so the user should not publish it if repos are private.
- The `.deb` registers the MIME type, so double-clicking the file opens the
  import wizard.

### Local (per machine)

| Path | Holds |
|---|---|
| `~/.config/arboretum/config.json` | root, machine display name, sync interval, settings |
| `~/.config/arboretum/tree.json` | the active tree (same schema as the tree file) |
| `~/.local/state/arboretum/state.json` | cached status per entry, last fetch times |
| libsecret | tokens, keyed by remote host |

JSON: the stdlib reads and writes it and no human edits these files (D10).

## Import flow

1. Open the file: double-click, Open dialog, or `arboretum import <file>`.
2. Validate. Show summary: folders, repos, remote hosts needed.
3. Choose root (default: expanded `root_hint`).
4. Plan against disk: repos already present with matching origin count as
   fetched; conflicts are listed (Q19 for repos present at other paths).
5. Create folders and placeholders. Needs no network, no login.
6. Ask for the login of each remote host when it is first needed (first Getir
   of a private repo, or right away if the user wants). Public repos need none.

Re-importing a changed file applies the differences with the rules below.

## Entry state on disk

| Disk at `root/path` | State | Action |
|---|---|---|
| missing | — | create empty dir → placeholder |
| empty dir | placeholder | Getir: `git clone <remote> <dir>` (git accepts an existing empty dir) |
| repo, origin matches remote | fetched | sync rules below |
| repo, origin differs | conflict | report only |
| non-empty, not a repo | conflict | report only |

No marker file inside placeholders: it would block the clone. Remote URLs are
compared normalized (scheme, `.git` suffix, host case, ssh vs https form of the
same GitHub repo).

## Sync rules (fetched entry)

1. `git fetch --prune`.
2. Clean tree, on a branch with upstream, behind and not ahead → `git merge --ff-only @{u}`.
3. Dirty, ahead, diverged, detached, no upstream → report, change nothing.
4. Never push.

## Re-import: changes between the active tree and a newer tree file

Entries are keyed by path; a removed path plus an added path with the same
normalized remote is a move.

| Change | Placeholder here | Fetched here |
|---|---|---|
| entry added | create placeholder | — |
| entry moved | move dir | clean: ask, then move; dirty: report |
| entry removed | remove the empty dir | mark orphan, never delete |
| remote changed | update tree only | report; offer `git remote set-url` |

## Auth and transport (Q10)

- GitHub over HTTPS. Token stored in libsecret per host, or taken from `gh` if
  the user has it logged in.
- Git receives the token through `GIT_ASKPASS` pointing at a helper that reads
  it from the child's environment. Never in argv, URLs, or files.
- SSH remotes (later): the user's `~/.ssh/config` and agent; the app never
  prompts for a passphrase; failure is reported.

## Packaging (D17)

- `.deb`, `Architecture: all`, built by a script with `dpkg-deb --build` from a
  staged tree. Attached to GitHub Releases.
- Depends: `python3 (>= 3.13)`, `python3-gi`, `gir1.2-gtk-4.0`, `gir1.2-adw-1`,
  `gir1.2-secret-1`, `git`.
- Installs: code under `/usr/lib/arboretum/`, launcher `/usr/bin/arboretum`,
  desktop file, icon, AppStream metainfo, MIME definition for `.arboretum`,
  locale files.
- Check with `lintian` before release.

## Roadmap

| M | Scope | Blocked by |
|---|---|---|
| M0 | repo + docs | done |
| M1 | core, gitops, scanner, tree file import/export, create tree, get, status; CLI; tests | — (defaults for Q11, Q13, Q16) |
| M2 | GitHub login, repo list for the picker, Getir of private repos | Q5, Q10 |
| M3 | GTK4/Adw app: file browser over root, folders, clone here, Getir, import wizard, export | R1 |
| M4 | `.deb`, end-user README, first GitHub Release | — |
| M5 | updating: periodic fetch, notifications | Q6, Q7 |
| M6 | notice GitHub repos not placed in the tree yet | — |
| M7 | SSH servers | — |
| later | macOS, Windows; automatic tree sharing (Q18) | — |

First usable release = M1-M4.
