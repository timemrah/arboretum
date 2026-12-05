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
  tree store, CLI. 71 tests, all local. Dogfooded read-only on the real
  tree (26 repos) plus import into a scratch root and real clones from
  GitHub through the user's gh credential helper.

## Known gaps (carry into later milestones)
- Folder-level sync settings are not re-keyed when an import renames a folder
  (entry-level ones are). Dangling keys are harmless but may be inherited if
  a folder of the same name reappears.
- "repository not found" from GitHub can mean deleted/renamed repo or missing
  login; the clone error is shown as is. M2 (API access) can tell them apart
  and could offer the repo's new URL.
- The scanner does not look inside repos, so nested independent repos are
  not discovered (submodules are handled by git).

## Next
1. M2: GitHub login (D32) and repo listing for the panel. Start by walking
   the maintainer through registering the OAuth App; meanwhile build on the
   `gh` token path, which needs no registration.
2. M3: GTK4/Adw app on top of `workspace`.
