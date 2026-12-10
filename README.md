# Arboretum

**Carry your folder tree of git repositories to any machine. Repos clone on demand.**

> **Status: early development.** The first release, 0.1.0, is out for
> Debian 13. The app is used daily by its maintainer; expect rough edges.
> Windows comes next, then macOS.

## The idea

Many developers keep their projects in a tidy folder tree, such as
`~/Projects/web/...`, `~/Projects/desktop/...`, on more than one computer.
Setting up a new computer means rebuilding that tree and cloning every
repository by hand.

Arboretum keeps that tree in a single small file:

1. On your current computer, Arboretum reads your existing folder tree and the
   git repositories in it, and saves the layout to a file such as
   `my-tree.arboretum`.
2. Take the file to another computer by any means you like: USB stick, email,
   cloud drive.
3. Install Arboretum there and open the file. The whole folder tree appears at
   once. Repository folders start empty.
4. Click **Get** on a project when you need it, and Arboretum clones it into
   its place. You can also get everything in a folder at once.
5. Arboretum keeps the repositories you choose in sync with their remotes.

The only thing you provide on the new computer is your login for the remote
server, starting with GitHub.

There is no online account, no Arboretum server, and no copy of your code
anywhere except your own remotes.

## Install (Debian 13)

1. Download `arboretum_0.1.0_all.deb` from the
   [latest release](https://github.com/timemrah/arboretum/releases/latest).
2. Open a terminal in the download folder and run:

   ```bash
   sudo apt install ./arboretum_0.1.0_all.deb
   ```

   apt also installs what Arboretum needs (GTK4, libadwaita, git).
3. Open **Arboretum** from the app menu.

Closing the window keeps Arboretum running with an icon in the top bar. That
icon needs GNOME's AppIndicator extension, which apt installs with the
package: log out and in once, then turn it on in the Extensions app.

To update, install the newer `.deb` the same way. To uninstall, run
`sudo apt remove arboretum`; your projects, tree and settings stay where
they are.

## What the app does today

- **A file manager for your projects folder.** Browse, create, rename, move
  and remove folders, with an address bar that shows where you are. Folders,
  repositories and plain project folders each have their own look.
- **Your GitHub repositories in a side panel.** Filter them by placed or not
  placed, tick a few, click a folder once and place them there. Each one gets
  an empty folder until you get it.
- **Sync levels, per folder or per repository**, inherited downward:
  - *Free*: Arboretum does nothing on its own. **Sync Now** still updates the
    repository once when you ask.
  - *Sync*: new commits are pulled and your commits are pushed.
  - *Sync (commit)*: like Sync, and your changes are committed automatically
    first.

  Each level can run automatically on a timer or only when you click.
- **Publish a folder to GitHub.** Turn a plain folder into a new repository
  on your account, private by default, in one step.
- **Progress you can follow.** Long work shows a bar with the current repo,
  what git is doing, size, speed and a percent.
- **Change the projects folder** at any time: carry your tree to the new
  folder, or start over from what the new folder holds.
- **English and Turkish** user interface, chosen by your system language.

## Your work is safe

- Arboretum never deletes your files. Anything you remove goes to the trash.
  Removing a repository from the tree leaves its folder where it is.
- It never discards local changes: no forced resets, no forced pushes. If your
  commits and the remote's conflict, the update is cancelled, nothing changes,
  and you are told.
- It pushes and commits only in the folders where you chose a level that
  allows it.
- Your credentials stay in your system keyring or come from the GitHub CLI.
  They are never written to the tree file.

## Platform

- **Now:** Debian 13 (trixie). A native GNOME app built with GTK4 and
  libadwaita, installed from a `.deb` package.
- **Next:** Windows, released beside the `.deb`.
- **Later:** macOS.

## Roadmap

| Step | What | Status |
|---|---|---|
| 0 | Design and project setup | done |
| 1 | Core engine: scan a tree, create a tree, get repos, tree file | done |
| 2 | GitHub login for private repositories | done |
| 3 | Desktop app | in progress, usable |
| 4 | `.deb` package and first release | done |
| W | Windows build | next |
| 5 | Automatic updates and notifications | started |
| 6 | Find GitHub repositories that are not in your tree yet | started |
| 7 | Git servers over SSH | planned |

Watch this repository or its
[Releases](https://github.com/timemrah/arboretum/releases) page to hear about
new versions.

## How it is built

Arboretum is written by Claude, Anthropic's AI, under the maintainer's
direction. The maintainer sets the goals and tests every version by using it.

Ideas and bug reports are welcome in
[Issues](https://github.com/timemrah/arboretum/issues).

## License

Free and open source under the [GNU General Public License v3.0 or later](LICENSE).
