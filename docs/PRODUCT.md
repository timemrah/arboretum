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
3. When the user says **"Getir"** (Fetch) for a repo or a folder, the app
   clones into the empty folders. Sync levels can make this automatic.
4. The app keeps repos current with their remotes as far as the user allows:
   nothing by itself (Serbest), or pull and push (Eşitle), optionally with
   automatic commits (Eşitle (commit)).
5. A tree already in use on a computer (folders + repos) can be taken as is.
6. The tree lives in one portable **tree file**. The user takes it to another
   computer by any means, installs the `.deb`, shows the file to the app, and
   the folder tree and every repo link are set up at once. The only thing the
   user supplies there is the login for the remote server.
7. First remote: GitHub. Later: git repos on any SSH server the user chooses.

No online account, no server of ours, no mirror of anyone's remote.

## Main window (R1: D21-D25)

- First run: choose the projects root folder.
- Then a full file manager over the root, like the desktop's: enter folders,
  see files, open a file, create, rename, move, delete. Double-clicking a
  text or source file opens an editable tab beside the terminals (D98).
  Recognized languages, including Markdown, get syntax highlighting that
  follows the light or dark theme (D101). Save with Ctrl+S or Save.
  Markdown tabs use the pencil and eye in the panel header to switch
  between Edit and Preview without saving or losing edits (D100). Preview
  shows tables, local images, task lists and highlighted code. Links jump
  to headings, open supported files in tabs or open web pages in the
  browser (D103). Images and videos open in read-only tabs (D99).
  Switching away pauses playback. Other files open in the default application.
  The user organizes the root their own way (WEB, DESKTOP, PYTHON ...).
- A side panel lists the user's GitHub repos. Select some, say "these belong
  in this folder": each gets an empty folder there. Nothing is downloaded yet.
- Download when wanted: one repo, or every repo in a folder at once. Only
  the user downloads; nothing downloads by itself (D54).
- Each folder (or repo) has one setting, its automatic sync: off, sync
  (pull and push own commits) or commit and sync. It runs by itself every
  15 minutes; inherited by everything inside (D54).
- "Sync Now" is separate and chosen each time: Çek (pull only), Gönder
  (push your commits only), Eşitle (pull and push), or Commitle ve Eşitle
  (commit with a message, then pull and push). It sits beside the automatic
  setting and works on the downloaded repos of the folder on screen;
  nothing ever downloads except Get (D48, D54, D71).
- In every folder the top of the window says whether all downloaded repos
  are in sync, or how many have something waiting. Click to see each
  repo with all its status badges. Click a card to open that repo (D107).
  The actions below apply to all downloaded repos as at the root. The
  top bar icon's menu offers the same three (D65).
- Arboretum looks at the remotes of downloaded repos every 15 minutes and
  shows what is waiting where it is seen: new commits on the remote,
  changes not committed, commits not pushed, on the repo, on every folder
  above it and inside it with the action that settles it (D60). Inside a
  repo the action and a short summary sit on the left of the folder bar.
  Selecting a downloaded repo also shows its pending action without opening
  it (D108). Auto Sync and Sync Now on the right still apply to the open
  folder where available (D105).
- A Terminal panel on the right (in the place of the repos panel) gives every
  folder its own terminals. Use + to add a numbered tab in the same folder
  (D97). Returning to a folder shows its last selected terminal. The others
  keep running (D49, D53). A folder without one offers
  Open Terminal instead of starting it, so passing through folders leaves
  no shells behind (D66). Under the terminal's title it shows the same
  badges as the folder's row in the list (D67). Files dragged onto it are
  typed in as their paths, as in GNOME Terminal (D68). With more than one
  terminal open, a row of tabs moves between them without walking the
  folders. Selecting a terminal keeps the current list and selection inside
  its folder or a subfolder. Elsewhere it selects the terminal's folder in
  its parent (D86, D104). A tab's × closes its terminal, asking first when a
  program still runs in it (D70).
- Favorites: any folder or repo can be starred from its menu; they sit
  in a Favorites section above the folder's lists, looking like the list's
  rows and the same in every folder, one click away, in the user's order
  (drag to reorder); the star beside the main menu slides the section open
  or shut, and the star in the address row stars the open folder (D78,
  D81). They travel with the tree to the
  other computers; one that is not on this computer shows dimmed (D77).
- Closing the window keeps Arboretum running: it keeps syncing, and an icon
  in the top bar opens it again; Quit ends it (D50). It can start by itself
  at login, in the background, if the user turns that on in the main menu
  (D51; off by default).
- A plain folder on this computer can become a new GitHub repo ("Publish to
  GitHub…" in its menu): the repo is created on the user's account, the
  folder's files are uploaded, and the folder is a repo of the tree from then
  on (D46).
- Those folders and repo placements are the tree. On other machines the same
  folders appear, repos as empty folders until downloaded.

## Concepts

| Term | Meaning |
|---|---|
| root | local folder holding the tree on one machine (e.g. `~/PROJECTS`) |
| entry | one repo: path relative to root + remote URL + options |
| tree | the list of entries and extra folders; the machine's active copy lives in its config |
| tree file | portable export of the tree, `<name>.arboretum`; no credentials, no machine state |
| placeholder | entry whose folder exists but is empty on this machine |
| sync level | how far Arboretum goes for a folder or repo: Serbest (L0), Eşitle (L2), Eşitle (commit) (L3); inherited downward |
| fetched | entry cloned on this machine |
| orphan | folder of an entry that is no longer in the tree; kept, flagged |
| remote host | server the entries point to (github.com now, SSH servers later) |

## Not the goal (for now)

- Not a full git client: no diff, merge or branch UI. Commits happen only
  through the automatic-commit level.
- Does not copy non-git files to other machines; there is no file sync.
