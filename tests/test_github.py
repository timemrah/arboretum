"""GitHub login, credentials for git and the repos list (D32, D36).
GitHub is a fake transport; nothing here reaches the network."""

import io
import json
import subprocess
import sys

import pytest

from arboretum import auth, disk, engine, github, gitops
from arboretum.auth import Auth
from arboretum.auth import gh_token as real_gh_token  # bound before the fixture replaces it
from arboretum.cli import main
from arboretum.config import Config, State
from arboretum.tree import Tree
from arboretum.workspace import OpError, Workspace
from tests.conftest import git


def resp(status, data, headers=None):
    return status, {k.lower(): v for k, v in (headers or {}).items()}, json.dumps(data).encode()


def repo(full, **kw):
    return {"full_name": full, "clone_url": f"https://github.com/{full}.git", "private": False,
            "fork": False, "archived": False, "default_branch": "main", **kw}


class FakeHub:
    """Answers like api.github.com for one valid token."""

    def __init__(self, token="tok-good", repos=(), scopes="repo, read:org", graphql=False):
        self.token, self.repos, self.scopes, self.graphql = token, list(repos), scopes, graphql
        self.urls = []
        self.created = []           # bodies of POST /user/repos
        self.new_url = None         # name -> clone URL handed out for a created repo

    def __call__(self, method, url, headers, body):
        self.urls.append(url)
        if headers.get("Authorization") != f"Bearer {self.token}":
            return resp(401, {"message": "Bad credentials"})
        if method == "POST" and url == f"{github.API}/graphql":
            if not self.graphql:
                return resp(404, {"message": "Not Found"})
            after = json.loads(body)["variables"]["after"]
            start = int(after or 0)
            page = self.repos[start:start + 2]
            nodes = [{"nameWithOwner": r["full_name"], "url": r["clone_url"][:-4],
                      "isPrivate": r["private"], "isFork": r["fork"], "isArchived": r["archived"],
                      "description": None, "pushedAt": None,
                      "defaultBranchRef": {"name": r["default_branch"]}} for r in page]
            more = start + 2 < len(self.repos)
            return resp(200, {"data": {"viewer": {"repositories": {
                "nodes": nodes, "pageInfo": {"hasNextPage": more, "endCursor": str(start + 2)}}}}})
        if method == "POST" and url == f"{github.API}/user/repos":
            req = json.loads(body)
            if any(r["full_name"] == f"someone/{req['name']}" for r in self.repos):
                return resp(422, {"message": "Repository creation failed.",
                                  "errors": [{"message": "name already exists on this account"}]})
            self.created.append(req)
            new = repo(f"someone/{req['name']}", private=req["private"], clone_url=self.new_url(req["name"]))
            self.repos.append(new)
            return resp(201, new)
        if url == f"{github.API}/user":
            h = {"X-OAuth-Scopes": self.scopes} if self.scopes is not None else {}
            return resp(200, {"login": "someone"}, h)
        if url.startswith(f"{github.API}/user/repos"):
            second = url.endswith("?page=2")
            items = self.repos[2:] if second else self.repos[:2]
            more = not second and len(self.repos) > 2
            h = {"Link": f'<{github.API}/user/repos?page=2>; rel="next"'} if more else {}
            return resp(200, items, h)
        if url.startswith(f"{github.API}/repos/"):
            name = url[len(f"{github.API}/repos/"):]
            for r in self.repos:
                if r["full_name"].lower() == name.lower():
                    return resp(200, r)
        return resp(404, {"message": "Not Found"})


@pytest.fixture
def hub(monkeypatch):
    h = FakeHub(repos=[repo("someone/site"), repo("someone/fork", fork=True),
                       repo("someone/old", archived=True), repo("org/tool", private=True)])
    monkeypatch.setattr(github, "urllib_transport", h)
    return h


