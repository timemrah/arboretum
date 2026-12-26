# Decisions

"Maintainer" = decided by the maintainer. "Claude" = proposed by Claude, stands
until the maintainer says otherwise.

## D1 — Claude does all development (maintainer, 2026-12-05)
The maintainer never codes or reads code; they only use the app. All docs are
for Claude.

## D2 — Memory: committed docs + per-machine local.md (maintainer, 2026-12-05)
Developed on several machines with separate session memory. Shared knowledge
in committed docs; machine facts in gitignored `local.md`.

## D3 — GitHub first, SSH servers later (maintainer, 2026-12-05)

## D4 — Tree always created, repos fetched on demand (maintainer, 2026-12-05)
Folders appear automatically and stay empty until the user says Getir.
Fetch-all exists but is secondary.

## D5 — An existing tree can be taken as is (maintainer, 2026-12-05)

## D6 — Stack: Python + GTK4 + libadwaita via PyGObject (Claude, 2026-12-05)
All in Debian 13, nothing extra to install; native on GNOME/Wayland. Core
stays free of GTK so macOS/Windows remain possible (D12).

## D7 — Repo language English (Claude, 2026-12-05)
Public repo; English is cheaper in tokens than Turkish for Claude's docs and
matches code. User-facing text: see D18.

## D8 — Public and free on GitHub: timemrah/arboretum (maintainer, 2026-12-05)
Was private as repo-agaci for an hour; renamed and published the same day.

## D9 — Git through the `git` CLI (Claude, 2026-12-05)
No GitPython/libgit2: no extra dependency, behaves like the user's terminal,
reuses their credential helpers and ssh config.

## D10 — JSON for tree, config, state (Claude, 2026-12-05)
Stdlib read and write; nobody edits these by hand.

## D11 — Safety rules in AGENTS.md "Non-negotiable" (Claude, 2026-12-05)
Follow from "help keep repos current" without risking the user's work.

## D12 — Debian 13 only for now; macOS and Windows later (maintainer, 2026-12-05)

## D13 — Name: Arboretum (Claude, at maintainer's request, 2026-12-05)
Maintainer asked for a modern, elegant English name for app, repo and URL.
An arboretum is a curated collection of trees: folder trees and git trees.
No Debian package of that name; no prominent software in this domain uses it.
Binary/package `arboretum`, app id `io.github.timemrah.Arboretum`, file
extension `.arboretum`.

## D14 — No online account, no server, no mirror of remotes (maintainer, 2026-12-05)
For now. A hosted account is planned for later (D28); no mirror of remotes
ever.

## D15 — Portable tree file (maintainer, 2026-12-05)
The user carries a file to another computer, installs the `.deb`, gives the
file to the app; folder tree and repo links are set up at once. The user only
supplies remote-host login (GitHub first).

## D16 — License GPL-3.0-or-later (Claude, 2026-12-05)
Maintainer wants it free; GPL keeps derivatives free and is the norm for GNOME
apps.

## D17 — Distribution: `.deb` only (maintainer); built with dpkg-deb (Claude), 2026-12-05
Maintainer: only `.deb` for now, no install script, no Flatpak. Claude: a
staged-tree `dpkg-deb --build`, `Architecture: all`, needs no debhelper
toolchain; revisit if the package goes to Debian proper.

## D18 — UI strings via gettext: English source, Turkish shipped (Claude, 2026-12-05)
Public app needs English; the maintainer's Turkish locale shows Turkish.
Cheap at the start, costly to retrofit.

## D19 — Public README in English, revised only on request (maintainer, 2026-12-05)
Explains the idea and status in plain terms and lets people follow
development. The maintainer says when it needs revising; Claude does not
update it on its own.

## D20 — Full transparency (maintainer, 2026-12-05)
The public may see everything about how Arboretum is made: README states that
Claude writes the code under the maintainer's direction; Issues are open; the
working docs (AGENTS.md, docs/) stay in the public repo. Private facts about
the maintainer's machines still go only to local.md.

## D21 — Main window is a file browser over the root (maintainer, 2026-12-05, R1)
On first run the app asks for the projects root folder. Then it shows a file
browser like the desktop's (Nautilus-style). Inside the root the user creates
folders, names and renames them, walks into them, and clones the repos they
want into the folder they are in (refined by D23: placing, cloning optional).
Those actions are what define the tree.
Consequences: folders the user creates are part of the tree even when empty;
picking a GitHub repo to clone into the current folder is a core action, so
listing the user's GitHub repos moves from M6 to M2.

## D22 — Arboretum is a full file manager over the root (maintainer, 2026-12-05, R1)
Managing projects must not be split across tools. Double-click a folder to go
in (repos too), see files, double-click a file to open it with the system's
default app, create/rename/move/delete. Deletes go to the trash (Claude).

## D23 — Placing repos does not mean cloning them (maintainer, 2026-12-05, R1)
A side panel lists the user's repos; the user selects some and assigns them to
the current folder. Each gets an empty folder; downloading is separate.

## D24 — Sync levels per folder, inherited; plus one-shot actions (maintainer, structure by Claude, 2026-12-05, R1)
Maintainer wants: flexible use (download as I choose), full sync of
everything, full sync of one folder, "download everything in this folder now",
"sync this folder now" (clone missing, pull, push), optional automatic
commit/push/pull. Only variations that daily use needs; no paranoia.
Claude's structure: four levels L0-L3 (ARCHITECTURE "Sync levels"), set on any
folder or repo, inherited downward, root level = global mode; one-shot
actions independent of level.

## D25 — Guardrails for push and automatic commit (Claude, 2026-12-05, R1)
Push and auto-commit only at levels the user set (L2, L3). Divergence: rebase
local commits onto the remote, abort on conflict and report. Never force push,
never leave a repo mid-rebase or mid-merge, never reset/clean/stash. Lowering a
level never removes a clone. Replaces the earlier blanket "never push" rule.

## D26 — Sync levels are per machine (maintainer, 2026-12-05, R1)
E.g. laptop flexible, desktop full sync. Levels live in the machine's config;
the tree file carries only layout and repo links (D15).

## D27 — Tree file kept current in a user-chosen folder (maintainer, 2026-12-05, R2)
Besides manual export: optionally the app keeps the tree file up to date in a
folder the user picks (e.g. one a cloud drive syncs) and watches it; when
another machine changed it, the app offers to apply the changes.

## D28 — Hosted account later; build for it now (maintainer, 2026-12-05, R2)
The maintainer plans an online account service (own domain, see local.md)
where trees and machine configs live. Not now; the structure must allow it:
- tree storage behind one interface with backends: manual file, synced-folder
  file (D27), later hosted account;
- tree carries revision metadata so any backend can detect and merge changes;
- machine config is self-contained and keyed by a machine id (UUID), so it can
  later be stored remotely too.

## D29 — Non-git folders (maintainer, 2026-12-05, R2)
A folder outside any repo that holds only folders (a category, possibly empty)
is a tree folder and travels in the tree. A folder that directly holds files
is a non-git project: stays on its machine only, shown with a "git'te değil"
badge. Later: "GitHub'a yükle" turns it into a repo.

## D30 — One root per machine (maintainer, 2026-12-05, R2)
Data model may allow more later; the UI assumes one.

## D31 — Repo already present elsewhere in the root (maintainer, 2026-12-05, R2)
On import, a repo found inside the root at another path than the tree says
(matched by normalized remote) is shown with two choices: move it into place
(only if clean) or leave it where it is (the tree path gets a placeholder).
Never moved without asking. The app searches only inside the root.

## D32 — GitHub login (maintainer, 2026-12-05, R3)
1. `gh` logged in: use its token silently.
2. Otherwise: device flow with Arboretum's own GitHub OAuth App (scope
   `repo`, plus `read:org` to list org repos); token in libsecret.
3. Fallback: user pastes a personal access token.
The OAuth App must be registered once by the maintainer on github.com (no API
for it). When M2 starts, give the maintainer the exact form values (name,
homepage https://github.com/timemrah/arboretum, callback URL not used by
device flow but required: use the homepage, "Enable Device Flow" checked) and
put the resulting client id in the code; it is public by design, there is no
client secret in the app.
Registered 2026-12-05 (client id in `arboretum/github.py`) with "Expire user
access tokens" turned off: refreshing an expiring token needs the client
secret, so users would be logged out every 8 hours.

## D33 — Keeping current: timing, background, notifications, clones (maintainer, 2026-12-05, R4)
- Automatic sync runs every 15 min and at app start; interval configurable.
- Runs with the app closed: systemd user timer calling the CLI.
- Notifications only when the user is needed: conflict, failed push, expired
  login. No notification for a successful sync.
- Full clones (no partial/shallow by default); submodules cloned with the repo
  (`--recurse-submodules`). Nested repos: superseded by D39 (rejected).

## D34 — Manual or automatic sync, settable per folder and repo (maintainer, 2026-12-05, R4)
Besides the level, every folder/repo has a trigger: automatic (runs on the
timer) or manual (runs only on "Şimdi senkronla"). Inherited downward like
levels, per machine (D26). Root default: automatic (Claude); a user who picks
"İndir ve güncel tut" expects it to happen by itself. (That level is gone,
D44; for Serbest the trigger is disabled.)

