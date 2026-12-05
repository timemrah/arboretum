# Status

Last update: 2026-12-05.

## Done
- M0: public repo github.com/timemrah/arboretum (renamed from repo-agaci,
  made public same day), docs, GPL-3.0 license, public README (D19). No code.

## Design rounds with the maintainer (started 2026-12-05)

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
| 8 | SSH servers (short, later milestone) | Q22 |

Current: R8. Done: R1 (D21-D26), R2 (D27-D31), R3 (D32), R4 (D33-D34),
R5 (D35), R6 (D36), R7 (D37). Asked: Q22 (SSH servers).

## Next
1. M1: core + gitops + scanner + tree file import/export + CLI, with tests on
   local bare repos. Needs no maintainer answers.
   Dev setup first: `.venv` with `--system-site-packages` + pytest (see local.md).
2. At M2 start: walk the maintainer through registering the OAuth App (D32).