def ws_with(tmp_path, keyring, token=None, gh=None):
    if token:
        keyring.store(auth.GITHUB, token)
    root = tmp_path / "root"
    root.mkdir(exist_ok=True)
    return Workspace(Config(root=str(root)), Tree(), State(), auth_=Auth(keyring, gh=gh))


# ---- credentials reach git only through the environment -------------------

def test_git_uses_only_the_token_from_the_environment(tmp_path, isolated):
    marker = tmp_path / "other-helper-called"
    gitconfig = tmp_path / "gitconfig"
    for key in ("credential.helper", "credential.https://github.com.helper"):
        subprocess.run(["git", "config", "--file", str(gitconfig), "--add", key,
                        f"!f() {{ echo x >> {marker}; echo username=u; echo password=wrong; }}; f"],
                       check=True)
    env = gitops._env(auth.credential_env(auth.GITHUB, "tok-1"))
    out = subprocess.run(["git", "credential", "fill"], input="protocol=https\nhost=github.com\n\n",
                         env=env, capture_output=True, text=True, check=True).stdout
    assert "username=x-access-token" in out and "password=tok-1" in out
    assert not marker.exists()
    # "store" after a successful clone must not hand the token to anyone.
    subprocess.run(["git", "credential", "approve"], env=env, check=True, text=True,
                   input="protocol=https\nhost=github.com\nusername=x-access-token\npassword=tok-1\n\n")
    assert not marker.exists()


def test_git_env_only_for_github_over_https(keyring):
    a = Auth(keyring)
    assert a.git_env("https://github.com/o/r.git") == {}       # not logged in
    keyring.store(auth.GITHUB, "t")
    a = Auth(keyring)
    assert a.git_env("https://github.com/o/r.git")[auth.TOKEN_ENV] == "t"
    for other in ("git@github.com:o/r.git", "ssh://git@github.com/o/r", "https://gitlab.com/o/r",
                  "/srv/git/r.git", "http://github.com/o/r"):
        assert a.git_env(other) == {}


def test_existing_git_config_pairs_are_kept(monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    env = auth.credential_env(auth.GITHUB, "t")
    assert env["GIT_CONFIG_COUNT"] == "3"
    assert env["GIT_CONFIG_KEY_1"] == env["GIT_CONFIG_KEY_2"] == "credential.https://github.com.helper"
    assert env["GIT_CONFIG_VALUE_1"] == ""


def test_arboretum_login_wins_over_gh(keyring):
    a = Auth(keyring, gh=lambda host: "gh-tok")
    assert a.credential().source == "gh"
    a.save(auth.GITHUB, "own-tok")
    cred = a.credential()
    assert (cred.source, cred.token) == ("keyring", "own-tok")
    assert "own-tok" not in repr(cred)
    a.forget(auth.GITHUB)
    assert a.credential().source == "gh"


@pytest.mark.skipif(sys.platform == "win32", reason="the fake gh is a shell script")
def test_gh_token_comes_from_the_cli(tmp_path, monkeypatch):
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    gh = bin_ / "gh"
    gh.write_text('#!/bin/sh\n[ "$1 $2 $4" = "auth token github.com" ] && echo gh-secret\n')
    gh.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_))
    assert real_gh_token("github.com") == "gh-secret"
    gh.unlink()
    assert real_gh_token("github.com") is None


# ---- device flow ----------------------------------------------------------

def scripted(*answers):
    seq = list(answers)

    def transport(method, url, headers, body):
        assert method == "POST" and url.startswith(github.LOGIN)
        assert github.CLIENT_ID in body.decode()
        return resp(200, seq.pop(0))
    return transport


def test_device_flow_waits_and_slows_down():
    t = scripted({"device_code": "dc", "user_code": "ABCD-1234", "expires_in": 900, "interval": 5,
                  "verification_uri": "https://github.com/login/device"},
                 {"error": "authorization_pending"}, {"error": "slow_down", "interval": 10},
                 {"access_token": "tok"})
    code = github.start_device_flow(t)
    assert code.user_code == "ABCD-1234"
    waits = []
    assert github.poll_device_flow(code, t, sleep=waits.append, clock=lambda: 0) == "tok"
    assert waits == [5, 5, 10]


