# Open questions

Each has Claude's recommendation. Ask the maintainer when the work reaches the
blocked milestone, one question at a time, short (they prefer 1-3 sentences and
a single question).

## Q5 — Which GitHub repos does the picker list? (blocks M2)
Own, org, collaborator, forks, archived. Rec: own + org; hide forks and
archived by default; toggles in settings.

## Q6 — How often levels are applied (blocks M5; asked 2026-12-05, R4)
Rec: every 15 min plus when the app starts; L3 auto-commit at the same tick.
Configurable.

## Q7 — Background mechanism (blocks M5; asked 2026-12-05, R4)
systemd user timer running the CLI + desktop notifications, or a resident app
with a tray icon. Rec: systemd user timer; works with the app closed.
Notifications only for things that need the user (conflict, failed push,
expired login), not for every successful sync.

## Q8 — Show other machines' unpushed/dirty work? (later)
Needs a shared channel: the synced-folder store (D27) or the hosted account
(D28) could carry per-machine summaries. Revisit after the first release.

## Q11 — Full or partial clone (M1, default suffices; asked 2026-12-05, R4)
Rec: full by default; per-entry `--filter=blob:none` option.

## Q16 — Submodules and nested repos (M1, default suffices; asked 2026-12-05, R4)
Rec: clone with `--recurse-submodules`; a repo nested inside another repo's
working tree is recorded with a warning.