## D35 — Move, rename, delete, and how other machines follow (maintainer, 2026-12-05, R5)
- Move/rename on one machine: other machines move placeholders and clean
  repos automatically; a repo with uncommitted changes asks first.
- Deleting a fetched repo folder asks: "Yalnız bu bilgisayardan kaldır"
  (folder to trash, placeholder stays) or "Ağaçtan çıkar" (removed from the
  tree, all machines). Warns first about unpushed commits or uncommitted
  changes. The remote repo is never touched.
- Removed from the tree: other machines drop placeholders; fetched copies stay
  as orphans ("ağaçta değil").

## D36 — Repos panel contents (maintainer, 2026-12-05, R6)
Own and org repos. Forks and archived hidden by default, toggles in the panel.
Repos not placed in the tree are marked "yerleşmemiş"; a repo newly created
on GitHub appears with a "yeni" badge. No notification for new repos.

## D37 — Look and icon (maintainer, 2026-12-05, R7)
Stock GNOME/libadwaita look: follows system light/dark and accent colour, no
custom theme. Icon: simple tree whose branches are drawn as git branch lines,
in GNOME icon style (Claude draws it as SVG).

## D38 — SSH servers as a source (maintainer, 2026-12-05, R8)
Add a server: pick a host from `~/.ssh/config` or type `user@host`, plus a
base folder on it. Arboretum lists git repos under that folder
(`find <base> -name '*.git' -type d -prune` over ssh, BatchMode) in the repos
panel next to GitHub repos; placing, Getir and sync levels work the same.
Login is the user's ssh key and agent; the app never asks for a password.

## D39 — Nothing leaves the root (Claude, 2026-12-05, after an automated security review)
- Symlinks inside the root are never followed when writing, moving or
  trashing (`disk.safe_path`); a path through one is reported and left alone.
- Tree files may not nest a repo inside another repo, nor use hidden path
  components: a fetched repo's own symlinks or a crafted file could otherwise
  steer clones and moves outside the root.
- The root is always chosen on the machine. A tree file's `root_hint` only
  pre-fills the choice; the CLI requires `--root` on first import.
- The filesystem root, the home folder itself and system folders are refused
  as roots.

## D40 — How a token reaches git (Claude, 2026-12-05, M2)
- Through the git child's environment: `GIT_CONFIG_*` pairs clear the
  credential helpers for `https://github.com` and add an inline helper that
  answers `get` from `$ARBORETUM_GIT_TOKEN`. Chosen over `GIT_ASKPASS`: no
  helper file to install, no prompt-text parsing, and git's `store` after a
  successful clone cannot copy the token into the user's own credential store.
- A login made in Arboretum (keyring) wins over `gh`: the user chose it in
  this app. Without any token git runs with the user's own helpers and ssh
  setup, exactly as in their terminal.

## D41 — First run asks which folders belong to the tree (Claude, 2026-12-05, M3)
After the user picks the root (first run or first import), the app lists the
root's top-level folders with switches, all on. Folders switched off go to
the machine's `exclude` list and are never read, scanned or listed. Reason:
a root often holds a folder that must not travel in a tree file (secrets,
client work). The maintainer was asked (a: this step, b: take everything,
exclude later) and was away; Claude chose (a). Stands until they decide.

## D42 — `arboretum` without arguments opens the window (Claude, 2026-12-05, M3)
Same binary for both: no arguments, or a single `.arboretum` file (double
click), starts the GTK app; any subcommand runs the CLI.

## D43 — Repos go into the selected folder (maintainer, 2026-12-06, M3)
A single click on a folder in the list selects it, and the repos panel then
places into that folder without entering it. With no folder selected (or a
repo or file selected) it places into the open folder. The panel shows the
target path above its button, with a button to drop back to the open folder.
The selection survives the refresh after placing. Folders that can take
repos: tree folders, plain folders, project folders; never a repo, a loose
git repo, a file or a link.

## D44 — Three levels: Serbest, Senkron, Senkron(commit) (maintainer, 2026-12-06, M3)
After using the app the maintainer renamed and cut the levels:
- L0 "Yer tut" becomes **Serbest** (free): Arboretum does nothing by itself;
  Getir and Şimdi senkronla still work by hand.
- L1 "İndir ve güncel tut" (pull, never push) is dropped as an unneeded step;
  Senkron covers it.
- L3 is named **Senkron(commit)**, written that way.
- With Serbest the trigger list is meaningless, so it is disabled.

Implementation (Claude): the level numbers stay (L0, L2, L3) so values in
existing configs keep their meaning. A stored L1 is read as L0, the safe
direction: automatic work stops instead of pushes starting. L1 can no longer
be set from the CLI or the GUI.

## D45 — The projects folder can be changed, two ways (maintainer, 2026-12-06, M3)
Main menu "Change Projects Folder…" (Projeler klasörünü değiştir). After the
new folder is chosen the user picks **Carry the Tree** (today's tree is built
in the new folder: folders created, repos as empty folders, repos already
there recognised) or **Start Over** (a new tree from what the new folder
holds). The maintainer asked for both. Claude added: nothing in the old
folder is touched; a copy of the tree is always kept in the state dir; the
folder choice starts with this machine's excluded folders switched off so a
secrets folder is not read by accident. Refines D30 (still one root at a
time).

## D46 — A folder can be published as a new GitHub repo (maintainer, 2026-12-06, M3)
The maintainer wanted to turn a plain folder of their root into a repo and
upload it from the app. Folder menu "Publish to GitHub…" (GitHub'a yükle):
the user confirms a repo name (suggested from the folder name, Turkish
letters folded) and private or public (private preselected); the app checks
the name is free, runs `git init` if needed, commits everything once
(respecting `.gitignore`) unless the folder already has commits, creates the
repo with `POST /user/repos` and pushes. The folder becomes a tree entry.
Claude added the refusals: files over GitHub's 100 MB limit, git repos nested
inside (git would leave their files out silently), folders that hold tree
repos, an empty folder. Everything that can fail locally happens before the
repo is created on GitHub, so a refusal leaves no empty repo there. Nothing
on disk is removed; uncommitted changes of a folder that already has commits
stay local.

## D47 — A running task shows what it does and how far it got (maintainer, 2026-12-06, M3)
The maintainer saw only a spinner in the header and could not tell what was
running or how much was left. The spinner is replaced by a bar at the bottom
of the window: the task's name, what it is doing now (repo, git phase, size
and speed) and a progress bar with a percent. Claude chose: a run over several
repos fills by finished repos ("7 / 12 finished"), since four repos run at
once; a single repo fills by git's own percent per phase (receiving,
unpacking, sending); steps without a measure (counting files, the first
commit, creating the repo on GitHub) pulse. The bar appears only for tasks
that last longer than 0.4 s, so quick ones do not flicker. The core reports
through a plain callable (`arboretum.progress`), so it stays free of GTK, and
a failing display never stops the work.

## D48 — "Sync Now" syncs only downloaded repos (maintainer, 2026-12-08, M3)
The maintainer wanted one button that syncs every repo they have downloaded
(Getir), without downloading the rest of the tree. "Sync Now" on a folder or
the root used to clone missing repos too (D24). Asked whether to add a second
button or change the existing one, the maintainer chose to change it: Sync
Now pulls and pushes repos on this computer and leaves not-downloaded ones
alone; Get All / Getir is the only way to download by hand. The timer run is
unchanged: an automatic L2/L3 level still clones missing repos below it,
since that is what the level was set for. A folder in a wrong state (not
empty, other origin) still counts as on disk, so sync reports it instead of
passing it over.

## D49 — A terminal per repo in the right-hand panel (maintainer, 2026-12-08, M3)
The maintainer wants to go to any repo and work in a terminal there. A
Terminal button in the header opens a panel on the right in the place of the
repos panel: one or the other, never both (maintainer's choice over a third
column or a bottom panel). The panel shows the repo selected with one click,
else the tree repo the user has entered; anything else leaves the panel on
the terminal it shows (maintainer chose this over selection only). Each repo
gets its own shell, started in its folder the first time it is shown and
kept running while other repos are viewed. Claude chose: the user's login
shell with the app's environment, no token in it (D40 keeps tokens to git
processes the app starts); Ctrl+Shift+C/V and a right-click menu for copy and
paste; GNOME's palette in light and dark; a shell that exits leaves an "Open
Again" page; the shell of a repo whose folder disappears (removed, renamed,
moved) is closed on the next refresh, so nobody keeps working in a trashed
folder. Runtime dependency: VTE for GTK4 (`gir1.2-vte-3.91`, Debian 13
package). The import is optional: without VTE the Terminal button is hidden,
which also keeps macOS/Windows builds open.

