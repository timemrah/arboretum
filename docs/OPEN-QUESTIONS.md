# Open questions

Each has Claude's recommendation. Ask the maintainer when the work reaches the
blocked milestone, one question at a time, short (they prefer 1-3 sentences and
a single question).

## Q4 — Where do newly discovered repos go? (blocks M6)
A repo exists on GitHub but not in the tree. Rec: "Yerleşmemiş" (Unplaced)
inbox in the UI; user picks the folder; a rule (e.g. `{owner}/{repo}`) only
suggests.

## Q5 — Which GitHub repos count? (blocks M6)
Own, org, collaborator, forks, archived. Rec: own + org; hide forks and
archived by default; toggles in settings.

## Q6 — Automatic update policy (blocks M5)
Rec: fetch every 15 min; fast-forward automatically when clean; otherwise
notify.

## Q7 — Background mechanism (blocks M5)
systemd user timer running the CLI + desktop notifications, or a resident app
with a tray icon. Rec: systemd timer; works with the app closed.

## Q8 — Show other machines' unpushed/dirty work? (later)
Needs a shared channel, which D14/D15 rule out for now. Revisit with Q18.

## Q10 — GitHub login for users without `gh` (blocks M2)
Options: (a) own GitHub OAuth App with device flow: app shows a code, user
approves in the browser, token goes to libsecret; needs the maintainer to
register the OAuth App once on github.com (web form; the client id is public
by design, device flow needs no secret). (b) User pastes a personal access
token. (c) Use `gh` when logged in. Rec: (a) as the main path, (c) used
silently when available, (b) as fallback.

## Q11 — Full or partial clone (M1, default suffices)
Rec: full by default; per-entry `--filter=blob:none` option.

## Q12 — Non-git folders in the tree (not blocking)
Folders holding no repo (a project not under git, an empty category). Rec:
create only ancestors of entries plus folders listed in `folders`; never touch
other content. Later: offer "GitHub'a yükle" for a project folder without git.

## Q13 — One root per machine? (M1, default suffices)
Rec: yes for v1; data model allows more.

## Q16 — Submodules and nested repos (M1, default suffices)
Rec: clone with `--recurse-submodules`; a repo nested inside another repo's
working tree is recorded with a warning.

## Q17 — Per-machine auto-fetch rules (not blocking)
E.g. one machine always fetches `WEB/*`. Rec: later, as a per-machine rule.

## Q18 — Automatic tree sharing without an account (later)
Let the user pick a location for the tree file inside a folder they already
sync (cloud drive, Syncthing). The app rewrites it on change and watches it
for changes from other machines. No service of ours involved. Rec: after the
first release, if the manual carry feels tedious.

## Q19 — Importing machine already has a repo at a different path (M1, default suffices)
Rec: recognize by normalized remote; offer "move into place" (clean only) or
"leave it and clone fresh"; never move without asking.
