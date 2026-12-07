# Architecture

Status: design settled through rounds R1-R8 (DECISIONS D21-D38). Change it
only with a new DECISIONS entry.

## Overview

```
 GitHub (later SSH servers) ── source of truth for code
      ▲  clone · fetch · pull · push   (push only where the user enabled it)
      │
 machine A: Arboretum ── root ~/PROJECTS/...  (placeholders + fetched repos)
      │  export
      ▼
   my-tree.arboretum ── carried by the user (USB, mail, any sync) ──▶ machine B: import
```

No account, no server, no mirror for now (D14). The tree is the only thing
that moves between machines: as a file the user carries (D15), through a
synced folder (D27), later through a hosted account (D28).

## Components

| # | Part | Job |
|---|---|---|
| 1 | core | tree model, path rules, URL normalization, plan = diff(tree, disk), status model. Pure, unit-tested |
| 2 | gitops | wrapper over `git` CLI: clone, fetch, `status --porcelain=v2 --branch`, `merge --ff-only`, `rebase`/`rebase --abort`, add/commit, push. Env `GIT_TERMINAL_PROMPT=0`, ssh `BatchMode=yes`, timeouts |
| 3 | scanner | walk root, find repos (dir with `.git`; do not descend into a repo), read `origin`, emit entries with relative paths |
| 4 | treestore | tree storage behind one interface (see "Tree stores"): export / import, synced-folder file, later hosted account; validation; 3-way merge into the active tree |
| 5 | auth | per remote host: token from libsecret (a login made in Arboretum) or from `gh` (D32); handed to git only through the child's environment (D40) |
| 6 | sources | list the user's repos for the repos panel: GitHub REST (D36), SSH servers (D38) |
| 7 | CLI `arboretum` | init, scan, status, tree, mkdir, place, mv, rm, relocate, level, export, import, get, sync, login, logout, whoami, repos. Claude verifies through it; a background job can run it |
| 8 | GTK4/Adw app (`arboretum/gui`) | first run: pick root, choose folders (D41). Full file manager over root (D22). Repos side panel to place repos into the selected or current folder (D23, D43). Per-folder/repo sync level and one-shot actions (D24). Import, export, GitHub login. See "GTK app" |
| 9 | background | systemd user timer runs `arboretum sync --auto` (D33); notifications only for conflict, failed push, expired login |

The GUI holds no logic the CLI lacks. Everything testable lives in 1-6.

## Data

### Tree file `<name>.arboretum`

```json
{
  "format": "arboretum-tree",
  "version": 1,
  "revision": {"id": "c1f3...", "parent": "9ab2...", "at": "2026-12-05T14:00:00Z", "by": "desktop"},
  "root_hint": "~/PROJECTS",
  "folders": ["TEST"],
  "entries": [
    {"path": "WEB/example-site", "remote": "https://github.com/someone/example-site.git"},
    {"path": "DESKTOP/player", "remote": "https://github.com/someone/music-player.git",
     "branch": null}
  ]
}
```

- `path`: POSIX, relative to root, unique key. The local name may differ from
  the remote's repo name.
- `branch`: null = remote default branch.
- `folders`: tree folders that hold no repo, e.g. a category the user just
  created (D21). Ancestors of entries are implied, not listed. Which non-git
  folders count as tree folders: D29.
- `root_hint`: suggestion only; the importing machine chooses its root.
- `revision`: new random id on every change, `parent` = the revision it was
  based on, `by` = machine display name. Lets any store tell "newer", "same"
  and "diverged" apart (D28).
- Written sorted by path, indent 2, trailing newline.
- Never contains credentials, machine ids, local state, or sync levels (sync
  levels are per machine, D26). It does reveal repo
  names and URLs, so the user should not publish it if repos are private.
- The `.deb` registers the MIME type, so double-clicking the file opens the
  import wizard.

### Local (per machine)

| Path | Holds |
|---|---|
| `~/.config/arboretum/config.json` | machine id (UUID, generated once), display name, root, sync interval, sync levels per path (D24, D26), configured tree store, settings. Self-contained so a hosted account can store it later (D28) |
| `~/.config/arboretum/tree-base.json` | last tree revision this machine agreed with a store; base for 3-way merge |
| `~/.config/arboretum/tree.json` | the active tree (same schema as the tree file) |
| `~/.local/state/arboretum/state.json` | cached status per entry, last fetch times |
| `~/.local/state/arboretum/backups/tree-<UTC stamp>.arboretum` | copy of the tree taken before a root change replaces it (D45) |
| libsecret | tokens, keyed by remote host |

JSON: the stdlib reads and writes it and no human edits these files (D10).

