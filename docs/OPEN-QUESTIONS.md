# Open questions

Each has Claude's recommendation. Ask the maintainer when the work reaches the
blocked milestone, one question at a time, short (they prefer 1-3 sentences and
a single question).

## Q8 — Show other machines' unpushed/dirty work? (later)
Needs a shared channel: the synced-folder store (D27) or the hosted account
(D28) could carry per-machine summaries. Revisit after the first release.

## Q22 — SSH servers as a source (asked 2026-12-05, R8; blocks M7)
Rec: the user adds a server by picking a host from `~/.ssh/config` (or typing
`user@host`) and a base folder on it. Arboretum lists the git repos under that
folder (`find <base> -name '*.git' -type d -prune` over ssh, BatchMode) in the
repos panel next to GitHub repos; placing, Getir and sync levels work the
same. Login is the user's ssh key and agent; the app never asks for a
password.
