# Status

Last update: 2026-12-05.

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

## Known gaps (carry into later milestones)
- Folder-level sync settings are not re-keyed when an import renames a folder
  (entry-level ones are). Dangling keys are harmless but may be inherited if
  a folder of the same name reappears.
- The scanner does not look inside repos, so nested independent repos are
  not discovered (submodules are handled by git).

- The repos list is fetched live on every call; M6 ("yeni" badge) needs a
  cached list of repos already seen.

## Next
1. M3: GTK4/Adw app on top of `workspace`: first-run root choice, file
   manager, repos panel (`Workspace.repos`), login screen (device flow:
   show the code, open the browser, poll in a thread with `cancelled`),
   levels and actions, import wizard, export.
