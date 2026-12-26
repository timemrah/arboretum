# Arboretum — working agreement

Read first, in this order: `local.md` (this machine), `docs/STATUS.md` (where
work stopped). Then only the docs the task touches.

If `local.md` is missing, this is a machine the project has not seen: create it
from `docs/local.md.example` by probing the machine, before any other work.

Use `AGENTS.md` as the only project instruction file. Do not create a
`CLAUDE.md` in this repository. Keep shared skills in `.agents/skills/`.
Claude Code reads the same files through the `.claude/skills` symlink.

## Who does what

- The coding agent writes all code, tests, docs and commits. The maintainer never writes
  or reads code. They use the app and judge it by using it.
- Every document in this repo exists for coding agents, in any session on any machine.
  Nothing is written for human developers: no contributor guide. The only
  human-facing texts are for end users of the app: `README.md`, release notes,
  UI strings.
- `README.md` (English, for the public) changes only when the maintainer asks
  (D19). Do not update it on your own when a milestone completes.
- Never hand the maintainer a development step (install a dependency, run
  tests, edit a file). Do it. Ask the maintainer only for product decisions,
  passwords or approvals, and hands-on checks of the running app. For a check,
  say exactly what to click and what they should see.

## Public repository

The repo is public (github.com/timemrah/arboretum). Committed files hold
nothing private about the maintainer or their machines: no real repo lists,
hostnames, server names, personal paths. Use generic examples. Private facts go
to `local.md`, which is gitignored.

## Memory across machines

Development happens on more than one computer. Session memory does not travel;
the repository does.

- Start of session: `git pull --ff-only`. Another machine may have pushed.
- Anything a later session on another machine must know goes into a committed
  doc, in the same commit as the change it explains.
- `local.md` holds only facts about this machine: identity, paths, installed
  tools, auth state, quirks, local test data. Shared knowledge never goes there.
- End of a work unit: update `docs/STATUS.md`, then ask the maintainer before
  committing and pushing; never commit or push without their yes (maintainer,
  2026-12-08). Unpushed work is invisible to the other machines, so do ask.
- GitHub Releases: Claude may publish a release that is due on its own
  (maintainer, 2026-12-10), e.g. a draft the workflow made for a tag the
  maintainer agreed to. Which version ships when is still their decision.

| Doc | Holds |
|---|---|
| `docs/STATUS.md` | where work stopped, next step |
| `docs/PRODUCT.md` | what the app does, in the maintainer's terms; concepts |
| `docs/ARCHITECTURE.md` | design, data formats, rules, packaging, roadmap |
| `docs/DECISIONS.md` | decisions with rationale and who decided |
| `docs/OPEN-QUESTIONS.md` | unanswered product questions, each with a recommendation |

When the maintainer answers an open question: delete it from OPEN-QUESTIONS,
record the answer in DECISIONS, update ARCHITECTURE if it changes the design.

## Language

- Conversation with the maintainer: Turkish, always. Working on English files
  (README, docs, code) never switches the reply language.
- UI: English source strings through gettext, Turkish translation shipped; the
  system locale picks (D18). The maintainer sees Turkish.
- Everything else in the repo (code, comments, docs, commit messages, logs,
  CLI output): English (D7).

## Target and stack

- Target: Debian 13 (trixie) only, installed from a `.deb`. macOS and Windows
  come later; keep the core free of GTK and Linux-only calls where it costs
  nothing.