@pytest.mark.parametrize("answer, clock_end, msg", [
    ({"error": "access_denied"}, 0, "declined"),
    ({"error": "expired_token"}, 0, "expired"),
    ({"error": "authorization_pending"}, 1000, "expired"),
])
def test_device_flow_failures(answer, clock_end, msg):
    code = github.DeviceCode("dc", "U", "https://github.com/login/device", 900, 5)
    times = iter([0, clock_end, clock_end])
    with pytest.raises(github.LoginFailed, match=msg):
        github.poll_device_flow(code, scripted(answer), sleep=lambda s: None, clock=lambda: next(times))


# ---- REST -----------------------------------------------------------------

def test_repos_follow_pages(hub):
    # This hub has no GraphQL: the REST list is the fallback (D57).
    rest = github.Client("tok-good").repos()
    names = [r.full_name for r in rest]
    assert names == ["org/tool", "someone/fork", "someone/old", "someone/site"]
    assert hub.urls[0] == f"{github.API}/graphql" and len(hub.urls) == 3
    hub.graphql, hub.urls = True, []
    small = github.Client("tok-good").repos()
    assert small == rest                                      # same repos, same fields
    assert len(hub.urls) == 2 and all(u == f"{github.API}/graphql" for u in hub.urls)


def test_repo_list_is_cached_and_forgotten_on_logout(tmp_path, keyring, hub):
    ws = ws_with(tmp_path, keyring, "tok-good")
    assert ws.cached_repos() is None
    fresh = ws.repos()
    hub.repos.append(repo("someone/new"))
    cached = ws.cached_repos()                                # no network: the last list
    assert [r.repo.full_name for r in cached] == [r.repo.full_name for r in fresh]
    assert "someone/new" not in {r.repo.full_name for r in cached}
    ws.logout()
    assert ws.cached_repos() is None


def test_rejected_token_and_foreign_next_link(monkeypatch):
    with pytest.raises(github.LoginRejected):
        github.Client("bad", FakeHub()).user()
    sent = []

    def evil(method, url, headers, body):
        sent.append(url)
        return resp(200, [repo("a/b")], {"Link": '<https://evil.example/x>; rel="next"'})
    with pytest.raises(github.GitHubError, match="refusing"):
        github.Client("t", evil).repos()
    assert all(u.startswith(github.API) for u in sent)


def test_scopes():
    assert github.Client("tok-good", FakeHub()).user().can_read_private
    assert not github.Client("tok-good", FakeHub(scopes="read:org")).user().can_read_private
    assert github.Client("tok-good", FakeHub(scopes=None)).user().can_read_private  # fine-grained


# ---- workspace ------------------------------------------------------------

def test_repos_panel_marks_placed_and_hides_forks_and_archived(tmp_path, keyring, hub):
    ws = ws_with(tmp_path, keyring, "tok-good")
    ws.tree.place("WEB/site", "git@github.com:Someone/Site.git")
    ws.tree.place("OLD/old", "https://github.com/someone/old")
    rows = {r.repo.full_name: r.placed for r in ws.repos()}
    assert rows == {"someone/site": ["WEB/site"], "someone/old": ["OLD/old"], "org/tool": []}
    assert "someone/fork" in {r.repo.full_name for r in ws.repos(forks=True)}


def test_repos_needs_a_working_login(tmp_path, keyring, hub):
    with pytest.raises(OpError, match="not logged in"):
        ws_with(tmp_path, keyring).repos()
    with pytest.raises(OpError, match="no longer works"):
        ws_with(tmp_path, keyring, "revoked").repos()