## D50 — Closing the window leaves the app running, with a top bar icon (maintainer, 2026-12-08, M3)
The maintainer asked whether the app runs after the window is closed and, if
so, for an icon at the top right as their other apps have. It did not run.
They chose: keep running in the background (the auto sync timer goes on) and
show an icon; a click on it opens the window, its menu has Open Arboretum,
Sync Now and Quit. Quit is also in the main menu (and Ctrl+Q). Before a
projects folder is chosen, closing ends the app: there is nothing to do in
the background. The first close of a run sends one notification saying the
app is still running and how to quit. This also keeps the terminal panel's
shells (D49) alive while the window is closed. Claude chose: GTK4 has no tray
API and libayatana-appindicator is GTK3 only, so the app serves the
StatusNotifierItem and dbusmenu D-Bus protocols itself with Gio (no new
dependency). GNOME shows such icons only through the "AppIndicator and
KStatusNotifierItem Support" extension (Debian `gnome-shell-extension-appindicator`):
a Recommends of the package; without it the icon is missing and the app is
reopened from the app list. The item registers again whenever a host appears.
This partly overlaps D33's "runs with the app closed": the systemd timer of M5
is still the way to sync when the app is not running at all.

## D51 — Start at login is a setting, off by default (maintainer, 2026-12-08, M3)
Asked whether Arboretum should start by itself at login, the maintainer said
no by default, but wants a setting to turn it on. "Start at Login" is a check
item in the main menu (there is no settings window yet). On, it writes an XDG
autostart entry (`~/.config/autostart/io.github.timemrah.Arboretum.desktop`)
that runs `arboretum --background`: the window is built (timer, icon) but not
shown; the next launch shows it. Off removes only the entry the app wrote
(marked `X-Arboretum-Autostart=true`); a hand-made one is left alone.

## D52 — Main window layout after the first week of use (maintainer, 2026-12-08, M3)
The maintainer asked for four changes:
- The folder bar (level and trigger drop-downs, Get All, Sync Now) stays at
  the top while the list scrolls; it used to scroll away with the list.
- Downloaded repos are listed first, in a list of their own ("İndirilenler"),
  above the rest ("İndirilmeyenler ve klasörler"). Headings appear only when
  both groups exist. Claude counted loose repos (git repos on disk the tree
  does not hold) as downloaded: they are on this computer.
- The Terminal, Repos and main menu buttons in the header are icons only; the
  repos icon looked like the main menu's and is now an app grid.
- The right-hand panel's width is dragged by hand. Claude chose a Gtk.Paned
  (Adw.OverlaySplitView has no handle; the overlay mode for very narrow
  windows is given up), one remembered width shared by both panels (the
  maintainer saw the divider jump when switching with one width each), in
  `~/.local/state/arboretum/ui.json` (apart from state.json, which worker
  threads write). The folder bar wraps onto a second line so the file list
  can get narrow enough for a wide terminal. Only the panel's header shows
  the window buttons while it is open.
- Same day: the main menu button moved to the far left of the header, and
  New Folder from the header to the start of the folder bar. The bar now
  stays on every folder (New Folder works inside repos too); its sync
  controls show only where the tree reaches. At start nothing is selected:
  GTK's first focus used to land on the first row and select it.
- The address row, folder bar and list fill the window's width at any size;
  they used to stop at 980 px and sit in the middle of a wide window.
- In the folder bar New Folder and the automatic sync setting sit at the
  left edge, Get All and Sync Now at the right edge.

## D53 — A terminal for any folder, with a colored mark (maintainer, 2026-12-08, M3)
Changes D49's "downloaded repos only". The terminal panel opens a shell in
whatever folder is selected: a downloaded repo, a repo not downloaded yet
(its empty folder), a plain folder, a folder inside a repo. With nothing
selected it uses the repo the user is inside, else the folder on screen
(the root too). Files and folders missing on disk leave the panel as it is.
Every folder keeps its own shell. At the left of the panel's header a mark
tells what the shell sits in: a repo icon in green for a git work tree, the
repo icon in yellow for a repo of the tree not downloaded yet (maintainer's
addition), a folder icon in red for a plain folder. The repo icon is drawn
by Claude (a branch, `arboretum/gui/icons/hicolor/...`), since Adwaita has no
git icon; it sits in a theme layout so GTK recolors it.

## D54 — Automatic sync is a setting; Sync Now is a choice made each time (maintainer, 2026-12-08, M3)
The maintainer found the model wrong at its base. A folder had a level
(Serbest / Senkron / Senkron(commit)) and a trigger (automatic / manual), and
"Sync Now" took its behaviour from the level, so it could commit by itself.
For the maintainer a folder has only an automatic sync setting, and Sync Now
has nothing to do with it; choosing "auto sync" already says "automatic", so
the trigger was a second switch for the same thing. Supersedes the trigger of
D34, the level-shaped one-shot of D24, the auto-Getir on placing of D23 and
the trigger part of D44.
- Automatic sync per folder/repo, inherited: Otomatik: kapalı (L0) /
  Otomatik: senkron (L2: pull, push own commits) / Otomatik: commit ve
  senkron (L3: commit changes, new files included, then sync). Runs at start
  and every 15 minutes while the app runs. Stored configs are migrated: each
  key keeps exactly what ran there (L0 under "manual").
- Sync Now is a drop-down: a click opens Sadece çek / Senkronla (çek ve
  gönder) / Commit et ve senkronla…, the last asking one commit message
  (prefilled "Changes from <machine>"). It began as a split button with
  sync as the main click; after using it the maintainer wanted every run
  picked from the list (same day). Row menus get the same three under a
  Sync Now submenu.
- Nothing downloads except Getir / Hepsini indir: not the timer, not Sync
  Now, not placing a repo (maintainer: "never"). It happened the same night:
  turning the root to automatic in the old model started cloning all 67
  placeholders, and the app froze during it.
- Uncommitted edits no longer stop a run (maintainer chose the recommended
  "pull/push when safe"): a fast-forward is tried and git refuses by itself
  when it would touch an edited file (reported, nothing changed); local
  commits are pushed while files are being edited. Diverged history with
  tracked edits is still reported: a rebase needs a clean tree and stashing
  is never done.
- Auto-commit and Commit and Sync take new files too (`git add -A`, .gitignore
  respected); the maintainer chose this over skipping secret-looking files.
- CLI: `level PATH L0|L2|L3` (no --trigger); `sync [--mode pull|sync|commit]
  [-m MESSAGE]`.

## D55 — A stall leaves a trace; the maintainer's app runs a tested copy (Claude, 2026-12-08, M3)
The same night the app froze during a 67-repo download and GNOME offered to
force quit it; nothing showed what it was doing, and the freeze could not be
reproduced with local remotes (20 parallel clones kept the UI under 0.2 s).
- `gui/watchdog`: the UI thread re-arms faulthandler every second; a main
  loop stuck for 6 s writes every thread's stack to
  `~/.local/state/arboretum/hang.log`. Read it first when the maintainer
  reports a freeze.
- Minutes later the maintainer reopened the app while Claude was halfway
  through a change, and it failed to start (the launcher ran the checkout).
  `setup.sh` now copies the package to
  `~/.local/share/arboretum/app` and the launcher runs that copy; Claude
  re-runs it after each tested change.

## D56 — A running download or sync can be stopped (maintainer, 2026-12-08, M3)
The maintainer wanted to stop a mass download and could not. The task bar
has a Stop button for Get, Sync Now and the background sync. Claude chose
where a stop takes effect, so that no repo is left half done:
- Repos not started yet are skipped; their placeholders stay empty.
- A running network git (clone, fetch, push) is ended: its process group gets
  SIGTERM. git removes a half clone by itself and leaves the empty folder
  (checked by hand with a 240 MB repo, three timings); a push is all or
  nothing on the remote.
- Local steps (status, fast-forward, rebase, commit) are never interrupted:
  the run stops before the next step, so nothing is ever half-rebased.
- A stopped repo is reported as skipped ("stopped") and its last sync record
  is kept. Quitting the app stops the running task the same way, since
  network git runs in its own process group and would outlive the app.
The token is `progress.Cancel` (plain threading, no GTK).

## D57 — The repos panel opens at once and loads little (maintainer, 2026-12-08, M3)
The maintainer found the GitHub repos panel very slow. Measured on their
line that night (about 6-10 KB/s to GitHub and Debian alike): REST
`/user/repos` sends full repo objects, 430 KB for 100 repos, which took over
a minute or broke off (`IncompleteRead`, which also escaped as a non-network
error). Claude chose:
- The list comes from GraphQL `viewer.repositories` with only the fields
  the app uses: 19.7 KB for the maintainer's 76 repos, 5.7 s on that line.
  REST stays as the fallback when GraphQL is refused (not on network
  errors, which would only double the wait). A cut-off HTTP answer is a
  network error.
- The last list is kept in `~/.local/state/arboretum/repos.json` (names,
  URLs, flags; never a token) and shown at once when the panel opens, with
  "Updating…" in its header until GitHub answers; ticks survive the swap. If
  the update fails the old list stays, marked "Could not update". Logging
  out deletes the file. The cache is also the "repos already seen" list M6
  needs.

