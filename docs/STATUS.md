# Status

Last update: 2026-12-26.

## Done
- 2026-12-26: D121 `setup.sh` installs missing packages after one password
  dialog. Tested with fake `pkexec`, `dpkg-query` and `apt-get`; a real run
  installed the missing GtkSource and VTE packages.
- 2026-12-26: D120 agents view, open agents by folder on the left. Verified in
  broadway with stand-in agents (titles recorded from the real ones): both
  themes, 360 px, empty view, three levels, a click with the panel closed,
  back to the folders.
- 2026-12-26: D119 sessions opened by agents are tabs beside their opener.
  Verified in broadway with real `codex exec` and `opencode run` started from
  one terminal: both tabs and links, the live view, its end, Enter opening
  Codex's own screen. `claude -p` verified through `agents.scan` only.
  To be seen by the maintainer in daily use: the drawings, a chain of agents.
- 2026-12-23: D118 the folded plan limits are grouped per agent where only
  the numbers show, not around the bars. Verified in broadway with fake
  numbers: both themes, bars and numbers.
- 2026-12-23: D117 folded plan limits are bars with the percentage inside
  where they fit, else numbers alone. Verified in broadway with fake
  numbers: both themes, 400 to 1000 px, resizing across the switch both
  ways, no GTK criticals.
- 2026-12-22: D116 plan limits show the used share instead of what is left.
  Verified in broadway with fake numbers: 0 to 100%, open and folded.
- 2026-12-22: D115 the fold arrow lies on the last card's title row, so the
  cards use the full width. Verified in broadway with fake numbers: open and
  folded, wide and narrow, last agent not installed.
- 2026-12-22: D114 plan limits fold to one line and back.
  Verified in broadway with fake numbers: folding, unfolding, the choice
  kept after a restart, colours in both themes, the narrowest window (about 390 px with every
  limit shown), a failing agent.
