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
  ],
  "favorites": ["DESKTOP/player", "WEB"]
}
```

- `path`: POSIX, relative to root, unique key. The local name may differ from
  the remote's repo name.
- `branch`: null = remote default branch.
- `folders`: tree folders that hold no repo, e.g. a category the user just
  created (D21). Ancestors of entries are implied, not listed. Which non-git
  folders count as tree folders: D29.
- `favorites`: starred folders in the user's order (D77). Any path under the
  root, in the tree or not (a plain folder, a folder inside a repo). Absent in
  older files; an invalid one is skipped on load, never fatal. They follow a
  move or rename (`Tree.move`, and `Workspace.move` for plain folders), go
  away when the user deletes the folder (trash, Remove From Tree) and stay
  when it only goes missing or is freed on this machine (listed dimmed, "not
  on this computer"). Counted in `content_hash`. Off-limits ones are hidden.
  Three-way import merge per star (`merge_favorites`): added on either side
  stays, removed on either side goes; our order, their new ones after.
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
folder to enter it (repo folders too), double-click a file to edit text in the
terminal panel (D98), preview images and videos (D99) or open other files with `Gtk.FileLauncher`. New folder, rename, move, copy,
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

## Automatic sync and Sync Now (D24, D54)

Two separate things (D54):

**Automatic sync**, a setting per folder or repo, inherited downward (unset =
inherited; the root's value is the machine's default). It says only what the
timer does (at app start and every `sync_interval_minutes`, also with the
window closed, D33, D50). Per machine (D26), stored as levels:

| Level | UI (tr) | What the timer does (downloaded repos only) |
|---|---|---|
| L0 | ⇅ Kapalı | nothing |
| L2 | ⇅ Açık | `Mode.SYNC` |
| L3 | ⇅ Açık (commit) | `Mode.COMMIT` with `Arboretum auto-commit (<machine>)` |

Below the root the list starts with ⇅ Varsayılan (inherit); the root has no
such item (D58).

There is no trigger any more: picking L2/L3 is what makes it automatic.
Configs from before D54 are migrated on load (`levels.migrate`): each key
gets the level that actually ran there, L0 under a "manual" trigger. L1 was
retired (D44); a stored L1 reads as L0.

**Sync Now**, a drop-down in the folder bar and a submenu in row menus,
runs once on the downloaded repos below the folder in the mode the user
picks, whatever the automatic setting:

| Mode | UI (tr) | Effect |
|---|---|---|
| `PULL` | Sadece çek | fetch, fast-forward, rebase local commits when diverged; never push or commit |
| `SYNC` | Eşitle | `PULL` + push local commits |
| `COMMIT` | Commitle ve Eşitle… | asks one message, `git add -A` + commit, then `SYNC` |

Nothing syncs, places or times its way into a download: Getir / Hepsini
indir is the only way to clone (D48, D54). Lowering a level never removes a
clone.

### Rules per repo (D25, D54; `syncrules.next_action`)

1. `git fetch --prune`.
2. `COMMIT` and local edits (changed or untracked): `git add -A` (respects
   .gitignore) and commit, once per run.
3. In-progress rebase/merge, conflicts, detached HEAD, no upstream: report.
   No upstream is an ordinary state, shown in blue and never warned about (D94).
4. Behind, not ahead: `git merge --ff-only @{u}`, also with uncommitted
   edits; git refuses when the pull would touch an edited file, then the run
   reports and nothing has changed.
5. Ahead, not behind: push (`PULL`: done, commits stay local). Uncommitted
   edits do not matter: a push leaves the working tree alone.
6. Diverged: with uncommitted tracked edits, report (a rebase needs a clean
   tree and nothing is ever stashed); else `git rebase @{u}`, on conflict
   `git rebase --abort` and report; then push unless `PULL`.
7. Never force push, never leave the repo mid-rebase or mid-merge.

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
| `gui/app` | `Adw.Application` `io.github.timemrah.Arboretum`, CSS (see "Look" below), about |
| `gui/window` | main window: welcome page, a star toggle right of the main menu sliding open or shut (`Gtk.Revealer`, ui.json `favorites_shown`) a Favorites section at the top of the list area, above the folder's own lists and the same in every folder, hidden when there are none: `Workspace.favorites` as rows built by the list's own `_row` (no star beside the name there), coloured and badged with the git status like the list's rows, a missing one a dimmed row saying so; one click goes there, the open folder's row has the neutral fill (`row.current`), rows reorder by drag through `Gtk.DragSource`/`Gtk.DropTarget` with the path as a string; refilled on each `refresh`; with the section open the folder's lists always get their headings; its list (`.fav-list`) tinted navy, the dark style's shade in `app.CSS_DARK`, a provider added only while libadwaita is dark (D77, D78, D81, D83), a star button in the address row for the open folder and a star beside starred rows' names and Add to / Remove From Favorites in their menus (not files), list over the current folder with a folder bar (shown only where the tree reaches, D76; its two buttons at the right edge, D80; the automatic sync drop-down that saves at once, asking first before a level that pushes, its button always "Auto Sync" and green (`auto-on`) while the effective level is on, its list with a check on the chosen setting, D75; beside it Sync Now (Turkish "Şimdi Eşitle", beside "Oto Eşitle", D96) with its own icon, a drop-down of `labels.MODES` PULL / PUSH / SYNC / COMMIT, D54, D71; Get All for the open folder is the main menu's first item, `win.get-folder`, disabled inside a repo or outside the tree, D80), rows built as mark + name + badges (D61, D62), Get and Remove From Computer… (D35 local free, to the trash) in the row menu (D62), row menus and right-click, address row (breadcrumbs in their own row under the header bar, scrolled to the end when deep; New Folder and Open in Files at its right end, D76), tasks, import/export, auto sync |
| `gui/repos` | GitHub repos panel (`Workspace.cached_repos` at once, then `Workspace.repos` in the background, D57), placing into the folder selected in the list, else the open one (`browse.place_target`, D43), target shown above the button; placed repos tinted green, filter All / Not Placed / Placed; placing never downloads (D54) |
| `markdown`, `gui/preview` | D100, D103. MarkdownPage switches between the source editor and a lazy WebKitGTK 6 view. MD4C renders the draft with raw HTML disabled. Local CSS and GtkSourceView spans follow Adwaita. Navigation policy handles user clicks. Workspace checks image paths before embedding data (8 MiB per image, 16 MiB aggregate budget charged at encoded size). |
| `gui/media` | D99. Workspace.open_media checks the suffix and safe regular file path before text loading. FileTab shares tab controls with Editor. MediaTab uses async GdkPixbuf decoding with orientation correction in Gtk.Picture or Gtk.Video backed by Gtk.MediaFile. Unmapping pauses playback. |
| `gui/editor`, `textfile` | D98, D101. TerminalPanel owns one editor per (root, path). GtkSourceView 5 highlights detected languages using the Adwaita scheme matching the current theme. Other files use GtkTextView. Workspace checks exclusions and safe paths on open and save. Document holds the original bytes for conflict detection, BOM and CRLF handling. Save checks the file again before atomic replacement in the same directory. Dirty tabs survive panel switches and closing to the tray. Tab close and explicit quit prompt before discarding changes. |
| `gui/terminal` | terminal panel (D49, D53): independent VTE shells keyed by Session identity, with selection history per tree path (D97) ("" is the root), started only by Open Terminal or the header + (D66; a folder without a shell shows the "offer" page, whose Claude Code / Codex / OpenCode buttons, like the header +'s popover (Terminal and the same three, then Open Together), start a shell with `Session.command` from `AGENT_COMMANDS` typed in on its first `contents-changed`, D110; each offer row has a `links` toggle joining it to Open Together, which opens the linked `KINDS` in order, the choice saved as `open_together` in ui.json, D111) in `disk.safe_path(root, path)`, kept while hidden; follows `browse.terminal_target` (selected folder of any kind, else the entry containing the open folder, else that folder); header laid out like the folder's list row, at its left: mark from `labels.repo_mark`, the folder's name (path as tooltip, up to 14 letters never cut) and the row's badges from `MainWindow.badges_for` (the containing repo's status badges, else a folder's counts), the same as the list (D61, D67); a `Gtk.DropTarget` types dropped files as shell-quoted paths (`drop_text`) or dropped text, through `paste_text` (D68); a tab row (`tabs_wanted`: two or more shells, or one while another folder is shown) switches terminals and, only when browsing outside the tab's folder (D104), selects that folder on the left (`MainWindow.reveal`: parent folder opened via `browse.reveal_target`, the inverse of `terminal_target`, row selected and scrolled into view; D86), each tab with a close button that asks first when a program other than the shell runs in the foreground (`tcgetpgrp` of the pty); tabs of one project (`_group`: tree entry, else `browse.git_top`, else the folder or the file's parent) are drawn together by `tab_units` from the panel's `order` (terminals and files alike), reordered by dragging (`move_tab`; `_drop_plan` lets a group's tab land only among its siblings and a group or lone tab only beside other groups and lone tabs, marking the whole group's edge; `_ctx` maps each drop widget to its tab and group widget per fill; a `TabRef` GObject is the drag value so shells and editors ignore it), folded into one tab by a double-click on the group's header and unfolded by one on the folded tab (presses matched by group token in `double_click`, the row being rebuilt between them; right-click offers Close Group, `_close_group`; `collapsed`, keyed by project; the folded tab shows the visible or last used member, its drop-down arrow picks another through `tabs.show`), and a terminal started for Claude Code, Codex or OpenCode shows that program's icon (`Session.agent`, from the command its button typed; no polling, D112); while a popover from the row is open `_fill_tabs` waits (`_row_popovers`, `_row_stale`) (D109); `follow` acts only when the left side's target changes (`followed`), so a list refresh never undoes a picked tab (D72); closing a terminal hangs up its shell's and foreground process groups (`hang_up`), since dropping the widget left the shell running; `prune` closes shells whose folder is gone; optional import (`terminal.AVAILABLE`) |
| `quota` (core), `gui/quota` | D113. `Workspace.quota(agent)` asks an agent's own command for its plan limits (`_search_path` adds node version managers' folders to PATH; parsers are pure); QuotaPanel, a bottom bar of the browser's `Adw.ToolbarView`, reads each agent in a thread of its own outside `run_task`, every 5 minutes while mapped and on window activation; its button, an overlay on the last visible card's title row (D115), folds the cards to one line (`quota_folded` in ui.json, D114), drawn as bars or, where those do not fit, numbers (`_FirstThatFits`, D117) |
| `agents` (core), `gui/agentwatch`, `gui/follow` | D119. `Workspace.opened_agents(marks)` finds sessions opened by agents: processes with a terminal's `ARBORETUM_TAB_ID` and an opener's session id in their environment (Codex by the rollout file it holds open, Claude Code by `sessions/<pid>.json`, OpenCode by the first session its folder got in `opencode.db` after the start). `agents.opener` picks the innermost opener, `agents.nest` orders a group's tabs. AgentWatch turns Gio file monitors into a few scans in a thread; `when_gone` waits on a pidfd. In TerminalPanel an opened session is a `Session` with `child` and `opener`, in `order` and `kids` before any terminal exists; `_view` starts `gui/follow` (a program run in the VTE; exit code CONTINUE asks for the agent's screen) or a shell with `resume_command`. Text of a record is stripped of control characters before it is printed |
| `gui/agentlist` | D120. AgentList, the left side's other page (`MainWindow.left`, toggled by `agents_btn`, `agents_shown` in ui.json): `TerminalPanel.agent_units` through `agents.by_folder`, redrawn by `MainWindow.agents_changed` only when something visible differs. Subject and state of an agent come from its window title (`agents.read_title` on VTE's `xterm.title` termprop) |
| `gui/watchdog` | stall log (D55): faulthandler re-armed every second from the main loop; a 6 s stall writes all stacks to `state_dir/hang.log` |
| `gui/tray` | top bar icon (D50): StatusNotifierItem at `/StatusNotifierItem` and com.canonical.dbusmenu at `/MenuBar`, served with Gio only; registers with `org.kde.StatusNotifierWatcher` whenever it appears; no GTK import; tested on `Gio.TestDBus` with a fake watcher |
| `gui/dialogs` | name prompt, confirm, sync settings, first-run folder choice (D41), device-flow login |
| `gui/labels` | every user-facing word for core values, translated in one place |
| `gui/i18n` | gettext; `build/locale` when running from the repo, else the system |

- Workspace calls that touch disk or network run in a worker thread, one at a
  time (`run_task`); the UI thread only lists folders and draws.
  Get and sync pass a `progress.Cancel`; the task bar then shows Stop (D56).
- The right-hand side is one `Gtk.Stack` at the end of a `Gtk.Paned`: repos
  panel or terminal panel, switched by two icon toggles in the header that
  turn each other off (D49). The divider is dragged by hand; one width for
  both panels is kept in `state_dir/ui.json` (`config.load_ui`/`save_ui`, D52).
- The file list is two `Gtk.ListBox`es: repos on this computer
  (`browse.downloaded`) above everything else, one selection across both
  (`selected_row`, `select_item`, `unselect_rows`). The folder bar and the
  address row are top bars of the `Adw.ToolbarView`, so they never scroll;
  the bar is an `Adw.WrapBox` (D52).
- Double-click enters a folder or opens a file (D98, D99); single
  click selects. Rows of downloaded repos get their git status after the
  listing, off the UI thread.
- While the app runs (window open or closed, D50) a one-minute tick runs
  what is due (`syncrules.due`, D63): every `check_interval_minutes`
  `Workspace.check` fetches the downloaded repos (`engine.check_repo`, fetch
  only), every `sync_interval_minutes` the ones with automatic sync are
  synced; both at start (D33, D54, D60), as a silent `run_task` that
  keeps the bottom bar hidden unless the user starts something meanwhile
  (D72). Every listing reads
  `Workspace.repo_statuses("")` (every downloaded repo, whatever folder is
  on screen) off the UI thread; `syncrules.overview` sums them up for the
  header's title widget (a failed last sync counts only while
  `engine.still_failed`, D95; statuses are also read when the window becomes
  active), a menu button whose popover lists one clickable card per
  waiting repo in a scrolled area (`labels.overview_rows`, D107) and
  runs Sync Now on the root (`win.pull-all` / `sync-all` / `commit-all`,
  D65); a sync that reached every downloaded repo also sets
  `state.last_check`; `syncrules.signals`/`tally`
  turn them into row badges (`labels.status_badges`), mark colours (`labels.repo_mark`, D61), folder counts and the inline repo action (D105, D108, current selection rechecked when status arrives); with the window closed, new problems become one notification
  each (not every interval); the systemd timer for a closed app is M5.
- Closing the window hides it once a root exists; the app stays (held by the
  tray) until Quit (D50). `arboretum --background` builds the window without
  showing it (autostart, D51); the next activation presents it.
- Look (D79): one stylesheet in `gui/app.CSS`. The app sets its own accent
  (`--accent-bg-color: var(--accent-green)`) so suggested buttons, selection,
  the automatic sync "on" button and the inline repo action button
  (`suggested-action`) share one action colour on every desktop; destructive stays red.
  Repo states use `--arb-clean` / `--arb-changed` / `--arb-blue` /
  `--arb-absent`, derived from libadwaita's variables so light and dark both
  read; badges are `.signal` pills (`neutral` plain, the others tinted with
  their state's colour through `--badge`). Navigation (address row) is never
  tinted: the address row is a field without a frame (D84) on the
  view background; "where you are" (current favorite row, current terminal tab) is a
  neutral fill and bold; the address row's open folder is plain text in
  the crumb buttons' weight and padding, so a name does not shift when it
  becomes a button (D84). Spacing: 12 px inset on every side of the main side
  and the repos panel; 6 px between the header bar and the address row,
  6 px between the address row, the folder bar and the list (12 px read as a gap once the bar's buttons sat at the right and the list's heading at the left, D82);
  the address row is 42 px high, the folder bar's buttons 34 px (at 34 px the
  address row read as too thin, maintainer 2026-12-10).
- Translations: `po/tr.po`, compiled by `tools/i18n.py` (no gettext tools
  needed); `tools/i18n.py check` fails on any untranslated GUI string.
- Screenshots for checks: `ARBORETUM_SNAPSHOT=<png>` renders the window after
  `ARBORETUM_SNAPSHOT_DELAY` ms and quits; `ARBORETUM_START` (folder),
  `ARBORETUM_SIDEBAR=1`, `ARBORETUM_TERMINAL=1`, `ARBORETUM_SELECT=<path>` (select a row), `ARBORETUM_ACTION=win.<name>[:<path>]` (`win.overview` opens the header popover, `win.favorites` toggles the favorites section; `ARBORETUM_SYNC_MENU=1` opens the folder bar's Sync Now list, `ARBORETUM_MAIN_MENU=1` the main menu; an open popover is saved beside the PNG as `<name>-popover.png`, being a surface of its own). A visible running VTE terminal makes the window's snapshot come out empty (no PNG): show a folder without a shell when the picture is about something else. Run under
  `gtk4-broadwayd` so nothing opens on the user's screen. Snapshot runs never
  create the tray. To check tray, close-to-hide or `--background` without
  touching the user's session, run the app under `dbus-run-session` with
  `ADW_DISABLE_PORTAL=1 GTK_A11Y=none GIO_USE_VFS=local` (a private bus has no
  portal; libadwaita would hang waiting for it). Override `do_startup` in a
  subclass for hooks: vfuncs cannot be monkeypatched.

## Packaging (D17, D87)

- `.deb`, `Architecture: all`, built by `tools/build-deb.py` with `dpkg-deb
  --build` from a staged tree in `build/deb/`; output `dist/arboretum_<v>_all.deb`.
  Version from `arboretum/__init__.py`; a PEP 440 pre-release becomes a Debian
  `~` version (`0.1.0.dev0` -> `0.1.0~dev0`, sorts before `0.1.0`).
- Depends: `python3 (>= 3.13)`, `python3-gi`, `gir1.2-gtk-4.0`, `gir1.2-adw-1`,
  `gir1.2-secret-1`, `gir1.2-vte-3.91` (terminal panel, D49),
  `libmd4c-html0` (Markdown preview, D100), `gir1.2-gtksource-5` (D101),
  `gir1.2-webkit-6.0` (D103), `git`.
- Recommends: `gnome-shell-extension-appindicator` (the top bar icon, D50),
  `wl-clipboard` (copying from programs in the terminal panel, D91),
  `libgtk-4-media-gstreamer`, `gstreamer1.0-plugins-good`, `gstreamer1.0-libav`,
  `webp-pixbuf-loader` (media previews, D99).
- The package ships `arboretum/gui/icons/` (app-private icons in a hicolor layout, added to the
  icon theme search path at startup) with the code.
- Installs: code under `/usr/lib/arboretum/` (byte-compiled by postinst,
  caches removed by prerm), launcher `/usr/bin/arboretum` (`python3 -I`, so a
  user's site-packages or PYTHONPATH cannot shadow the code), desktop file
  with `MimeType=application/x-arboretum`, icon, AppStream metainfo
  (`data/*.metainfo.xml`), MIME definition for `*.arboretum`
  (`data/*.mime.xml`), `tr` locale, man page generated from the CLI's argparse
  help, DEP-5 copyright, changelog. Desktop, MIME and icon caches are
  refreshed by Debian's dpkg triggers, so no maintainer script does that.
- Maintainer field: the GitHub noreply address (the repo is public).
- `tools/ci-debian.sh` is the whole check in a clean `debian:trixie`:
  Debian runtime packages, pytest + ruff in a venv, i18n check, suite, build,
  desktop-file-validate, appstreamcli, `lintian --fail-on error,warning`,
  then installs the `.deb` and runs `arboretum --version`. Run locally in
  docker on a copy of the checkout (command in the script's header), never
  with the checkout mounted: root-owned files would land in it.
- `.github/workflows/build.yml` runs that script on every push to main and on
  pull requests. A pushed tag `v<version>` also creates a **draft** GitHub
  Release with the `.deb` attached; the maintainer publishes it (D87).
- Releasing: set `__version__` (no `.dev`), add a `<release>` to the
  metainfo (a test fails without it), commit, tag `v<version>`, push the
  tag, write the notes into the draft, publish; then bump to the next
  `.dev0`. Pushing and tagging need the maintainer's yes; publishing a due
  draft Claude may do itself (AGENTS.md, 2026-12-10).

## Platforms (D87, D88)

`arboretum/system.py` holds every difference between Linux, Windows and
macOS; other modules ask it instead of testing `sys.platform`. Its pieces:
config and state folders (XDG variables win everywhere, for tests),
`child_kwargs` / `stop_tree` (Linux: own session + killpg; Windows:
CREATE_NO_WINDOW + new process group, `taskkill /T /F`), `quiet_kwargs` (no
console window for short children), `is_link` (symlink or junction),
`same_or_inside` (case-insensitive on Windows and macOS), system folders and
drive roots for `check_root`, `windows_name_problem` (pure; used by
`disk.safe_path` on Windows), `single_instance` (Windows named mutex).
Platform code elsewhere: `auth.WindowsCredentialStore` (advapi32 Cred*),
`trash._trash_windows` (SHFileOperationW, fixed drives only), `autostart`
(HKCU Run value on Windows), `gui/app` (tray only on Linux).
Windows installer (D89): `tools/windows/build.py` (icon from the SVG via
rsvg-convert + Pillow, PyInstaller with `tools/windows/arboretum.spec`, NSIS
with `tools/windows/installer.nsi`) -> `dist/Arboretum-<v>-Setup.exe`; entry
`tools/windows/launch.py` sends output to `arboretum.log`;
`tools/windows/smoke.sh` installs, screenshots, uninstalls. Job
`windows-installer`; a `v*` tag attaches the installer to the draft release.
Frozen app: `sys.frozen`, translations in `<_MEIPASS>/share/locale`,
autostart runs `sys.executable`.
Windows CI: `.github/workflows/build.yml` job `windows`, MSYS2 UCRT64
(Python, PyGObject, GTK4, libadwaita) with the runner's Git for Windows;
Windows-only tests in `tests/test_system.py` use test-only names so a
developer's own login and Run key are never touched.

## Roadmap

| M | Scope | Blocked by |
|---|---|---|
| M0 | repo + docs | done |
| M1 | core, gitops, scanner, tree file import/export, create tree, get, status, sync levels engine; CLI; tests | done |
| M2 | GitHub login, repo list for the panel (D36), Getir of private repos | done (CLI; login screen comes with M3) |
| M3 | GTK4/Adw app: file manager, repos panel, levels and actions, import wizard, export | first slice done; waiting for the maintainer's hands-on check |
| M4 | `.deb`, end-user README, first GitHub Release | done (v0.1.0) |
| W | Windows build and installer, released beside the `.deb` (D87) | installer built; waiting for a friend's check on Windows |
| M5 | sync levels applied in background, notifications, synced-folder tree store (D27) | — |
| M6 | "yerleşmemiş" and "yeni" marks in the repos panel (D36) | — |
| M7 | SSH servers | — |
| later | macOS (after Windows, D87); hosted account store (D28) | — |

First usable release = M1-M4.