## D58 — The sync setting reads Default / Off / On / On (commit) (maintainer, 2026-12-08, M3)
"Otomatik: kapalı (varsayılan)" next to "Otomatik: kapalı" confused the
maintainer: at the root both mean the same. Their naming: the setting is
shown as a sync icon (Claude drew ⇅ for pull and push; Adwaita's refresh
icon is already the repos panel's reload) followed by Varsayılan / Kapalı /
Açık / Açık (commit). The root has no Default: there is nothing above it to
follow, and Off there keeps no setting at all. Below the root Default comes
first; the open list adds what it means right now ("üst klasör: Açık"), the
button shows only "Varsayılan". Row badges use the same icon and word.

## D59 — Repos look like repos in the list (maintainer, 2026-12-08, M3)
A downloaded repo had the same folder icon as a plain folder. Rows now use
the terminal panel's marks (D53): the repo icon in green for a repo on this
computer, in yellow for one not downloaded, uncoloured for a git repo the
tree does not hold; folders and project folders keep the folder icon. The
address row shows the same mark for a repo.

## D60 — The remotes are watched and what waits is shown at every level (maintainer, 2026-12-08, M3)
The maintainer wants to know, without asking, when a downloaded repo has new
commits on its remote, changes not committed or commits not pushed, "in the
repo's folder and inside it, in plain sight".
- At start and every 15 minutes (with the automatic sync, D33) every
  downloaded repo is fetched: `git fetch` only, which moves remote-tracking
  refs and never the branch, the working tree or the user's commits. Repos
  with automatic sync on are left to the sync right after, which fetches
  anyway. "Uzakları şimdi kontrol et" (since 2026-12-10 only in the
  header popover, no longer in the main menu) does it at once;
  both can be stopped (D56).
- Repo rows show coloured pills: "↓ 2 yeni commit" (blue), "↑ 1 gönderilmedi"
  (green), "✎ 3 değişiklik" (yellow; changed, new and conflicted files). The
  subtitle keeps the branch and problems only.
- Folder rows show how many repos below have each ("↓ 2 repo"), the tooltip
  lists them: a waiting repo is seen from the root down.
- Inside a repo a banner says it all in one sentence with the action that
  settles it: Çek, Senkronla, or Commit et ve senkronla… (also when edits
  and diverged history make a plain sync impossible).
- With the window closed, newly arrived commits become one notification
  per repo, not one per interval.
Statuses are read locally (`git status`) on every listing, off the UI thread.

## D61 — One mark, the maintainer's colours, badges instead of subtitles (maintainer, 2026-12-08, M3)
Supersedes the colours of D53 and D59 and the pill wording of D60.
- The folder list, the address row and the terminal header show the same
  mark. A tree repo's colour: red not downloaded, yellow changes not
  committed, blue commits not pushed, green all committed and pushed
  (changes win over unpushed commits: a commit comes first). A git repo
  outside the tree and every folder are plain (the red folder of D53 is
  gone: "unnecessary").
- Commits waiting on the remote are a blue badge "Uzak +N" on the repo's row
  and in the terminal header; a folder row says "Uzak: N repo". Unpushed
  commits and changes keep their badges ("↑ N gönderilmedi", "✎ N değişiklik").
- What used to be a repo's subtitle ("İndirilmedi", "master · güncel", "Git
  reposu, ağaçta değil", ...) is badges: branch, problems, what waits, or
  "güncel". Folder rows keep "N repo" as their subtitle. The badges wrap
  onto another line before squeezing the name (a narrow row once showed
  "l-i-b").

## D62 — Badges beside the name, Remove From Computer as an icon (maintainer, 2026-12-08, M3)
The badges of D61 (branch, "güncel", "Uzak +N", ...) sit right after the
name on the left, not at the row's right edge; the row's name and badges
are built by hand since an action row's title takes no widgets. A folder's
"N repo" is a line under its name. "Bilgisayardan kaldır…" left the row:
first a trash icon, then, at the maintainer's word, only an item in the
row's ⋮ menu (it still asks first, D35). Get moved there too, at the
maintainer's word; inside a repo not downloaded the big Get button stays.
Only the setting badge, the warning and the ⋮ menu remain at the right.

## D63 — Remote check and automatic sync have their own schedules (maintainer, 2026-12-08, M3)
The maintainer wants to set how often each runs; both were one 15-minute
timer. Main menu → Zamanlama… sets "Uzak kontrolü" and "Otomatik senkron"
in minutes (1 to 1440, default 15 each; `check_interval_minutes`,
`sync_interval_minutes`). A one-minute tick runs whatever is due
(`syncrules.due`); both run at start; a busy minute is retried the next.
When both are due, repos with automatic sync are only synced (the sync
fetches anyway). A stored value the app cannot use reads as the default.


## D64 — Local changes show up at once: downloaded repos are watched (maintainer, 2026-12-08, M3)
The maintainer wants a repo's local state (changes, staged files, commits
not pushed, branch) to show the moment it changes, not at the next listing
or scheduled check (D60 read statuses only on listing).
- Linux has no recursive watch for an ordinary user: an inotify watch on a
  folder reports only its direct entries, and a folder's size and mtime do
  not change when a file deeper down does. fanotify on a whole filesystem
  needs root; running the app (or a helper) as root was rejected: one bug or
  hostile repo would own the machine, root-made files break ownership, and
  a password at every login (D51) is a bad habit.
- So every downloaded repo is watched with inotify (`Gio.FileMonitor` or
  equivalent), one watch per directory: the working tree's directories
  minus what git ignores (`node_modules`, `build`, ...), plus `.git` files
  that mark commit/add/push/pull/branch (`index`, `HEAD`, refs). A new
  directory gets a watch when it appears.
- An event maps to its repo by path (longest prefix), waits ~1 s so a burst
  (save, `npm install`, checkout) becomes one `git status` of that repo only,
  off the UI thread; its badges and the counts of the folders above update.
- The per-user limit (`fs.inotify.max_user_watches`, 65536 on the
  maintainer's machines) is enough for now and shared with editors. The
  limit is not raised. When the watches run out, the app says so plainly
  (not silently stale badges); the repos left unwatched fall back to the
  listing and the schedules, and the maintainer decides then (raising the
  limit once from the .deb was the discussed option).

## D65 — Every downloaded repo at a glance, and synced together, from any folder (maintainer, 2026-12-08, M3)
The maintainer wants to see, whatever folder they are in, whether all their
downloaded repos are in sync, and to sync all of them in the mode they pick,
as Sync Now at the root does, without going back to the root. Claude chose:
- The header's title (where "Arboretum" stood) becomes a button showing the
  whole tree: a mark in a single repo's colours (D61; a warning sign when a
  repo needs a look) and either "Hepsi senkron" or counts per kind ("Uzak: 1
  repo", "↑ 1 repo", "✎ 2 repo", "⚠ 1 repo"). With nothing downloaded the
  title stays.
- Its popover lists the repos that wait, grouped (needs a look, changes,
  not pushed, new on the remote; eight per group, then "and N more"), each
  leading into the repo, where the banner settles it (D60). Below: when the
  remotes were last checked, Pull Only / Sync / Commit and Sync… for all
  downloaded repos (the same confirmation and commit message as at the
  root), and Check Remotes Now.
- "Needs a look": a rebase or merge in progress, conflicts, a branch with no
  upstream, or a last get/sync that ended in attention or error.
- Every listing now reads the status of every downloaded repo, not only
  those under the folder on screen (local `git status`, tens of ms for a
  handful of repos).
- A sync that reached every downloaded repo fetched every remote, so it
  counts as a remote check ("last checked" stays honest).
- The top bar icon's menu: its single Sync Now became the three modes,
  for all downloaded repos.

## D66 — A terminal starts only when asked (maintainer, 2026-12-08, M3)
Changes D49/D53's "started the first time the panel shows the folder". The
maintainer clicks folders just to pass through or by chance, and each click
left a shell running there. Now a folder without a shell shows "Burada
henüz terminal yok" with an Open Terminal button (focused when the panel
opens, so Enter starts it); a folder that already has one switches to it
at once, as before. Open Again after `exit` is unchanged.

## D67 — The terminal shows the row's badges (maintainer, 2026-12-08, M3)
Extends D61: the terminal header showed only "Uzak +N". The maintainer wants
whatever badges the folder's row shows in the list (branch, "✎ 3
değişiklik", "İndirilmedi", folder counts, ...) in the terminal too. They sit
in the header right after the mark, on its line (the maintainer's choice
over a line of their own under the header); a folder inside a repo shows the repo's badges, as its
mark already does. One source for both (`labels`), so they cannot drift.

## D68 — Files dropped on the terminal are typed in as paths (maintainer, 2026-12-08, M3)
In GNOME Terminal the maintainer drags a file onto the terminal and its path
lands on the command line (Claude Code then takes a dropped image as an
image). VTE leaves drops to the app, so Arboretum's terminal took nothing.
Now a drop of files types each path shell-quoted, separated and followed by
a space, as GNOME Terminal does; dropped text is typed as it is. It goes in
as a paste (`paste_text`, bracketed when the program asks), which is how
GNOME Terminal hands it over too, so programs that treat a pasted image
path specially behave the same. Files without a local path give their URI.