- 2026-12-22: D113 plan limits of Claude, Codex and OpenCode as cards under
  the folder list. Verified in broadway with the real accounts (numbers
  match each tool's own) and with fake agents: light and dark, narrow left
  side, low and nearly empty bars, a failing and a signed-out agent.
- 2026-12-21: D112 agent icons from the starting button, /proc polling
  removed. The folded group's drop-down no longer closes by itself: the
  row waits while a popover from it is open. Verified in broadway: three
  status refreshes with the list open kept it open, the row caught up
  after it closed.
- 2026-12-21: D111 Open Together: offer rows linked to it by toggle lines,
  choice kept in ui.json for every project, also at the end of the +
  list. Verified in broadway: linking Terminal and unlinking Claude was
  saved, came back after a restart, and Open Together opened Terminal,
  Codex and OpenCode with the shell shown.
- 2026-12-21: The header + offers Terminal, Claude Code, Codex, OpenCode
  (D110). Verified in broadway: popover, Codex opens a second shell in
  the folder with `codex --yolo`.
- 2026-12-21: Fixed folding by double-click (the first click rebuilt the
  row, so the second press counted as a single click; presses are now
  matched by group). Close Group on right-click. No numbers on tabs,
  in the folded group's list or as a tab count. Verified in broadway with two separate
  presses 150 ms apart across a rebuild, the busy-terminal question and
  the group closing after it.
- 2026-12-21: D110 Claude Code, Codex and OpenCode buttons under Open
  Terminal. Verified in broadway: the shell starts in the folder, the
  command is typed once after the prompt, the tab takes the agent's icon;
  buttons in one column at 360 px.
- 2026-12-21: D109 panel tabs grouped by project, dragged to reorder,
  folded into one tab, and Claude Code / Codex / OpenCode
  icons on terminals running them. Verified in broadway with a scratch
  root: two root shells, a subfolder shell and a README in one repo group,
  a plain folder alone; fake `claude` and `opencode` processes detected;
  folded tab, its menu and picking a member; drag value and drop order.
  Then (maintainer): a group's tab no longer leaves its group and marks
  only its siblings; a dragged group or lone tab marks only whole groups
  and lone tabs. Checked by `_drop_plan` over every tab widget in GTK.
  Then (maintainer): folding by double-click on the group header, a
  drop-down arrow on the folded tab to pick its tab, double-click to
  unfold; right-click menu removed. Checked in broadway: fold, list with
  the shown tab marked, picking a tab, unfold.
- 2026-12-15: D108 selected repo actions. Verified switching between
  commit and push targets and clearing the action from a GTK list.
- 2026-12-15: D107 grouped the header overview by repo. Verified both
  themes, long paths, scrolling and opening the final card in a 33-repo list.
- 2026-12-15: Simplified Commit and Sync (D106). Verified the Turkish
  dialog, default message, blank input rejection and Enter in Xvfb.
- 2026-12-15: Addressed seven Windows CI test failures from build 49399150817.
  Use distinct fixture names on case-insensitive volumes, check the actual
  pre-save mode and compare directory entry names across MSYS2 separators.
  All seven pass on Debian. Confirm on Windows after the next push.
- 2026-12-15: D105 moved pending repo actions into the folder bar. Verified
  Turkish labels at 800 and 360 px in light and dark GTK themes.
- 2026-12-15: D104 removed Show Terminal from file headers. Verified in
  GTK that picking a terminal while browsing its subtree skips reveal
  and that switching from another folder still calls reveal.
- 2026-12-15: D103 WebKitGTK Markdown preview. Verified both themes,
  embedded SVG, Ctrl+S, heading navigation, local tab opening and external
  URL dispatch in Xvfb. Local setup stages matching Debian typelibs for
  WebKit and JavaScriptCore if only the libraries are installed.
- 2026-12-15: Markdown Edit and Preview use icon buttons in the panel header.
  Verified Turkish tooltips, switching and restoring Preview across tabs.
- 2026-12-15: Local setup reports fatal failures by stage in stderr and
  via a localized desktop alert when available. Verified dependency and
  translation failures plus successful scratch install and removal.
- 2026-12-15: Local setup can extract the matching GtkSource 5 typelib
  from Debian when only the shared library is installed. Reuses the local
  copy on subsequent installs. Verified highlighting and Markdown preview
  from the installed copy. Quit the running app to load a new installation.
- 2026-12-15: D101 source highlighting. Verified Python and Markdown in both
  Adwaita schemes, including theme changes while Preview was active.
- 2026-12-15: D100 Markdown Edit/Preview tabs. Verified unsaved draft
  rendering, tab switching and saving Markdown source from Preview in GTK.
- 2026-12-14: D99 image and video tabs. Verified PNG display, WebM playback,
  pause on tab change, broken image fallback and D98 editor in scratch GTK.
- 2026-12-14: D98 text editor tabs in the terminal panel. Verified in a
  scratch GTK session with a live terminal, two files, save, external
  modification conflict and quit confirmation.
- 2026-12-14: Multiple terminal tabs per folder (D97). Verified two VTE
  shells in a scratch root, switching, shell exit and independent close.
- 2026-12-14: Unified project instructions in `AGENTS.md` and set up a shared
  skill directory for coding agents. No project skills yet.
- M0: public repo github.com/timemrah/arboretum (renamed from repo-agaci,
  made public same day), docs, GPL-3.0 license, public README (D19). No code.

## Design rounds with the maintainer (2026-12-05, complete)

One topic per round, one question at a time. After each round: answers into
DECISIONS, design into ARCHITECTURE/PRODUCT, answered questions out of
OPEN-QUESTIONS.

| R | Topic | Open questions |
|---|---|---|
| 1 | Main screen and daily use: what the user sees, entry states, Getir | done |
| 2 | First run and moving to a new machine: export, import, root, repos already present | done |
| 3 | GitHub login | done |
| 4 | Keeping repos current: when, notifications, background (levels decided in R1) | done |
| 5 | Changing the tree: add, move, remove, rename; carrying changes to other machines | done |
| 6 | Repos on GitHub not placed in the tree yet | done |
| 7 | Look and identity: icon, visual style | done |
| 8 | SSH servers (short, later milestone) | done |

All eight rounds done on 2026-12-05 (D21-D38). Only Q8 remains open, for
after the first release.

- M1 (2026-12-05): pure core, gitops, disk, scanner, engine, workspace, file
  tree store, CLI. Dogfooded read-only on the real tree (26 repos) plus
  import into a scratch root and real clones from GitHub through the user's
  gh credential helper.
- Security pass (2026-12-05, D39): every disk path through `disk.safe_path`,
  root always chosen on the machine.
- M2 (2026-12-05): `auth` (keyring, gh, git credential env, D40) and
  `github` (device flow, REST). CLI `login [--with-token]`, `logout`,
  `whoami`, `repos [--forks] [--archived]`; get/sync/status --fetch hand the
  token to git; "not found" explained through the API. 98 tests, no network
  (autouse fixture fakes keyring, gh and HTTP). Dogfooded with the real
  account: keyring round trip, repo list with placed paths, a private clone
  with the user's gh helper overridden, two deleted repos explained. Device
  flow verified up to "authorization_pending" with the real client id; a
  full approval by the maintainer is still to do (fits the M3 login screen).

- M3 first slice (2026-12-05): `browse` plus `arboretum/gui` (welcome,
  first-run folder choice D41, file manager list, folder bar, row menus,
  repos panel with placing, sync settings, get/sync, rename, remove with
  D35 dialogs, import with relocation prompts, export, device-flow login,
  auto sync while open). Turkish translation complete. Checked with
  screenshots under broadway and a scripted smoke run (init with exclusion,
  place, get, rename, refused remove with uncommitted work). Icon drawn
  (D37). Until the .deb exists, `setup.sh` installs a per-user
  launcher that runs the checkout (app menu + `arboretum` in the terminal);
  run it on each new machine, `--remove` once the package is installed.
  First hands-on feedback (2026-12-06): the path in the header read as a
  window title and went unnoticed; it is now an address row of its own.
  Repos can be placed into a folder selected with one click (D43). Repos
  panel: placed repos tinted, filter All / Not Placed / Placed. Folder bar:
  sync level and trigger as drop-downs at its start (gear button gone; row
  menus keep the settings dialog). Levels cut to Serbest / Senkron /
  Senkron(commit), trigger disabled for Serbest (D44). Downloaded repos get
  a "Remove From Computer" button where Get was. The projects folder can be
  changed from the main menu, carrying the tree or starting over (D45).
  An empty tree folder that the user turns into a clone by hand is adopted
  as that repo on the next scan (it used to be reported as a conflict).
  A plain folder can be published as a new GitHub repo from its menu (D46);
  not yet tried against the real GitHub. Running tasks show a bottom bar
  with the task, its current step and a percent instead of the header
  spinner (D47). README revised at the maintainer's request (2026-12-06) to
  describe the app as it is; update it again only when asked (D19).
  Fixed (2026-12-06): on a machine with no root yet the window crashed while
  being built, before the first-run dialog (repos panel asked for the root
  name); found on the second machine.
  Second round of hands-on feedback (2026-12-08, home laptop, app installed
  through the local launcher): "Sync Now" no longer downloads, it syncs the
  downloaded repos only (D48); Terminal panel with one shell per repo in the
  right-hand side, sharing the place with the repos panel (D49), closing to the top bar icon (D50), Start at Login (D51). Checked with
  broadway screenshots (tr) and a scripted run: switching repos keeps each
  shell, entering a repo shows its shell, `exit` leaves "Open Again", a
  removed folder closes its shell, the two header toggles exclude each other.
  Not yet tried by the maintainer.
  Same day: the local launcher pointed at a checkout path that no longer
  existed on this machine, so the app did not open; re-running
  `setup.sh` from the new checkout fixed it (do that whenever a
  checkout moves). Closing the window now hides it and the app runs on with a
  top bar icon (D50); start at login is a main-menu setting, off by default
  (D51). Checked on a private session bus: tray registers and its menu works
  (test), close hides, the icon reopens, Quit ends, `--background` builds the
  window hidden with the timer running. The icon itself needs the GNOME
  AppIndicator extension; installed and enabled on the home laptop. The
  maintainer saw the icon in the top bar after logging in again (2026-12-08).
  Layout round (D52): folder bar fixed at the top, downloaded repos in their
  own list first, icon-only header buttons with a new repos icon, a draggable
  right-hand panel whose width is remembered. Checked with broadway
  screenshots (tr) and a scripted run (drag kept and saved to ui.json,
  selection moves between the two lists, window buttons shown once).
  Then: main menu at the far left, New Folder at the start of the folder
  bar, nothing selected at start; terminal for any folder with a green /
  yellow / red mark (D53). Checked with broadway screenshots of the three
  marks and a scripted start (no row selected). Content fills the window
  width (no 980 px clamp).
  Sync model rebuilt (D54): automatic sync is a single per-folder setting
  (no trigger), Sync Now a split button with Pull Only / Sync / Commit and
  Sync…, nothing downloads except Get, uncommitted edits no longer block a
  pull or push when git can do it safely. Stall watchdog and installed copy
  for the launcher (D55). Checked with tests (engine against local remotes:
  pull keeps edits, a pull touching an edited file changes nothing, pull
  mode never pushes, commit message used), broadway screenshots of the bar,
  the pull confirmation and the commit dialog.
  Stop button for running downloads and syncs (D56); checked in broadway:
  20 parallel clones stopped early (all placeholders clean) and midway (4
  fetched, 16 clean placeholders), no git process left behind.
  Repos panel: GraphQL list (20x less data) and cached list shown at once
  (D57); measured 5.7 s on the maintainer's slow line instead of over a
  minute. Then: Sync Now a plain drop-down, actions at the right edge of
  the bar; sync setting shown as ⇅ Varsayılan / Kapalı / Açık / Açık
  (commit), no Varsayılan at the root (D58).
  Repo marks in the list (D59). Remotes watched: fetch every 15 min and on
  demand, pills on repo rows, counts on folder rows, banner inside a repo,
  notification for new commits while hidden (D60). Checked in broadway with
  a repo that was behind, ahead and dirty at once, and a scripted menu check
  and timer run.
  Marks and badges unified (D61): red / yellow / blue / green repo mark in
  list, address row and terminal header, "Uzak +N" badge, subtitles turned
  into badges that wrap, beside the name; Get and Remove From Computer only in the
  row menu (D62).
  Zamanlama… in the main menu: remote check and automatic sync each with
  its own interval, 15 minutes by default (D63).
  Whole-tree overview in the header, from any folder (D65): mark + counts,
  a popover listing waiting repos and syncing all downloaded repos in the
  mode picked; tray menu got the three modes. Terminal starts only on Open
  Terminal (D66). Checked with broadway screenshots (tr) of a scratch tree
  with a repo behind, one ahead, one dirty, then all synced, and a scripted
  terminal run (offer, open, switch keeps the shell, other folders only
  offer). Terminal header shows the row's badges beside its mark (D67), checked in
  broadway for a dirty repo, a folder and a repo not downloaded.
  Files dropped on the terminal type their quoted paths (D68); checked by
  a scripted drop into a real bash in broadway. The maintainer tried all
  four on the work computer: working.
  Banner inside a repo in the row badge's colour (yellow changes, blue
  commits waiting), its action button green (D69); broadway screenshots.
  Terminal tabs, go-to-folder button, close with a check for a running
  program (D70). Closing a terminal used to leave its shell running unseen
  (also on prune); shells are now hung up. Checked by a scripted run in
  broadway (tab switch keeps the left side, go-to-folder, idle close, busy
  close asks, both shells and a running `sleep` gone) and a screenshot.
  Sync Now has four modes, Çek / Gönder / Eşitle / Commitle ve Eşitle, a
  new push-only mode in the core (D71); the button has its own icon and
  sits beside the automatic setting. Checked with engine tests (push only
  pushes; behind or diverged changes nothing), a CLI run in scratch, and
  broadway screenshots of the bar, its list, the header popover and banner.
  Not yet tried by the maintainer.
  2026-12-10: the terminal's go-to-folder button moved from beside the
  window buttons to just left of the folder name in the header (D70).
  Scheduled remote check and automatic sync no longer open the bottom bar;
  it opens only if the user starts something meanwhile. A finished task no
  longer moves the terminal off the tab the user picked (D72). Checked by a
  scripted broadway run (two shells, pick a tab, background check: tab
  kept, bar hidden).
  The address row has an Open in Files button at its right end.
  The main menu no longer lists Refresh, Check Remotes Now, Open in Files (D73).
  The automatic sync and Sync Now icons swapped (D74).
  The automatic sync button reads "Oto Senk.", green while on; its list
  checks the chosen setting (D75). The check follows the drop-down's chosen
  item, not the list row under the pointer (GTK selects rows on hover); the
  chosen row has a green check and bold name, hover stays grey.
  New Folder moved to the address row, left of Open in Files (D76).
  Favorites (D77): star button beside the main menu with a list (go, unstar,
  drag to reorder, star the open folder), star and menu item on rows, kept in
  the tree file and merged on import, follow moves, `arboretum fav` in the
  CLI. Checked with tests, broadway screenshots (tr) and a scripted run
  (reorder, go from the list, star / unstar, rename keeps the star). Drag
  reorder tried only through its handler; not yet tried by the maintainer.
  Favorites strip (D78): the drop-down became a strip of chips above the
  address row, the header star toggles it, the open folder is starred from
  the address row; address row restyled (accent tint and frame). Checked
  with broadway screenshots and the suite; chip drag and right-click not
  yet tried by hand.
  UI pass (D79): one green action colour whatever the system accent, colour
  only for repo states, neutral address row (framed field), one badge
  style, 12 px insets and a 6 / 12 px rhythm, overview popover as a menu,
  terminal header like a list row. Checked with broadway screenshots in dark
  with a red system accent (the maintainer's setting) and in light: main
  list, inside a repo with the banner, repos panel, terminal panel with
  tabs, task bar, overview popover, dialogs, welcome page. Not yet seen by
  the maintainer.
  Address row 34 → 44 px, slightly larger text (maintainer: "too thin");
  broadway screenshot.
  Get All out of the folder bar into the main menu as "Get All Here" (D80);
  broadway screenshot of the menu. Folder bar's Oto Senk. and Sync Now at
  the right edge; Sync Now is "Şimdi Senk." in Turkish (D80). Not yet seen
  by the maintainer.
  Fixed: the address row's mark of a repo not downloaded turned from red to
  green once git status was read (it was recoloured as if downloaded);
  broadway screenshots of a placeholder and a downloaded repo.
  Favorites: the chip strip above the address row is replaced by a
  Favorites section of list-style rows above the folder's lists, sliding
  open and shut with the header star (D81); broadway screenshots (shown,
  inside a favorite, hidden).
  Folder bar 6 px from the address row and from the list (was 12, D82).
  Fixed: opening the favorites with the star rebuilt their rows without the
  git status already read (repos lost colour and badges until a refresh).
  Favorites section's list tinted navy, then made deeper at the
  maintainer's word, then a muted dark navy in the dark style (D83);
  checked light and dark.
  Address row without its frame, the background alone (D84).
  Address row's open folder no longer bold, padded like the crumb buttons,
  so names do not shift on going deeper (D84); measured in screenshots.
  List sections 30 px apart, was 18 (D85).
  A terminal tab selects its folder on the left: parent folder opened, row
  selected and scrolled into view, panel stays on the tab (D86). Checked by
  a scripted broadway run (three shells, tabs in two folders and one far
  down a 30-folder list, a refresh after) and a test. The terminal header's
  "Bu klasörü solda göster" button removed (D86). The maintainer tried both
  on the work computer (2026-12-10): working. Not yet installed with
  setup.sh: installs now wait for the maintainer to ask.

- M4 started (2026-12-10). D87: Windows comes right after the first
  release, unsigned, and every release carries the `.deb` and the Windows
  installer; macOS after Windows. `tools/build-deb.py` builds the `.deb`
  (desktop file now opens `.arboretum` files, MIME type, metainfo, man page
  from argparse). `tools/ci-debian.sh` + `.github/workflows/build.yml`:
  suite, lintian, install and start in a clean debian:trixie; a `v*` tag
  makes a draft release. Checked: the package unpacked in scratch starts
  the GUI in Turkish under broadway; the CI script passed in docker
  (lintian clean once the man page was added). Not yet installed on a
  maintainer machine (the maintainer declined for now, 2026-12-10).
  Pushed; the workflow passed on GitHub. README got an install section at
  the maintainer's word. Tag v0.1.0 pushed: the workflow made a draft
  release with `arboretum_0.1.0_all.deb`; Claude wrote its notes. Version
  bumped to 0.2.0.dev0.

- W started (2026-12-10; the friends use Windows 10 and 11). Platform layer
  `arboretum/system.py` and the Windows pieces of auth, trash, autostart,
  disk safety, root checks, git children, GUI tray and single instance
  (D88). Windows CI job green (MSYS2 Python 3.14, GTK 4.24, libadwaita
  1.10, Git for Windows 2.56): 202 passed, including the real Credential
  Manager, Recycle Bin, Run key and junction tests. The first run found a
  real bug: a stopped clone left git's half clone in the placeholder; it
  now goes to the trash (D88). The GUI has never been started on Windows.
  Installer (D89) built by CI: Arboretum-<v>-Setup.exe, 37 MB. The smoke
  job installs it silently, starts the installed app (welcome page in
  English, in Turkish, Turkish with the "git missing" dialog, the runner's
  default English), uninstalls and checks nothing is left: all green, and
  the screenshots look as on Linux in the light style. Only the welcome
  page has been seen on Windows; the file manager, GitHub login, Get and
  sync have not run there outside the test suite. Not done: handing a tree
  file to the already running app; a console CLI on Windows.

- 2026-12-11: a tree folder that holds only tree folders (no repos) and is
  turned into a clone by hand is now adopted as that repo on rescan (F5);
  the folders below it leave the tree, as they are the repo's own folders.
  It used to be reported as a conflict, which the GUI's F5 shows nowhere, so
  the folder never became a repo (maintainer's report: a site repo made with
  the folder's Docs / Project subfolders already in the tree). Other
  machines rmdir the empty subfolders and get a placeholder. Checked with a
  test and a scan of a copy of the real tree in scratch. Installed for the
  maintainer (local launcher); not yet tried by them. F5 still says nothing about conflicts or duplicates.
- 2026-12-11: copying from Claude Code in the terminal panel reached no
  other app: VTE ignores OSC 52 and wl-clipboard was missing. Installed
  wl-clipboard on the work computer (maintainer confirmed it works); the
  .deb recommends it (D91). Other machines: the .deb pulls it in; with the
  local launcher, install it once if `wl-copy` is missing (setup.sh
  says so; ask the maintainer for the password, sudo in a separate window).
- 2026-12-14: header overview popover is one plain list (D92): Check Remotes
  first, an icon per action, no title or separators. Checked with a
  broadway screenshot; not yet tried by the maintainer.
- 2026-12-14: a branch not pushed yet shows a blue "henüz GitHub'da yok"
  instead of the red "uzak dal yok", and no longer counts as a problem
  (D94). Not yet tried by the maintainer.
- 2026-12-14: "needs a look" goes away once the repo is fixed, also outside
  the app; it used to wait for the next sync (D95). Not yet tried by the
  maintainer.
- 2026-12-14: the Turkish UI says "Eşitle" everywhere, no more "senkron" /
  "Senk." (D96). Not yet seen by the maintainer.

## Known gaps (carry into later milestones)
- A branch whose remote counterpart was deleted (merged and removed on
  GitHub) reads as "up to date": git still names the upstream but gives no
  ahead/behind counts, and `parse_status` takes that as 0/0, so commits
  that are only here do not show.
- A freeze during a 67-repo GitHub download (2026-12-08) is unexplained;
  hang.log (D55) should show it if it happens again.
- GUI shows core messages (OpError, engine results, risk warnings) in
  English; translate them where the GUI displays them.
- File manager: list view only (no grid), no copy, no drag and drop, no
  multi-select; folder exclusion editable only at first run; no PAT paste in
  the GUI (CLI has `login --with-token`); no settings window (intervals are in Zamanlama…, D63).
- Folder-level sync settings are not re-keyed when an import renames a folder
  (entry-level ones are). Dangling keys are harmless but may be inherited if
  a folder of the same name reappears.
- Terminal panel: closing the window ends running shells without asking
  (no check for a running command); a rename re-opens the repo's shell fresh
  (the old one is closed by `prune`); no font size control.
- The scanner does not look inside repos, so nested independent repos are
  not discovered (submodules are handled by git).
- Terminal panel: OSC 52 (clipboard from programs) is ignored by VTE; a
  program that has no wl-copy / xclip / xsel cannot copy to the system
  clipboard (D91).

- The repos list is cached (D57); M6 ("yeni" badge) can compare against it.

## Next
1. The maintainer tries the app (local launcher) and the device-flow login;
   fix what they find. Tried and liked (2026-12-08): terminal panel, tray
   icon, repos panel speed. Still to try: Commit and Sync…, Stop on a long
   download, automatic sync on a folder in the new model (D54). Tried and
   working (2026-12-08): header overview and its "all repos" sync (D65),
   Open Terminal (D66), badges in the terminal (D67), dropping a file or
   image on the terminal (D68). Still to try: terminal tabs (D70), the four Sync Now modes (D71). Pending
   answer: D41 (a) or (b).
2. Next session (work computer): D64, watch downloaded repos so local
   changes show at once; warning when the inotify limit runs out.
3. M4 done: v0.1.0 published on GitHub Releases (2026-12-10, by Claude at
   the maintainer's word). Installing the `.deb` on a maintainer machine
   (local launcher removed first with `setup.sh --remove`)
   is still untried; offer it again when they have time.
4. W (D87): first Windows report fixed in D90 (terminal button, crumbs).
   Hands-on on a Windows 11 VM on the work computer (local.md), 2026-12-10:
   folder picker (native, Turkish), first-run folder choice, main list,
   crumbs inside folders and on a long Turkish path, terminal button
   (Windows Terminal in the repo), New Folder, a folder with a file to the
   Recycle Bin (seen in the user's bin), GitHub login without network
   (clear error, partly English). Not tried there: anything needing GitHub
   (the VM cannot reach it). A friend tries the installer on Windows 10 and 11 (steps
   given to the maintainer on 2026-12-10); fix what they find; then the
   release carrying both the .deb and the installer.
