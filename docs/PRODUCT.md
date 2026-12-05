# Product

**Arboretum** — free, open source (GPL-3.0-or-later), public on GitHub.
Target: Debian 13, installed from a `.deb`. macOS and Windows later.

## Problem

People keep many git projects in a categorized folder tree, for example
`~/PROJECTS/<CATEGORY>/<project>`, on more than one computer. A new computer
means rebuilding the tree and cloning each repo by hand. Keeping repos current
means visiting each one.

## What the app does (maintainer's request, 2026-12-05)

1. A **tree** says which remote repo lives at which path in the folder tree.
2. On every computer where the app is installed, the whole folder tree is
   created automatically. Repo folders start **empty**.
3. When the user says **"Getir"** (Fetch) for a repo, the app clones it into its
   empty folder. Fetching everything at once is possible, but on demand is the
   main use.
4. The app helps keep fetched repos current with their remotes.
5. A tree already in use on a computer (folders + repos) can be taken as is.
6. The tree lives in one portable **tree file**. The user takes it to another
   computer by any means, installs the `.deb`, shows the file to the app, and
   the folder tree and every repo link are set up at once. The only thing the
   user supplies there is the login for the remote server.
7. First remote: GitHub. Later: git repos on any SSH server the user chooses.

No online account, no server of ours, no mirror of anyone's remote.

## Main window (R1, D21)

- First run: choose the projects root folder.
- Then a file browser over the root, like the desktop's file manager: walk
  into folders, create folders, name and rename them.
- In any folder: "clone a repo here", picking from the user's GitHub repos.
- Those folders and repo placements are the tree. On other machines the same
  folders appear, and the repos appear as empty folders until fetched.

## Concepts

| Term | Meaning |
|---|---|
| root | local folder holding the tree on one machine (e.g. `~/PROJECTS`) |
| entry | one repo: path relative to root + remote URL + options |
| tree | the list of entries and extra folders; the machine's active copy lives in its config |
| tree file | portable export of the tree, `<name>.arboretum`; no credentials, no machine state |
| placeholder | entry whose folder exists but is empty on this machine |
| fetched | entry cloned on this machine |
| orphan | folder of an entry that is no longer in the tree; kept, flagged |
| remote host | server the entries point to (github.com now, SSH servers later) |

## Not the goal (for now)

- Not a git client: no commit, diff, merge or branch UI.
- Not a backup tool.
- Does not manage non-git files inside the tree.