## D69 — The banner inside a repo in the badge's colour, its button green (maintainer, 2026-12-08, M3)
Inside a repo with changes the banner ("15 değişiklik commit edilmedi") was
white while the repo's row in the list says the same in yellow. The banner
now takes the colour of the row's badge for what matters most, as the mark
picks it (D61): yellow when there are changes, else blue (commits not
pushed, or new on the remote). Its button, the action that settles it, is
green, whatever it says (Commit et ve senkronla…, Senkronla, Çek); the
maintainer asked for Commit et ve senkronla and Claude kept the three alike.

## D70 — Tabs for the open terminals, and a way back to their folder (maintainer, 2026-12-08, M3)
Moving between projects the maintainer walked the folders (up, in, up, in)
when all they wanted was another open terminal. They proposed a row of the
open terminals at the top of the panel and a button that takes the left
side to the terminal's folder, either beside the window buttons or on the
tab. Claude chose:
- A row of tabs under the panel's header, one per open terminal in the
  order opened, each with the folder's mark (D61) and name (full path in
  the tooltip). It shows when there are two or more, or one while the panel
  shows another folder. A tab shows its terminal and leaves the left side
  where it is (changed by D86: the left side selects the tab's folder).
- Each tab has a ×. It closes the terminal at once when only the shell runs
  there; when another program runs in the foreground (a build, an editor,
  Claude Code) it asks first.
- "Bu klasörü solda göster" is a folder button in the header, just left of
  the window buttons, so it works with a single terminal too; the left side
  enters the folder and the panel stays on the same terminal. Moved on
  2026-12-10 (maintainer) to just left of the folder's name in the middle
  of the header: it belongs next to what it acts on. Removed by D86.
- Found on the way: removing a terminal (closing, or `prune` after a folder
  went away) left its shell running unseen; the widget's end does not end
  the child. Closing now sends SIGHUP to the shell's and the foreground
  process groups, as closing a terminal window does (never the app's own).

## D71 — Sync Now: Çek, Gönder, Eşitle, Commitle ve Eşitle (maintainer, 2026-12-08, M3)
The maintainer named Sync Now's choices: Çek, Gönder, Eşitle, Commitle ve
Eşitle (English source: Pull, Push, Sync, Commit and Sync…). Gönder is new:
`Mode.PUSH` sends commits already made and does nothing else. It never
pulls, rebases or commits; when the remote has new commits it pushes
nothing (a push would be rejected, and pulling was not asked for): diverged
history is reported and Eşitle settles it, a repo only behind is left as
it is. The same four are everywhere Sync Now is: the folder bar, the row
menu, the header popover (D65) and the top bar icon's menu. Inside a repo
with only commits to send, the banner's button is now Gönder (Eşitle when
the remote has new commits too). The Sync Now button got an icon of its
own (two chasing arrows drawn by Claude, `arboretum-sync-now-symbolic`;
Adwaita's emblem sits in a filled square and read as a badge) and moved
next to the automatic sync drop-down, at the maintainer's word; Get All
stays at the right edge. CLI: `sync --mode push`.

## D72 — Scheduled work runs out of sight; it never moves the terminal (maintainer, 2026-12-10, M3)
The maintainer saw the bottom bar come up every so often "checking
something" without having turned anything on: the scheduled remote check
(D60, D63) used the same bar as the work the user starts. Asked whether to
hide it, make it switchable off, or both, they chose to hide it only; the
check keeps running so the badges stay current.
- Scheduled work (remote check, automatic sync) is a silent task: the
  bottom bar does not open for it. The bar stays for work the user starts,
  including "Uzakları şimdi kontrol et".
- If the user starts something while silent work runs, the bar opens on it
  (with Stop) beside the "wait" toast, so the wait is never unexplained.
- Found at the same time: after such a check the terminal panel jumped from
  the tab the user had picked back to the folder on the left. Every finished
  task refreshes the list, and the refresh told the panel to follow the
  left side again. The panel now follows the left side only when what the
  left side points at changes; a refresh repeating it changes nothing.

## D73 — The main menu loses Refresh, Check Remotes Now, Open in Files (maintainer, 2026-12-10, M3)
The maintainer asked to drop the main menu's first three entries. Each
stays reachable elsewhere: Refresh (rescan for new repos) on F5, Check
Remotes Now in the header popover (D65), Open in Files as the button at
the right end of the address row (added the same day).

## D74 — The two sync icons swap (maintainer, 2026-12-10, M3)
The maintainer asked to swap the icons of the automatic sync setting and
Sync Now. The setting (drop-down, and the small mark on rows with automatic
sync) now shows the two chasing arrows; Sync Now shows the up/down arrows.
Only `labels.SYNC_ICON` and `labels.SYNC_NOW_ICON` changed values; the icon
files keep their names.

## D75 — The automatic sync button always reads "Oto Senk.", green while on (maintainer, 2026-12-10, M3)
The drop-down's button showed the chosen setting (Varsayılan, Kapalı, ...).
The maintainer wants it to read "Oto Senk." (`Auto Sync`) after the icon,
always, and be green when automatic sync is on for the open folder (the
effective level, so an inherited On counts), in its usual colour when off.
The open list stays as it was (Default with what it means here, Off, On,
On (commit)) with a check beside the chosen one; our own list factory had
dropped GTK's check, so the row draws it (`object-select-symbolic`,
following the list item's `selected`). The full setting stays in the
tooltip.

## D76 — New Folder moves to the address row (maintainer, 2026-12-10, M3)
New Folder left the folder bar for the address row's right end, just left
of Open in Files: both act on the folder the row shows. The folder bar now
holds only sync controls, so it hides where the tree does not reach
(it used to stay there for New Folder alone).

## D77 — Favorites (maintainer, 2026-12-10, M3)
The maintainer asked for favorites. Asked where and whether they travel,
they chose the recommended answers: a star button in the header (right of
the main menu) opening a list, and favorites kept in the tree so they
travel to the other machines with it (paths are the same on every
machine). Any folder under the root can be starred, in the tree or not;
files cannot. Starring is from the row menu or from the list's button for
the open folder; the list unstars with × and reorders by drag. No keyboard
shortcut: Ctrl+D would be taken from the shell in the terminal panel.
A star follows its folder when it is moved or renamed. It goes when the
user deletes the folder (trash, Remove From Tree), because they asked for
that folder to be gone; it stays, dimmed, when the folder is only missing
on this machine, since it may exist on another or come back. A missing
favorite is never removed by itself.

## D78 — Favorites as a strip, not a drop-down; a distinct address row (maintainer, 2026-12-10, M3)
Changes D77's list. The maintainer did not want to open a drop-down each
time: the favorites are now a row of chips above the address row, always
there. A chip goes to the folder; the terminal panel follows the folder on
screen as before, so its shell shows, or Open Terminal when it has none
(D66 kept, Claude's recommendation, accepted). The header star is now a
toggle that hides or shows the strip, remembered in ui.json. With nothing
starred the strip is not shown at all, not even a hint (maintainer). The
open folder's chip is highlighted; a chip is unstarred from its right-click
menu and reordered by drag; a missing one stays dimmed and only says so
when clicked. Starring the open folder moved from the drop-down to a star
button at the address row's right end, filled when starred.
The maintainer also found the address row blending in with everything
else. It now has an accent-tinted background and frame, accent-coloured
separators, and the current folder larger and in the accent colour.

## D79 — One action colour, colour only for states, a neutral address row (maintainer asked, Claude designed, 2026-12-10, M3)
The maintainer liked the favorites but found the UI uneven, and the address
row's red tint (D78 tinted it with the system accent, which is red on the
home laptop) read as a danger zone: "there is no colour tint there". They
asked for a modern, plain, consistent UI with consistent alignment and
left the design to Claude. Changes D78's address row; keeps D61's colours,
D69's and D75's green.
- The app sets its own accent: green (libadwaita's `--accent-green`). With a
  red system accent, Save and Remove From Tree, Open Terminal and a
  destructive button all looked alike; the maintainer had already asked for
  green action buttons (D69, D75). Suggested buttons, selection, checks, the
  automatic sync "on" button and the banner's button are now that one green.
- Colour means a repo state and nothing else: red not downloaded or a
  problem, yellow changes, blue commits waiting, green clean (D61), plus the
  yellow star. Navigation and chrome are neutral.
- The address row stays apart from the buttons by shape, not colour: a
  framed field on the view background; the current folder in bold in the
  normal text colour. First as high as the folder bar's buttons (34 px);
  the maintainer found that too thin the same day, so it is 44 px with
  slightly larger text.
- "Where you are" looks the same everywhere: the open folder's favorite
  chip and the current terminal tab get a neutral fill and a bold name (the
  chip was yellow). Other chips are outlined.
- One badge style: the setting badge ("⇅ Açık") is the same pill as the
  branch; state badges are bold in their colour on a tint of it.
- One inset (12 px) on every side of both panes, a 6 / 12 px vertical rhythm;
  the banner inside a repo is inset and rounded like the list under it.
- The header's overview popover reads like a menu: every line starts at
  the same inset, the four Sync Now modes are flat like the folder bar's
  list, repo paths in normal weight.
- The terminal header reads like the folder's list row (mark, name, badges
  at the left), so badges no longer squeeze the name to "api-…"; its
  go-to-folder button uses the repos panel's "show in the tree" icon (it
  used Open in Files' icon for a different action).
- The welcome page's menu moved to the left, like the main window's (D52).

## D80 — Get All leaves the folder bar for the main menu (maintainer, 2026-12-10, M3)
The maintainer: almost nobody downloads every repo of a folder at once, so
the button does not earn its place in the folder bar. It is now the first
item of the main menu ("Get All Here"), acting on the open folder as the
button did; it is greyed out where the button was hidden (inside a repo,
outside the tree). The folder bar keeps only the automatic sync setting and
Sync Now. Getting single repos is unchanged: the row menus (Get, and Get
All on a folder) and the Get button on an empty repo's page.
- Same day, the maintainer: the two buttons left in the folder bar (Auto
  Sync, Sync Now) go to its right edge. Sync Now is "Şimdi Senk." in
  Turkish (was "Şimdi senkronla"), matching "Oto Senk."; the row menus'
  submenu and the other strings naming the command use the same words.

## D81 — Favorites as a section of rows above the folder's lists (maintainer, 2026-12-10, M3)
Changes D78's strip. The maintainer wanted the favorites to look like the
folders and repos in the list, not like chips: they are now a "Favorites"
section at the top of the list area, above "On This Computer" (İndirilenler),
with rows built like the list's own (mark coloured by state, badges, ⋮ menu
and right-click), the same in every folder. The header star still shows or
hides it, now with a slide animation. One click opens a favorite (the
folder's own rows open on a double click; favorites are there to be one
click away). The open folder's row has the neutral "where you are" fill; a
missing favorite is a dimmed row that says so; rows reorder by drag. With
the section shown, the folder's lists always carry their headings, so the
favorites do not seem to run on into them. The section scrolls with the
list (Claude's choice; a fixed one would eat the list's height with many
favorites).

## D82 — A tighter folder bar (maintainer, 2026-12-10, M3)
With Auto Sync and Sync Now at the right edge (D80) and the list's heading
at the left, the 12 px above and below the folder bar read as empty space
to the maintainer. The bar now sits 6 px under the address row and 6 px
above the list or the banner.

## D83 — The favorites section tinted navy (maintainer, 2026-12-10, M3)
The maintainer wanted the favorites to stand apart from the folder's own
lists: the section's list background is tinted towards navy (libadwaita's
blue 5 mixed 22 % into the card colour, so light and dark keep their
contrast). The maintainer found that too light the same day: now 32 % in
the light style and, in the dark style, a deep navy (#12306e) mixed 60 %.
That read as garish ("cırtlak"); the maintainer asked for a pastel that
stays dark, like the navy at low opacity: a greyer navy (#2a3f6e) mixed
35 % into the card colour.
GTK 4.18's CSS has no prefers-color-scheme, so the dark rule is a second
CSS provider the app adds and removes as libadwaita's dark flag changes. A deliberate exception to D79's "colour only for states", at the
maintainer's word; rows, marks and badges keep their usual colours.

## D84 — The address row loses its frame (maintainer, 2026-12-10, M3)
The maintainer: the address row's dark background is enough to set it
apart; the thin frame (D79) goes. It keeps the view background and rounded
corners; without the frame it is 42 px high.
The open folder at the row's end is no longer bold (D79): going one level
deeper turned it into a normal-weight button and its name jumped sideways,
which the maintainer found distracting. It now has the buttons' weight and
the same 10 px either side, so names keep their place.

## D85 — More room between the list's sections (maintainer, 2026-12-10, M3)
Favorites, On This Computer and Not Downloaded and Folders sat 18 px apart
and ran together; they are now 30 px apart (`window.SECTION_GAP`).

## D86 — A terminal tab selects its folder on the left (maintainer, 2026-12-10, M3)
Changes D70's "a tab leaves the left side where it is". The maintainer
wants the project picked in the terminal to be the one selected on the
left too. Picking a tab now opens the folder's parent on the left and
selects the folder's row, scrolled into view; the root, having no row, is
shown with nothing selected. That is the inverse of how the panel follows
the left side (a selected folder), so selecting the row keeps the panel on
the tab. Claude's choice: select the row rather than enter the folder; the
row's menu, Sync Now and the repos panel's target then act on that
project. The header's "Bu klasörü solda göster" button (D70) is gone at
the maintainer's word: the tab now does that job.

## D87 — Windows after the first release; both on GitHub Releases, unsigned (maintainer, 2026-12-10)
Friends of the maintainer want the app on Windows and macOS. Order, at the
maintainer's word: finish M4 (the `.deb` and the first GitHub Release),
then a Windows build; every release after that carries both the `.deb` and
the Windows installer. macOS follows Windows. Builds are unsigned for now:
Windows SmartScreen and macOS Gatekeeper warn on first start, which is
acceptable for friends; signing (paid certificates) is revisited when users
outside that circle appear. Narrows D12 and widens D17.
Claude's design, which the maintainer accepted: keep Python + GTK4 +
libadwaita on every platform (they run on Windows and macOS; Gaphor ships a
PyGObject GTK4/libadwaita app this way) rather than rewrite the GUI in Qt
or a web toolkit. The core is already GTK-free; the Linux-only pieces
(libsecret, Gio trash, XDG autostart and paths, VTE terminal, tray icon)
go behind small per-platform modules. The Windows build is made by GitHub
Actions (MSYS2 GTK runtime, frozen into an installer), and the test suite
runs on Linux and Windows there, since no maintainer machine runs Windows;
friends do the hands-on checks.

## D88 — How the app behaves on Windows (Claude, 2026-12-10, W)
Choices made while porting (D87), each to keep the product rules on a
platform that lacks a Linux piece:
- Delete goes to the Recycle Bin only on fixed drives. Removable and network
  drives have no Recycle Bin and Windows would delete for good there, so the
  move is refused with a message; FOF_WANTNUKEWARNING makes Windows ask
  should it still decide to destroy something.
- A tree file name Windows cannot hold (`a:b`, `CON`, a trailing dot, ...)
  is an unsafe path there: `a:b` would name an alternate data stream and
  `CON` a device. Shown as a problem, never written.
- Junctions count as links: never followed, never written through.
- No tray icon on Windows (no StatusNotifierItem): closing the window quits,
  and Start at Login opens the window minimized instead of hidden.
- One app at a time through a named mutex (GApplication's uniqueness needs
  D-Bus); a second launch brings the running window forward. A tree file
  opened while the app runs is not handed over yet.
- Login token in Windows Credential Manager, through ctypes: no extra
  dependency in the installer.
- Settings in %APPDATA%\Arboretum, window state and logs in
  %LOCALAPPDATA%\Arboretum (not roamed with a domain profile).
- No terminal panel on Windows for now (no VTE).
- A clone that is stopped or fails ends git hard on Windows, so git cannot
  remove its half clone. The engine then moves what is in the placeholder
  to the trash and recreates it empty: the folder was an empty placeholder
  when the clone began, so all it holds is git's (everywhere, also after a
  timeout on Linux). Trashed, not deleted, as the product rules require.

## D89 — The Windows installer (Claude, 2026-12-10, W)
- PyInstaller freezes the app with MSYS2 UCRT64's Python, PyGObject, GTK4,
  libadwaita and Adwaita icons (the way Gaphor ships a PyGObject GTK app);
  NSIS makes the installer. PyInstaller is pip-installed into a build venv
  on the CI runner: a build tool, never something users install.
- Per-user install to %LOCALAPPDATA%\Programs\Arboretum, no admin rights or
  UAC prompt (friends install it without asking IT). Start menu shortcut,
  `.arboretum` file type, uninstall entry, all under HKCU.
- Uninstall removes only the app's own files and registry entries (and the
  start at login value, which would point at nothing). Settings, the login
  in Credential Manager and the user's projects stay.