def test_login_checks_token_before_saving(tmp_path, keyring, hub):
    ws = ws_with(tmp_path, keyring, gh=lambda host: "tok-good")
    with pytest.raises(OpError, match="rejected"):
        ws.login_with_token("nope")
    assert keyring.tokens == {}
    assert ws.login_with_token(" tok-good\n").login == "someone"
    assert keyring.tokens == {auth.GITHUB: "tok-good"}
    user, source = ws.whoami()
    assert (user.login, source) == ("someone", "keyring")
    assert ws.logout() == "gh" and keyring.tokens == {}


def test_get_and_sync_hand_the_token_to_git(tmp_path, keyring, monkeypatch):
    ws = ws_with(tmp_path, keyring, "tok-good")
    ws.tree.place("a", "https://github.com/o/a.git")
    ws.tree.place("b", str(tmp_path / "local.git"))
    seen = {}

    def fake_get(root, e, env=None, report=None, cancel=None):
        seen[e.path] = env
        return engine.Result(e.path, engine.OK)
    monkeypatch.setattr(engine, "get", fake_get)
    ws.get([])
    assert seen["a"][auth.TOKEN_ENV] == "tok-good" and seen["b"] == {}
    seen.clear()
    monkeypatch.setattr(engine, "sync_repo",
                        lambda root, e, mode, m, env=None, report=None, message=None, cancel=None:
                        fake_get(root, e, env))
    monkeypatch.setattr(disk, "probe", lambda root, e: disk.DiskState.FETCHED)
    ws.sync([])
    assert seen["a"][auth.TOKEN_ENV] == "tok-good"


def test_not_found_is_explained(tmp_path, keyring, hub, monkeypatch):
    ws = ws_with(tmp_path, keyring, "tok-good")
    ws.tree.place("gone", "https://github.com/someone/gone.git")
    ws.tree.place("site", "https://github.com/someone/site.git")
    monkeypatch.setattr(engine, "get", lambda root, e, env=None, report=None, cancel=None: engine.Result(
        e.path, engine.ERROR, "clone failed: fatal: repository 'x' not found"))
    by_path = {r.path: r for r in ws.get([])}
    assert "deleted, or this login cannot see it" in by_path["gone"].message
    assert by_path["gone"].needs_user
    assert by_path["site"].message.startswith("clone failed")


def test_cli_login_whoami_repos_logout(tmp_path, keyring, hub, monkeypatch, capsys):
    assert main(["whoami"]) == 3
    monkeypatch.setattr("sys.stdin", io.StringIO("tok-good\n"))
    assert main(["login", "--with-token"]) == 0
    assert main(["whoami"]) == 0
    assert main(["repos"]) == 0
    out = capsys.readouterr().out
    assert "as someone" in out and "someone (from keyring)" in out
    assert "org/tool [private]  not placed" in out and "someone/fork" not in out
    assert main(["logout"]) == 0 and keyring.tokens == {}


# ---- publishing a folder as a new GitHub repo (D46) ----------------------

def empty_bare(tmp_path, name):
    bare = tmp_path / "gh" / f"{name}.git"
    bare.parent.mkdir(parents=True, exist_ok=True)
    git("init", "--bare", "-q", str(bare))
    return bare


def test_publish_creates_repo_commits_and_pushes(tmp_path, keyring, hub):
    ws = ws_with(tmp_path, keyring, token="tok-good")
    root = ws.root
    ws.mkdir("VAULT")
    (root / "VAULT/sub").mkdir()
    (root / "VAULT/a.txt").write_text("a")
    (root / "VAULT/sub/b.txt").write_text("b")
    (root / "VAULT/.gitignore").write_text("*.log\n")
    (root / "VAULT/x.log").write_text("noise")
    bare = empty_bare(tmp_path, "vault")
    hub.new_url = lambda name: str(bare)
    plan = ws.publish_plan("VAULT")
    assert (plan.files, plan.has_git, plan.too_big) == (4, False, [])
    entry = ws.publish("VAULT", "vault", private=True)
    assert hub.created == [{"name": "vault", "private": True, "description": "", "auto_init": False}]
    assert entry.path == "VAULT" and "VAULT" in ws.tree.entries and "VAULT" not in ws.tree.folders
    files = git("ls-tree", "-r", "--name-only", "main", cwd=bare).split()
    assert sorted(files) == [".gitignore", "a.txt", "sub/b.txt"]          # .gitignore respected
    st = gitops.status(root / "VAULT")
    assert st.upstream == "origin/main" and st.ahead == 0


