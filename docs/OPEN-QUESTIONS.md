# Open questions

Each has Claude's recommendation. Ask the maintainer when the work reaches the
blocked milestone, one question at a time, short (they prefer 1-3 sentences and
a single question).

## Q5 — Which GitHub repos does the picker list? (blocks M2)
Own, org, collaborator, forks, archived. Rec: own + org; hide forks and
archived by default; toggles in settings.

## Q8 — Show other machines' unpushed/dirty work? (later)
Needs a shared channel: the synced-folder store (D27) or the hosted account
(D28) could carry per-machine summaries. Revisit after the first release.

## Q9 — Moving, renaming, deleting; how other machines follow (asked 2026-12-05, R5)
Rec:
- Move/rename on one machine: other machines move placeholders and clean
  repos automatically; a repo with uncommitted changes asks first.
- Deleting a fetched repo folder asks: "remove from this machine only" (folder
  goes to trash, placeholder stays) or "remove from the tree" (all machines).
  Warn if it has unpushed commits or uncommitted changes. The remote repo on
  GitHub is never touched.
- Removed from the tree: other machines drop placeholders; fetched copies stay
  as orphans ("ağaçta değil").