- Git is not bundled: Git for Windows is what Windows developers already
  have and keep updated. Without git the app says so at start and offers
  the download page.
- The app has no console; what it prints goes to
  %LOCALAPPDATA%\Arboretum\arboretum.log, rewritten at each start, for
  bug reports.
- The UI language follows Windows' display language (Windows sets no LANG);
  LANGUAGE still wins when set.
- CI installs the built installer silently, takes screenshots of the
  installed app (English, Turkish, Turkish without git, the runner's
  default), uninstalls it and checks nothing of the app is left; the
  screenshots are a workflow artifact.

## D90 — Windows: a terminal button that opens the system's terminal; crumbs fixed (maintainer report, 2026-12-10, W)
First hands-on report from Windows: the header had no terminal button (the
VTE panel does not exist there) and the address row lost its crumbs inside
a folder. The terminal button now opens Windows Terminal (else PowerShell,
else cmd) in the same folder the panel would show: the selected folder,
or the repo / folder on screen. The crumbs: the root crumb's tooltip was
given the root as a Path; Debian's PyGObject takes that, MSYS2's newer
one raises TypeError, which stopped the row half built (at the root there
is no root button, so only folders showed it). GTK string properties get
str, always. Found by the smoke job, which now screenshots two folders on
Windows, one with a path long enough to scroll.