- Python 3.13 (Debian 13's), GTK4 + libadwaita through PyGObject, all from
  Debian packages. Standard library first; a runtime dependency must exist as a
  Debian 13 package and needs a DECISIONS entry. No pip at runtime.
- Git through the `git` CLI (subprocess). GitHub through its REST API. Secrets
  through libsecret (GNOME Keyring).
- Tests with pytest in `.venv` created with `--system-site-packages` so `gi`
  stays importable.

Names: app "Arboretum", binary `arboretum`, Debian package `arboretum`, app id
`io.github.timemrah.Arboretum`, tree file extension `.arboretum`.

## Commands

```bash
.venv/bin/pytest                  # full suite, ~2 s, no network, isolated git config
.venv/bin/ruff check .            # must be clean before committing
.venv/bin/python -m arboretum --help
python3 tools/i18n.py extract     # after changing GUI strings; then translate po/tr.po
python3 tools/i18n.py check       # must pass before committing GUI strings
python3 tools/i18n.py compile     # build/locale (gitignored), needed for Turkish from the repo
python3 tools/build-deb.py        # dist/arboretum_<v>_all.deb (D17)
tools/ci-debian.sh                # CI's full check in a clean debian:trixie; run in docker, see its header
./setup.sh                        # per-user launcher running a copy of the checkout (pre-.deb); --remove undoes
                                  # the maintainer's app runs that copy and they develop projects
                                  # inside it: NEVER run it, nor restart or close the app; they
                                  # update it themselves (maintainer, 2026-12-22)
```

Looking at the GUI without touching the user's screen: start
`gtk4-broadwayd :7` in the background once, then run
`GDK_BACKEND=broadway BROADWAY_DISPLAY=:7 XDG_CONFIG_HOME=<scratch>/config
XDG_STATE_HOME=<scratch>/state ARBORETUM_SNAPSHOT=<png> .venv/bin/python -m
arboretum.gui` and read the PNG (variables in ARCHITECTURE "GTK app").
Add `G_DEBUG=fatal-criticals` to turn GTK criticals into a SIGTRAP; to see the
Python line, run through a wrapper that calls
`faulthandler.register(signal.SIGTRAP, chain=True)` before `runpy.run_module("arboretum.gui")`.

Dogfooding the CLI: always with throwaway XDG dirs, so the maintainer's real
config is never touched before the app is installed:
`XDG_CONFIG_HOME=<scratch>/config XDG_STATE_HOME=<scratch>/state .venv/bin/python -m arboretum ...`.
Against the real project root only read-only commands (`init` on an existing
tree creates nothing, `status`, `export` to scratch) and always with the
off-limits folders from local.md passed as `--exclude`.

## Code map

| Module | Holds |
|---|---|
| `paths`, `remotes`, `tree`, `levels`, `syncrules` | pure core: path rules, URL keys, tree model + diff + 3-way merge, levels, next sync step |
| `gitops` | git CLI wrapper, status parser, credential scrubbing, `--progress` reading |
| `progress` | progress events of long work and git progress-line parsing (D47) |
| `auth` | token per host from keyring or gh; `git_env` hands it to git via env only (D40) |
| `github` | OAuth App client id, device flow, repo list via GraphQL (REST fallback), REST (`/user`, `/repos/x`, create repo) |
| `disk` | entry state on disk, create tree, apply changes; only ever rmdirs empty dirs |
| `scanner` | read an existing tree, adopt into the tree |
| `browse` | one folder's items for the file manager (disk merged with tree) |
| `engine` | clone (Getir) and sync loop per repo, parallel runner |
| `workspace` | everything the CLI and GUI do; the GUI must call this, not lower layers |
| `system` | everything that differs between Linux, Windows and macOS (D87, D88) |
| `quota` | how much of the Claude / Codex / OpenCode plan limits is used, asked through their own commands (D113) |
| `agents` | sessions agents opened in the background: who opened them, reading their records (D119) |
| `config` | XDG paths, Config/State, atomic JSON writes |
| `treestore` | TreeStore protocol, FileStore |
| `trash` | Gio trash; raises instead of deleting |
| `autostart` | XDG autostart entry for start at login (D51); removes only its own |
| `cli` | argparse front end; exit 0 ok, 1 error, 3 needs attention; no args opens the GUI (D42) |
| `gui/*` | GTK app; only shows `workspace`; see ARCHITECTURE "GTK app" |

## Conventions

- New behaviour comes with tests. Logic that can be free of I/O is kept free of
  it. Git behaviour is tested against throwaway local bare repos in a temp dir;
  tests never touch the network or the maintainer's real tree. An autouse
  fixture replaces the keyring, `gh` and the HTTP transport; GitHub is faked
  by a transport function (`tests/test_github.py` `FakeHub`).
- Comments explain why, not what.
- Commit messages explain the reasoning, not a file list.
- Before every commit: `git status` and confirm `local.md` is not staged.

## Non-negotiable product rules

These protect the user's work. A bug that violates one loses data.

- Nothing is deleted automatically. A delete the user asks for in the file
  manager goes to the trash. Lowering a sync level never removes a clone. An
  entry removed from the tree leaves its folder alone (orphan).
- Local work is never discarded: no `reset --hard`, `checkout -- .`, `clean`,
  `stash`, no force push. A rebase that hits a conflict is aborted; a repo is
  never left mid-rebase or mid-merge. Conflicts are reported, not resolved.
- Push and automatic commits happen only where the user set a level that
  allows them (D24, D25).
- Credentials never appear in the tree file, config files, logs, process
  arguments, or this repo. They live in libsecret or come from `gh`.
- Folders that `local.md` marks as off-limits are never read, scanned or
  listed, not even while dogfooding.
- Nothing outside the root is written, moved or trashed. Every path that
  touches disk goes through `disk.safe_path` (no symlinks followed) (D39).
