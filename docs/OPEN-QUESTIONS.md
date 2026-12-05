# Open questions

Each has Claude's recommendation. Ask the maintainer when the work reaches the
blocked milestone, one question at a time, short (they prefer 1-3 sentences and
a single question).

## Q5 — Which GitHub repos does the picker list? (blocks M2)
Own, org, collaborator, forks, archived. Rec: own + org; hide forks and
archived by default; toggles in settings.

## Q6 — How often levels are applied (blocks M5)
Rec: every 15 min plus when the app starts; L3 auto-commit at the same tick.
Configurable.

## Q7 — Background mechanism (blocks M5)
systemd user timer running the CLI + desktop notifications, or a resident app
with a tray icon. Rec: systemd timer; works with the app closed.

## Q8 — Show other machines' unpushed/dirty work? (later)
Needs a shared channel: the synced-folder store (D27) or the hosted account
(D28) could carry per-machine summaries. Revisit after the first release.

## Q10 — GitHub login for users without `gh` (asked 2026-12-05, R3; blocks M2)
Options: (a) own GitHub OAuth App with device flow: app shows a code, user
approves in the browser, token goes to libsecret; needs the maintainer to
register the OAuth App once on github.com (web form; the client id is public
by design, device flow needs no secret). (b) User pastes a personal access
token. (c) Use `gh` when logged in. Rec: (a) as the main path, (c) used
silently when available, (b) as fallback. OAuth App over GitHub App: a
GitHub App gives finer per-repo permissions but makes every user install it
on their account and pick repos, an extra step for little gain here; the
`repo` scope is what push at L2/L3 needs anyway.

## Q11 — Full or partial clone (M1, default suffices)
Rec: full by default; per-entry `--filter=blob:none` option.

## Q16 — Submodules and nested repos (M1, default suffices)
Rec: clone with `--recurse-submodules`; a repo nested inside another repo's
working tree is recorded with a warning.