## D91 — The package recommends wl-clipboard (maintainer, 2026-12-11)
Maintainer's report: text selected with the mouse in Claude Code inside the
terminal panel said "copied", pasted inside the panel, but came out empty in
a browser. Claude Code, as many terminal programs, selects text itself and
writes the clipboard with `wl-copy` (or `xclip` / `xsel`) and, without
those, with the OSC 52 escape sequence. VTE 0.80 ignores OSC 52 (checked:
a fed sequence leaves the clipboard empty), and the machine had none of the
tools, so the text never reached the system clipboard. Options put to the
maintainer: OSC 52 in the panel (a filter between the shell's pty and VTE;
works for every program, but a large change on the terminal's hot path) or
the `wl-clipboard` package (small, helps programs that call wl-copy). The
maintainer chose the surer and easier one; installed on the work computer,
it fixed the case. The `.deb` now recommends `wl-clipboard`. Shift+drag
still selects with VTE itself (copy with Ctrl+Shift+C) for programs that
only know OSC 52.

## D92 — The header overview's list: check first, icons, no title or lines (maintainer, 2026-12-14)
The maintainer asked for the header popover (D65) to read as one plain list:
- The title "Sync Now, all downloaded repos" is gone, and so are the
  separator lines.
- The remote check moves from the bottom to the top of the actions and is
  called "Uzak kontrol" (English source: Check Remotes; was Check Remotes
  Now).
- Every action has an icon on its left. Claude chose them: refresh for the
  check; Pull and Push are the halves of the Sync Now icon, drawn for this;
  Sync keeps the Sync Now icon; Commit and Sync has the pencil that marks
  uncommitted changes.
The state line, the time of the last check and the repos that wait stay
above the actions. The folder bar's Sync Now list, the row menu and the top
bar icon's menu are unchanged.

## D93 — The local installer is `setup.sh` in the repo's root (maintainer, 2026-12-14)
It was `tools/install-local.sh`, among the development tools. The maintainer
runs it themself to try changes, so they asked for it where it is found at
once. What it does is unchanged, `--remove` included.

## D94 — A branch not pushed yet is calm, not red (maintainer, 2026-12-14)
Changes D65, where a branch with no upstream "needs a look". The maintainer
met a red "uzak dal yok" on a repo where an agent had just opened a branch,
and could not tell what it meant. Every new branch starts this way, so:
- The badge says "henüz GitHub'da yok" (English source: not on GitHub yet)
  in the blue of commits not pushed, with a tooltip that explains it. The
  repo's mark is blue too, unless changes make it yellow; it was green with
  "Everything committed and pushed", which was wrong.
- The header counts it apart ("Yeni dal: 1 repo") instead of under ⚠, and
  does not say "Hepsi senkron": the work is still only on this computer.
- The automatic sync does not warn about it. A sync the user starts still
  says the branch was not synced, in the same words.
Rebase or merge in progress, conflicts and failed syncs stay red. The words
name GitHub, as the maintainer approved, also for a remote elsewhere.

## D95 — A warning ends when its cause does (maintainer's report, 2026-12-14)
"Needs a look" in the header stayed after the repo had been fixed. It came
from the saved result of the last sync, which only the next sync replaced.
Now (Claude's design):
- The saved result is compared with the repo's git status on every listing
  (`engine.still_failed`): a conflict, a push or a commit that failed counts
  only while the repo still shows it. The row's warning icon follows.
- A remote that could not be reached leaves no trace in git status, so that
  warning stays until a remote check or a sync gets through.
- Git status is read again when the window becomes active, since repos are
  often fixed in another window. Watching the repos (D64) remains the plan
  for changes made while the window stays active (the terminal panel).

## D96 — One Turkish word for sync: "Eşitle" (maintainer, 2026-12-14)
The Turkish UI mixed "senkron", "Senk." and "Eşitle". The maintainer wants
only "Eşitle". Buttons read "Şimdi Eşitle" and "Oto Eşitle" (were "Şimdi
Senk.", "Oto Senk.", D75 and D80). Sentences inflect the same word (Claude):
"Otomatik eşitleme", "eşitleniyor", "Hepsi eşitlenmiş". No new Turkish string
uses "senkron". English strings are unchanged; older entries here keep the
words of their day.

## D97 — Multiple terminals per folder (maintainer, 2026-12-14)

One shell per folder prevented running independent tasks side by side.
The panel's + starts another shell in the original folder even if the
current shell has changed directory. Number sibling tabs and remember
the most recently used surviving session when returning or closing a tab.

## D98 — Edit text beside terminals (maintainer, 2026-12-14)

Double-click a readable file to view, edit and save it without leaving the
project. Use the existing terminal panel and GTK text editing. Detect UTF-8
text by content so extensionless scripts work too. Limit synchronous loading
to 2 MiB to bound layout and read costs. Other files, links and installations
without the panel keep the external opener. Reopening a path selects its
existing tab so there is only one draft. Refuse to overwrite changed files
and prompt before discarding unsaved edits.

## D99 — Image and video tabs (maintainer, 2026-12-14)

Double-click common image and video files to preview them alongside terminals
and text drafts. Use read-only GTK widgets. Videos start paused and pause when
hidden to avoid unexpected audio. Offer the default app if decoding fails.
Recommend Debian's libgtk-4-media-gstreamer, gstreamer1.0-plugins-good and
gstreamer1.0-libav for playback and webp-pixbuf-loader for WebP. The panel
remains usable without optional codecs.

## D100 — Markdown reading mode (maintainer, 2026-12-15)

Keep Edit as the initial mode and add Preview within each Markdown tab.
Render the current buffer so drafts need no save. Use Debian's
`libmd4c-html0` via ctypes for GitHub-style Markdown including task lists,
tables and strikethrough. Translate the parser output into GTK text tags.
No browser, remote fetches or embedded HTML execution. Links show their
labels and images their alt text. Saving always writes the source buffer.

## D101 — Highlight source and Markdown while editing (maintainer, 2026-12-15)

Use GtkSourceView 5 through Debian's gir1.2-gtksource-5 package. It integrates
with GTK text buffers and provides language definitions and Adwaita schemes.
Detect the language from filename and content type, including extensionless
scripts. Keep plain text editing when detection fails or the binding is
absent. Preview keeps its own formatting (D100).

## D102 — Make local setup failures visible (maintainer, 2026-12-15)

A failed prerequisite check left an older copy installed and the failure
was easy to miss. Report the failed stage on stderr, preserve the original
exit code and show a localized desktop alert through Zenity or notify-send
when available. Missing recommendations remain nonfatal terminal notices.

## D103 — Render Markdown with WebKitGTK (maintainer, 2026-12-15)

D100's text tags lost links and table layout. Keep MD4C's GitHub dialect
and use the GTK4 WebKit API (Debian gir1.2-webkit-6.0), loaded only on
Preview. Bundle github-markdown-css 5.8.1 from the npm release (MIT, license
beside the stylesheet). Reuse GtkSourceView for labeled fenced code.
The pencil and eye controls sit in the panel header with localized tooltips.

Drafts can come from untrusted repositories. Use an ephemeral network
session, disable JavaScript and raw HTML, restrict resources with CSP and
embed only checked local images. Allow in-page fragments, open supported
relative file links in the panel, and hand user-clicked HTTP(S) links to
the default browser. No automatic downloads of remote images.

## D104 — Keep the browsing position inside a terminal's folder (maintainer, 2026-12-15)

Selecting a terminal tab while browsing its folder or a descendant keeps
the directory, selection and scroll position. Outside that subtree D86
still reveals the terminal's folder. File tabs already keep open terminals
in the tab row, so remove the redundant Show Terminal header button.

## D105 — Pending action at the left of the folder bar (maintainer, 2026-12-15)

Save vertical space inside a repo by putting the D60 button first, with an
attached summary, opposite Auto Sync and Sync Now. Keep the full explanation
in the tooltip. Wrap the two groups separately on narrow screens. In deeper
folders the repo action remains available even when the folder has no sync
controls. Refresh the action target on navigation before async status arrives.

## D106 — Keep the commit prompt short (maintainer, 2026-12-15)

Keep the target heading, labeled commit message and action buttons.
The repeated sync explanation takes too much space in this frequent
operation. Keep it in the sync mode help. Commit and sync behavior is unchanged.

## D107 — Keep header alerts with their repo (maintainer, 2026-12-15)

Grouping by alert type made ownership unclear and repeated paths. Give
each waiting repo one clickable card with the parent path, bold repo name
and its own badges. Keep problems first and make the complete list scroll
independently of the actions that apply to all downloaded repos.

## D108 — Act on a selected repo without entering it (maintainer, 2026-12-15)

The left action in the folder bar targets the selected downloaded repo
or, when browsing inside a repo, the containing repo. Resolve the target
again when asynchronous statuses arrive so a previous selection cannot
take over. The right-side folder controls retain their existing scope.

## D109 — Group, fold and reorder panel tabs by project (maintainer, 2026-12-21)

Several terminals and files of one repo were scattered along the tab row.
All tabs of a project, terminals and files alike, sit together in one
outline headed by the project's mark and name, at the place of its first
tab. The project is the tree repo containing the tab, else its git work
tree, else the terminal's folder or the file's parent. Tabs are dragged to
reorder. A group's tab moves only inside its group, and only its siblings
show where it would land. A group (dragged by its header or folded tab) or
a lone tab moves among groups and lone tabs, and the landing mark is on
the whole group's edge, never between its inner tabs (maintainer,
2026-12-21).
A double-click on a group's header folds it into one tab showing the tab
on screen, or the last used, with a drop-down arrow listing its tabs to
pick the one shown; a double-click on the folded tab unfolds it. The
first click of a double-click shows a tab and rebuilds the row, so the
two presses are matched by group, not by widget. Right-click on a group
offers only Close Group: one question if a program runs in any of its
terminals, then each unsaved file asks as usual (maintainer, 2026-12-21).
Tabs carry no numbers anywhere (maintainer, 2026-12-21): inside a group a
terminal is its icon (the agent's or a terminal's) plus its subfolder
below the project's top, the folded group's list reads "Terminal",
"Claude Code", and the folded tab has no tab count. A terminal started
for Claude Code, Codex or OpenCode shows that program's icon (Claude's
own drawings, not the vendors' logos); D112 says how it is known. Order
and folding live only as long as the shells do.

## D110 — Start a coding agent from the terminal offer (maintainer, 2026-12-21)

Below Open Terminal, the offer page has Claude Code, Codex and OpenCode
buttons, and the header's + (New Terminal in This Folder) opens the same
choice with Terminal first. Each opens a new shell in the folder and types the agent's
command as the maintainer runs it: `claude --dangerously-skip-permissions`,
`codex --yolo`, `opencode --yolo`. The command is typed into the shell,
not spawned instead of it, so quitting the agent leaves a shell in the
folder; it is typed once the shell first draws (its prompt), since typing
earlier made the tty echo the line twice. The buttons are always shown:
the app's PATH can lack the user's (node version managers), so a missing
agent is reported by the shell. The commands are fixed in
`terminal.AGENT_COMMANDS`; making them a setting waits until asked.

## D111 — Open Together with linked rows (maintainer, 2026-12-21)

The offer page's rows (Open Terminal, Claude Code, Codex, OpenCode) are
each joined by a line to one tall Open Together button at their right. A
click on a line links or unlinks its row; Open Together starts every
linked row at once, each in its own shell, in row order, and shows the
first. The links are one choice for all projects, kept in ui.json
(`open_together`); until the user picks, the three agents are linked.
The header +'s list ends with the same Open Together. Open Together shows
the linked rows' icons and is disabled while none is linked. This
replaces a short-lived "All Three" button below the agents.

## D112 — Agent icon from the button, no polling (maintainer, 2026-12-21)

Agents are now started from their own buttons (D110, D111), so a
terminal's icon comes from the button that opened it instead of reading
each terminal's foreground process from /proc every 1.5 s (first D109
design). Nothing runs in the background for icons. An agent typed by hand
into a plain terminal shows no agent icon, and the icon stays after the
agent quits until the terminal closes; the maintainer accepted both.
While a drop-down or menu opened from the tab row is open, the row is not
rebuilt (status refreshes did it every few seconds and closed the list
under the pointer); it catches up when the list closes.

## D113 — Plan limits of the coding agents under the folder list (maintainer, 2026-12-22)

The maintainer wants to see what is left of the 5-hour and weekly limits of
Claude, Codex and OpenCode without spending tokens: at the bottom of the
folder side, as a proper gauge in the app's look, not a thin line of text.
One card per agent, one bar per window, showing what is left (the bar
empties), the reset time beside it. OpenCode Go also has a monthly limit,
shown because it can run out before the others. Bars use the repo states'
colours: green, amber from 25% left, red from 10%.

Each agent is asked through its own command (Claude's choice of source):
`claude -p /usage` (a local command, zero turns and zero cost),
`codex app-server` with `account/rateLimits/read`, and
`opencode api --standalone GET /api/experimental/usage/limits`. They answer
for the account, so use on another computer counts too, and Arboretum never
touches a credential. Rejected: a Claude Code status line script (changes
the user's settings, only fresh while a session runs), Codex's session files
(only this computer's use), calling the vendors' usage addresses (needs
their tokens). Claude's answer is text and OpenCode's address is marked
experimental: an unknown format shows "Could not be read" or the last
numbers dimmed, never an error dialog.

OpenCode's desktop client installs `/usr/bin/opencode` too and opens a
window whatever its arguments; the app must never start it, so the command
inside its package (`/usr/share/opencode/opencode-cli`) is used instead.

Read every 5 minutes and on coming back to the window, only while the window
is on screen. An agent that is not installed has no card; with none
installed the bar is hidden.

## D114 — Plan limits fold to one line (maintainer, 2026-12-22)

The maintainer wants to shrink the plan limit cards (D113) to a single line
at the bottom and open them again at will. A small arrow at the cards' lower
right does both; it stays in the same place, so a second click undoes the
first. The line shows each agent's icon and its percentages left, in the
cards' order (5 hours, week, month) and colours; which is which and the
reset times are in the tooltip. The choice is kept in ui.json, open by
default. Folding changes only the look: the limits are still read.

## D115 — The fold button takes no room from the plan limits (maintainer, 2026-12-22)

Beside the cards, the arrow of D114 took a column of its own and narrowed
every card. It now lies over the free right end of the last visible card's
title row; folded, over the right end of the line. The cards get the full
width. This replaces the arrow's place in D114: it no longer stays at the
same height, because the cards' lower edge is covered by the bars.

## D116 — Plan limits show what is used, not what is left (maintainer, 2026-12-22)

The maintainer wants the used share. The percentages, the bars and the
tooltips of D113 and D114 now count up: a bar fills as the plan is used.
Colours change at the same points as before: amber from 75% used, red from
90%.

## D117 — The folded plan limits are bars where they fit (maintainer, 2026-12-23)

The one line of D114 showed only percentages whatever the width. When the
folder side is wide enough for every agent's bars, each limit is now a bar
with its percentage written inside; otherwise the numbers alone, as before.
All agents switch together. The point is measured, not fixed: it depends on
how many limits the agents report and on the text size.

## D118 — The folded plan limits are grouped per agent (maintainer, 2026-12-23)

Icons and values in one even row were hard to tell apart. Each agent's icon
and values now share a small card of their own where only the numbers show.
Around the bars of D117 the maintainer tried the cards and did not like them:
the bars stand without one.

## D119 — Sessions opened by agents are tabs beside their opener (maintainer, 2026-12-26)

Agents open each other without a window (`codex exec`, `claude -p`,
`opencode run`) and the maintainer could not see what was asked or answered.
Every such session is now a tab in the project's group, right of the agent
that opened it, joined to it by a link drawing; a click shows the session in
the panel. A second session of the same opener gets a branch drawing, and a
session opened by an opened one stands after that one. The link is coloured
and breathes while the session works, and is dim once it has finished.

Who opened whom is known, not guessed (Claude's choice): each terminal has an
id in its environment (`ARBORETUM_TAB_ID`), inherited through nohup, and
each agent gives its commands its own session id. The session's folder says
nothing, being a scratch folder most of the time. Codex and OpenCode windows
may share one server whose environment is another tab's: then the tab of that
agent in the session's folder is taken. Two such tabs in one folder cannot be
told apart.

Nothing polls (D112): a change in the agents' own folders leads to three
looks at /proc (about 6 ms each) within some 8 seconds, only while a terminal
is open; a pidfd tells when a session ends. The live view does read its
session's record twice a second, but only from the click until it is closed.

While a session runs, the tab prints its record as it grows, because Codex
locks a running session and shows others a still picture. Once finished, the
tab opens the agent's own screen (`codex resume`, `claude --resume`,
`opencode --session`), where the conversation can go on; without the "ask
nothing" switches, as it may have been started read-only. Closing the tab
does not stop the agent, and the tab does not come back.

Not shown: Claude's own subagents (they run inside Claude, which shows them),
sessions running before their terminal was opened by this version, and any
session once the app has been restarted.

## D120 — Agents view: open agents by folder on the left (maintainer, 2026-12-26)

A toggle beside the star replaces the folder list with every open agent under
its folder; a click shows that agent's terminal at the right, opening the
panel if it is closed. Groups and order are those of the tab row (D109), and
a session opened by an agent stands indented under it with D119's link. The
address row, folder bar and star are about the open folder, so they go with
the folder list; the plan limits stay. The choice is kept in ui.json
(`agents_shown`).

A row says what the conversation is about, then the agent, its subfolder and
its state: Working (with a spinner), Waiting for you, or Finished. Subject and
state are read from the window title each agent sets, so nothing polls;
OpenCode's title has no state and none is shown (Claude's choice). Plain
terminals are not listed: they are not agents.

## D121 — setup.sh installs the missing packages itself (maintainer, 2026-12-26)

It stopped at a missing package and printed the `apt install` line to run. The
maintainer wants it to check the packages one by one, ask for the password and
install what is missing, then carry on. The list is the `.deb`'s Depends and
Recommends (a test keeps them equal). One root shell, so one password:
`pkexec` on a desktop, `sudo` without one. `apt-get --no-remove`, so nothing is
ever removed to make room; only a missing required package stops the setup.
This replaces unpacking downloaded typelibs into the app's folder, which only
existed to avoid root (Claude's choice).