## Tree stores (D27, D28)

```python
class TreeStore(Protocol):
    def load(self) -> Tree | None: ...          # latest tree in the store
    def save(self, tree: Tree) -> None: ...     # write; may raise Conflict
    def watch(self, on_change) -> Cancel: ...   # optional; polling allowed
```

| Backend | When | Notes |
|---|---|---|
| file | manual export / import | one-off; import = merge |
| synced folder | user picks a folder (cloud drive, Syncthing) | app writes `<name>.arboretum` there on every tree change, watches it (Gio file monitor), offers to apply changes from other machines |
| hosted account | later (D28) | HTTP API on the maintainer's service; same Tree JSON |

Merge: entry-level 3-way between `tree-base.json`, local tree and store tree.
Non-overlapping changes merge silently; the same path changed differently on
both sides is shown to the user to pick. Write the file atomically (temp name
+ rename) so a sync tool never uploads half a file. A sync tool's conflict copy
(e.g. "name (conflicted copy).arboretum") is detected and merged the same way.

## Import flow

1. Open the file: double-click, Open dialog, or `arboretum import <file>`.
2. Validate. Show summary: folders, repos, remote hosts needed.
3. Choose root: the user picks it; `root_hint` only pre-fills the field. The CLI
   requires `--root`. "/", the home folder and system folders are refused (D39).
4. Plan against disk: repos already present with matching origin count as
   fetched; conflicts are listed; repos found at other paths in the root get
   "move into place / leave" (D31).
5. Create folders and placeholders. Needs no network, no login.
6. Ask for the login of each remote host when it is first needed (first Getir
   of a private repo, or right away if the user wants). Public repos need none.

Re-importing a changed file applies the differences with the rules below.

## Changing the root (D45)

Main menu "Change Projects Folder…": pick a folder (`check_root` rules), then
**Carry the Tree** (`Workspace.change_root_carry`: the current tree goes
through the first-import path into the new root, levels kept, D31 relocation
offers) or **Start Over** (`change_root_fresh`: empty tree, levels and the
merge base cleared, then `init`). Both: the tree is backed up first; the old
root is never touched; exclusions, orphans and last results are reset because
they describe the old folder; the folder choice (D41) opens with the
machine's current exclusions switched off. A failure restores the in-memory
state, so the app stays on the old root.

## Progress of long work (D47)

`progress.Progress` events (step, path, done/total, git phase, percent,
detail) go to an optional `report` callable that `Workspace.get`, `sync`,
`publish_plan` and `publish` accept. Git runs with `--progress` only when a
reporter is given (`gitops.run_reporting`: stderr read as it comes, split on
`\r`/`\n`, progress lines parsed by `progress.parse_git` and left out of the
error output; the command runs in its own process group so a timeout ends
its helpers too). `Workspace._run_entries` adds how many repos of the run are
finished. The GUI's `MainWindow.report` is thread-safe and redraws at most
ten times a second; `labels.progress_text` turns an event into the bar's
line and fraction.

## Publishing a folder (D46)

`Workspace.publish_plan(path)` walks the folder (no symlinks followed,
`.git` skipped): file count, size, files over 100 MB, nested git repos.
Refused: the root, a repo or a path inside one, a folder holding tree
entries, a folder with an origin already. `Workspace.publish(path, name,
private)`: name free on the account (`GET /repos/<login>/<name>`), `git init
-b main` if needed, one "Initial commit" of everything (`.gitignore` holds)
when there is no commit yet, then `POST /user/repos` (`auto_init` false),
`remote add origin`, the tree records the entry (tree folders below it
dropped) and saves, then `push -u` with the token in the environment (D40).
A failed push leaves the folder linked and recorded; a later sync pushes it
once the level allows, or the user retries.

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

## File manager (D22)

Over the root, like the desktop file manager: grid/list view, double-click a
folder to enter it (repo folders too), double-click a file to open it with the
system's default app (`Gtk.FileLauncher`). New folder, rename, move, copy,
delete to trash (`Gio.File.trash`). `.git` folders hidden. Repo folders carry
a state badge; placeholders look distinct.

Operations that change the tree (create, rename or move a tree folder or a
repo folder) update `tree.json` in the same step.

Deleting a fetched repo folder asks (D35): "Yalnız bu bilgisayardan kaldır"
(trash the folder, recreate the empty placeholder) or "Ağaçtan çıkar" (trash
it and drop the entry). Unpushed commits or uncommitted changes are warned
about first. Deleting a placeholder drops the entry.

## Placing repos (D23)

