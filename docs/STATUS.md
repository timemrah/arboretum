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
| 1 | Main screen and daily use: what the user sees, entry states, Getir | Q12 |
| 2 | First run and moving to a new machine: export, import, root, repos already present | Q12, Q13, Q19 |
| 3 | GitHub login | Q10 |
| 4 | Keeping repos current: when, how, notifications, background | Q6, Q7, Q11, Q16 |
| 5 | Changing the tree: add, move, remove, rename; carrying changes to other machines | Q9, Q17, Q18 |
| 6 | Repos on GitHub not placed in the tree yet | Q5 |
| 7 | Look and identity: icon, visual style | — |
| 8 | SSH servers (short, later milestone) | — |

Current: R1. Answered so far: D21 (file browser over root). Asked next: Q12
(what opening a repo folder does, what the browser shows).

## Next
1. M1: core + gitops + scanner + tree file import/export + CLI, with tests on
   local bare repos. Needs no maintainer answers.
   Dev setup first: `.venv` with `--system-site-packages` + pytest (see local.md).
2. Before M2: ask Q10 (GitHub login; option (a) needs the maintainer to
   register an OAuth App).
