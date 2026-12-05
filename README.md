# Arboretum

**Carry your folder tree of git repositories to any machine. Repos clone on demand.**

> **Status: early development.** There is no release and nothing to install yet.
> This page follows the project as it grows.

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
4. Click **Fetch** on a project when you need it, and Arboretum clones it into
   its place. You can also fetch everything at once.
5. Arboretum helps keep fetched repositories up to date with their remotes.

The only thing you provide on the new computer is your login for the remote
server, starting with GitHub.

There is no online account, no Arboretum server, and no copy of your code
anywhere except your own remotes.

## Your work is safe

- Arboretum never deletes or overwrites your files.
- It never discards local changes: no forced resets, no automatic merges.
  Updates happen only when a repository is clean and can fast-forward.
- It never pushes your code.
- Your credentials stay in your system keyring. They are never written to the
  tree file.

## Platform

- **Now:** Debian 13 (trixie), installed from a `.deb` package. A native GNOME
  app built with GTK4 and libadwaita.
- **Later:** macOS and Windows.

## Roadmap

| Step | What | Status |
|---|---|---|
| 0 | Design and project setup | done |
| 1 | Core engine: scan a tree, create a tree, fetch repos, tree file | planned |
| 2 | GitHub login for private repositories | planned |
| 3 | Desktop app | planned |
| 4 | `.deb` package and first release | planned |
| 5 | Automatic updates and notifications | planned |
| 6 | Find GitHub repositories that are not in your tree yet | planned |
| 7 | Git servers over SSH | planned |

Step 4 is the first version you can install. Watch this repository or its
Releases page to hear about it.

## How it is built

Arboretum is written by Claude, Anthropic's AI, under the maintainer's
direction. The maintainer sets the goals and tests every version by using it.

Ideas and bug reports are welcome in
[Issues](https://github.com/timemrah/arboretum/issues).

## License

Free and open source under the [GNU General Public License v3.0 or later](LICENSE).