A side panel lists the user's remote repos (GitHub first). The user selects
one or more and assigns them to the current folder. Each becomes an entry
with an empty folder (placeholder); nothing is cloned unless the folder's sync
level says so or the user chooses Getir. Repos already placed are marked in
the panel.

## Sync levels (D24)

Every folder and repo has a level; unset means inherited from the parent. The
root's level is the machine's global mode: Serbest = L0, full sync = L2 or L3.

| Level | UI (tr) | Effect, applied periodically and on demand |
|---|---|---|
| L0 | Serbest | nothing by itself; Getir and Şimdi senkronla by hand |
| L2 | Senkron | clone if missing; fetch; fast-forward when clean; push local commits; rebase local commits onto remote when diverged |
| L3 | Senkron(commit) | L2 + commit uncommitted changes first |

L1 ("İndir ve güncel tut", pull only) was retired (D44). The numbers stay so
stored L2/L3 keep their meaning; a stored L1 is read as L0 and cannot be set.
For L0 the trigger means nothing: the GUI disables it.

One-shot actions on any folder or repo, independent of level:
- **Getir / Hepsini indir**: clone every missing repo below.
- **Şimdi senkronla**: pull and push once the repos below that are downloaded;
  not-downloaded ones are left alone (D48). Auto-commit only where L3.

