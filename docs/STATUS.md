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
| 2 | First run and moving to a new machine: export, import, root, repos already present | Q13, Q19 |
| 3 | GitHub login | Q10 |
| 4 | Keeping repos current: when, notifications, background (levels decided in R1) | Q6, Q7, Q11, Q16 |
| 5 | Changing the tree: add, move, remove, rename; carrying changes to other machines | Q9 |
| 6 | Repos on GitHub not placed in the tree yet | Q5 |
| 7 | Look and identity: icon, visual style | — |
| 8 | SSH servers (short, later milestone) | — |

Current: R2. Answered: D27 (synced-folder tree file), D28 (hosted account
later, structure ready). D29 (non-git folders). Asked: Q13 + Q19 together.

## Next
1. M1: core + gitops + scanner + tree file import/export + CLI, with tests on
   local bare repos. Needs no maintainer answers.
   Dev setup first: `.venv` with `--system-site-packages` + pytest (see local.md).
2. Before M2: ask Q10 (GitHub login; option (a) needs the maintainer to
   register an OAuth App).