def test_publish_reports_its_steps(tmp_path, keyring, hub):
    from arboretum import progress
    ws = ws_with(tmp_path, keyring, token="tok-good")
    (ws.root / "notes").mkdir()
    (ws.root / "notes/a.txt").write_text("a" * 10000)
    bare = empty_bare(tmp_path, "notes")
    hub.new_url = lambda name: "file://" + str(bare)
    events = []
    ws.publish("notes", "notes", report=events.append)
    steps = [p.step for p in events]
    order = [progress.COUNT, progress.COMMIT, progress.CREATE, progress.PUSH]
    assert [s for s in dict.fromkeys(steps)] == order
    assert any(p.phase == "Writing objects" and p.percent == 100 for p in events)


def test_publish_pushes_existing_commits_without_committing_leftovers(tmp_path, keyring, hub):
    ws = ws_with(tmp_path, keyring, token="tok-good")
    root = ws.root
    (root / "tool").mkdir()
    git("init", "-q", str(root / "tool"))
    (root / "tool/done.txt").write_text("1")
    git("add", ".", cwd=root / "tool")
    git("commit", "-qm", "mine", cwd=root / "tool")
    (root / "tool/wip.txt").write_text("not yet")
    bare = empty_bare(tmp_path, "tool")
    hub.new_url = lambda name: str(bare)
    assert ws.publish_plan("tool").has_commits
    ws.publish("tool", "tool", private=False)
    assert git("ls-tree", "-r", "--name-only", "main", cwd=bare).split() == ["done.txt"]
    assert (root / "tool/wip.txt").exists()


def test_publish_refusals_change_nothing(tmp_path, keyring, hub, make_remote):
    ws = ws_with(tmp_path, keyring, token="tok-good")
    root = ws.root
    hub.new_url = lambda name: str(empty_bare(tmp_path, name))
    (root / "OTHER").mkdir()
    (root / "OTHER/f.txt").write_text("x")
    with pytest.raises(OpError, match="already exists"):
        ws.publish("OTHER", "site")                         # name taken on GitHub
    assert not (root / "OTHER/.git").exists()               # checked before touching the folder
    (root / "OTHER/inner").mkdir()
    git("init", "-q", str(root / "OTHER/inner"))
    assert ws.publish_plan("OTHER").nested == ["inner"]
    with pytest.raises(OpError, match="inner"):
        ws.publish("OTHER", "other")
    (root / "OTHER/inner/.git").rename(root / "OTHER/inner/not-git")
    (root / "IGNORED").mkdir()
    (root / "IGNORED/.gitignore").write_text("*\n")
    with pytest.raises(OpError, match="ignored"):
        ws.publish("IGNORED", "ignored")
    with pytest.raises(OpError, match="repository name"):
        ws.publish("OTHER", "bad name")
    (root / "EMPTY").mkdir()
    with pytest.raises(OpError, match="empty"):
        ws.publish("EMPTY", "empty")
    with open(root / "OTHER/huge.bin", "wb") as fh:
        fh.truncate(github_limit := 101 * 1024 * 1024)
    assert ws.publish_plan("OTHER").too_big == ["huge.bin"] and github_limit
    with pytest.raises(OpError, match="100 MB"):
        ws.publish("OTHER", "other")
    rem = make_remote("lib")
    ws.mkdir("WEB")
    ws.place(rem.url, "WEB", name="lib")
    with pytest.raises(OpError, match="holds 1 repo"):
        ws.publish_plan("WEB")
    with pytest.raises(OpError, match="already a repo"):
        ws.publish_plan("WEB/lib")
    assert hub.created == []
