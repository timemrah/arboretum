# Status

Last update: 2026-12-08.

## Done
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
  (D37). Until the .deb exists, `tools/install-local.sh` installs a per-user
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
  `tools/install-local.sh` from the new checkout fixed it (do that whenever a
  checkout moves). Closing the window now hides it and the app runs on with a
  top bar icon (D50); start at login is a main-menu setting, off by default
  (D51). Checked on a private session bus: tray registers and its menu works
  (test), close hides, the icon reopens, Quit ends, `--background` builds the
  window hidden with the timer running. The icon itself needs the GNOME
  AppIndicator extension; installed and enabled on the home laptop, visible
  after the next login. Not yet seen by the maintainer.

## Known gaps (carry into later milestones)
- GUI shows core messages (OpError, engine results, risk warnings) in
  English; translate them where the GUI displays them.
- File manager: list view only (no grid), no copy, no drag and drop, no
  multi-select; folder exclusion editable only at first run; no PAT paste in
  the GUI (CLI has `login --with-token`); no settings window (interval).
- Folder-level sync settings are not re-keyed when an import renames a folder
  (entry-level ones are). Dangling keys are harmless but may be inherited if
  a folder of the same name reappears.
- Terminal panel: closing the window ends running shells without asking
  (no check for a running command); a rename re-opens the repo's shell fresh
  (the old one is closed by `prune`); no font size control.
- The scanner does not look inside repos, so nested independent repos are
  not discovered (submodules are handled by git).

- The repos list is fetched live on every call; M6 ("yeni" badge) needs a
  cached list of repos already seen.

## Next
1. The maintainer tries the app (local launcher) and the device-flow login;
   fix what they find. Newest to try: Sync Now at the top (D48), Terminal
   panel (D49). Pending answer: D41 (a) or (b).
2. Rest of M3 from the gaps above, then M4 (`.deb`; remove the local
   launcher with `tools/install-local.sh --remove` when the package is
   installed).