Trigger (D34): every folder/repo is also automatic (applied on the timer,
every 15 min and at app start, D33) or manual (applied only on "Şimdi
senkronla"). Inherited like levels; root default automatic. Levels and
triggers are per machine (D26).

Lowering a level never removes a clone; it only stops syncing.

### Rules per repo (D25)

1. `git fetch --prune`.
2. L3 and dirty: `git add -A` (respects .gitignore) and commit with message
   `Arboretum auto-commit (<machine name>)`.
3. Dirty after step 2 (L2 with local edits): report, change nothing else.
4. Behind, not ahead: `git merge --ff-only @{u}`.
5. L2/L3, ahead, not behind: `git push`.
6. L2/L3, diverged: `git rebase @{u}`; on conflict `git rebase --abort` and
   report; on success push.
7. Detached HEAD, no upstream, rebase/merge already in progress: report.
8. Never force push, never leave the repo mid-rebase or mid-merge.

## Applying a newer tree (re-import or store change)

Entries are keyed by path; a removed path plus an added path with the same
normalized remote is a move.

| Change | Placeholder here | Fetched here |
|---|---|---|
| entry added | create placeholder | — |
| entry moved | move dir | clean: move; uncommitted changes: ask first (D35) |
| entry removed | remove the empty dir | mark orphan, never delete |
| remote changed | update tree only | report; offer `git remote set-url` |

## Auth and transport (D32, D40)

- GitHub over HTTPS. Token sources, first match wins: libsecret entry for the
  host (device flow or pasted token, checked against `/user` before saving),
  then `gh auth token`. Logging out removes only Arboretum's own entry.
- Device flow with the registered OAuth App (client id in `github.py`), scopes
  `repo read:org`. Tokens do not expire (refreshing would need a client
  secret, which a public app cannot hold).
- Git receives the token through the child's environment only: `GIT_CONFIG_*`
  variables clear every credential helper for `https://github.com` and add an
  inline helper that prints `$ARBORETUM_GIT_TOKEN` on `get` and ignores
  `store`/`erase`. Never in argv, URLs, or files; the user's own helpers
  never see the token. No token: git runs with the user's own setup.
- Clone failing with "not found" on GitHub while logged in: the API decides
  between "repo exists" (error shown as is) and "deleted, or this login cannot
  see it".
- REST: `/user` (login, scopes), `POST /user/repos` (D46), `/user/repos` with
  `affiliation=owner,organization_member`, paginated by the `Link` header;
  the token is only ever sent to `https://api.github.com`.
- SSH remotes (D38): the user's `~/.ssh/config` and agent; the app never
  prompts for a passphrase; failure is reported.

## GTK app (M3)

| Module | Holds |
|---|---|
| `browse` (core) | one folder's items: disk merged with the tree (kinds folder, repo, loose repo, project, dir, file, link) |
| `gui/app` | `Adw.Application` `io.github.timemrah.Arboretum`, CSS, about |
| `gui/window` | main window: welcome page, list over the current folder with a folder bar (sync level and trigger drop-downs that save at once, asking first before a level that pushes; Get All, Sync Now), a Get button on repos not downloaded and Remove From Computer (D35 local free, to the trash) on downloaded ones, row menus and right-click, address row (breadcrumbs in their own row under the header bar, scrolled to the end when deep), tasks, import/export, auto sync |
| `gui/repos` | GitHub repos panel (`Workspace.repos`), placing into the folder selected in the list, else the open one (`browse.place_target`, D43), target shown above the button; placed repos tinted green, filter All / Not Placed / Placed; auto Getir when the folder's level is above L0 (D23) |
| `gui/terminal` | terminal panel (D49): one VTE shell per repo keyed by tree path, started lazily in `disk.safe_path(root, path)`, kept while hidden; follows `browse.terminal_target` (selected downloaded or loose repo, else the entry containing the open folder, else unchanged); `prune` closes shells whose folder is gone; optional import (`terminal.AVAILABLE`) |
| `gui/tray` | top bar icon (D50): StatusNotifierItem at `/StatusNotifierItem` and com.canonical.dbusmenu at `/MenuBar`, served with Gio only; registers with `org.kde.StatusNotifierWatcher` whenever it appears; no GTK import; tested on `Gio.TestDBus` with a fake watcher |
| `gui/dialogs` | name prompt, confirm, sync settings, first-run folder choice (D41), device-flow login |
| `gui/labels` | every user-facing word for core values, translated in one place |
| `gui/i18n` | gettext; `build/locale` when running from the repo, else the system |

- Workspace calls that touch disk or network run in a worker thread, one at a
  time (`run_task`); the UI thread only lists folders and draws.
- The right-hand side is one `Gtk.Stack` in the `Adw.OverlaySplitView`
  sidebar: repos panel or terminal panel, switched by two header toggles that
  turn each other off (D49); the terminal page widens the sidebar.
- Double-click enters a folder or opens a file with the default app; single
  click selects. Rows of downloaded repos get their git status after the
  listing, off the UI thread.
- While the app is open, entries with an automatic trigger and level > L0 are
  synced at start and every `sync_interval_minutes` (D33); the systemd timer
  for a closed app is M5.
- Closing the window hides it once a root exists; the app stays (held by the
  tray) until Quit (D50). `arboretum --background` builds the window without
  showing it (autostart, D51); the next activation presents it.
- Translations: `po/tr.po`, compiled by `tools/i18n.py` (no gettext tools
  needed); `tools/i18n.py check` fails on any untranslated GUI string.
- Screenshots for checks: `ARBORETUM_SNAPSHOT=<png>` renders the window after
  `ARBORETUM_SNAPSHOT_DELAY` ms and quits; `ARBORETUM_START` (folder),
  `ARBORETUM_SIDEBAR=1`, `ARBORETUM_TERMINAL=1`, `ARBORETUM_SELECT=<path>` (select a row), `ARBORETUM_ACTION=win.<name>[:<path>]`. Run under
  `gtk4-broadwayd` so nothing opens on the user's screen. Snapshot runs never
  create the tray. To check tray, close-to-hide or `--background` without
  touching the user's session, run the app under `dbus-run-session` with
  `ADW_DISABLE_PORTAL=1 GTK_A11Y=none GIO_USE_VFS=local` (a private bus has no
  portal; libadwaita would hang waiting for it). Override `do_startup` in a
  subclass for hooks: vfuncs cannot be monkeypatched.

## Packaging (D17)

- `.deb`, `Architecture: all`, built by a script with `dpkg-deb --build` from a
  staged tree. Attached to GitHub Releases.
- Depends: `python3 (>= 3.13)`, `python3-gi`, `gir1.2-gtk-4.0`, `gir1.2-adw-1`,
  `gir1.2-secret-1`, `gir1.2-vte-3.91` (terminal panel, D49), `git`.
- Recommends: `gnome-shell-extension-appindicator` (the top bar icon, D50).
- Installs: code under `/usr/lib/arboretum/`, launcher `/usr/bin/arboretum`,
  desktop file, icon, AppStream metainfo, MIME definition for `.arboretum`,
  locale files.
- Check with `lintian` before release.

## Roadmap

| M | Scope | Blocked by |
|---|---|---|
| M0 | repo + docs | done |
| M1 | core, gitops, scanner, tree file import/export, create tree, get, status, sync levels engine; CLI; tests | done |
| M2 | GitHub login, repo list for the panel (D36), Getir of private repos | done (CLI; login screen comes with M3) |
| M3 | GTK4/Adw app: file manager, repos panel, levels and actions, import wizard, export | first slice done; waiting for the maintainer's hands-on check |
| M4 | `.deb`, end-user README, first GitHub Release | — |
| M5 | sync levels applied in background, notifications, synced-folder tree store (D27) | — |
| M6 | "yerleşmemiş" and "yeni" marks in the repos panel (D36) | — |
| M7 | SSH servers | — |
| later | macOS, Windows; hosted account store (D28) | — |

First usable release = M1-M4.
