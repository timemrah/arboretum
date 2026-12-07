"""GitHub: device-flow login and the REST calls the app needs (D32, D36)."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from arboretum import __version__

# Arboretum's OAuth App, registered by the maintainer. A client id is public
# by design; device flow needs no client secret, and the app has none.
CLIENT_ID = "Ov23liSLUZ0RcKRXiYR3"
SCOPES = "repo read:org"
API = "https://api.github.com"
LOGIN = "https://github.com/login"
TIMEOUT = 30

# (method, url, headers, body) -> (status, lower-cased headers, body)
Transport = Callable[[str, str, dict[str, str], bytes | None], tuple[int, dict[str, str], bytes]]


class GitHubError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class LoginRejected(GitHubError):
    """401: the token is wrong, expired or revoked."""


class NetworkError(GitHubError):
    pass


class LoginFailed(GitHubError):
    """Device flow ended without a token."""


def urllib_transport(method: str, url: str, headers: dict[str, str],
                     body: bytes | None) -> tuple[int, dict[str, str], bytes]:
    if not url.startswith("https://"):
        raise GitHubError(f"refusing a non-https URL: {url}")
    req = Request(url, data=body, method=method, headers=headers)
    try:
        with urlopen(req, timeout=TIMEOUT) as resp:
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
    except HTTPError as exc:
        return exc.code, {k.lower(): v for k, v in exc.headers.items()}, exc.read()
    except (URLError, OSError, HTTPException) as exc:     # HTTPException: a cut-off answer
        raise NetworkError(f"cannot reach GitHub: {getattr(exc, 'reason', exc)}") from exc


def _transport(t: Transport | None) -> Transport:
    return t or urllib_transport     # resolved per call so tests can replace it


def _ua() -> dict[str, str]:
    return {"User-Agent": f"Arboretum/{__version__}"}


def _json(body: bytes) -> dict | list:
    try:
        return json.loads(body.decode() or "null")
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GitHubError("GitHub sent an unreadable answer") from exc


# ---- device flow ---------------------------------------------------------

@dataclass(frozen=True)
class DeviceCode:
    device_code: str
    user_code: str
    verification_uri: str
    expires_in: int
    interval: int


def _post_form(url: str, fields: dict[str, str], transport: Transport | None) -> dict:
    headers = {**_ua(), "Accept": "application/json",
               "Content-Type": "application/x-www-form-urlencoded"}
    status, _, body = _transport(transport)("POST", url, headers, urlencode(fields).encode())
    data = _json(body)
    if not isinstance(data, dict):
        raise GitHubError(f"unexpected answer from GitHub ({status})", status)
    if status >= 400 and "error" not in data:
        raise GitHubError(f"GitHub refused the login request ({status})", status)
    return data


def start_device_flow(transport: Transport | None = None) -> DeviceCode:
    data = _post_form(f"{LOGIN}/device/code", {"client_id": CLIENT_ID, "scope": SCOPES}, transport)
    if "error" in data:
        raise LoginFailed(data.get("error_description") or data["error"])
    try:
        return DeviceCode(data["device_code"], data["user_code"], data["verification_uri"],
                          int(data["expires_in"]), int(data.get("interval", 5)))
    except (KeyError, TypeError, ValueError) as exc:
        raise GitHubError("GitHub sent an incomplete login code") from exc


def poll_device_flow(code: DeviceCode, transport: Transport | None = None,
                     sleep: Callable[[float], None] = time.sleep,
                     clock: Callable[[], float] = time.monotonic,
                     cancelled: Callable[[], bool] = lambda: False) -> str:
    """Wait until the user approves the code on github.com; return the token."""
    interval = max(code.interval, 1)
    deadline = clock() + code.expires_in
    fields = {"client_id": CLIENT_ID, "device_code": code.device_code,
              "grant_type": "urn:ietf:params:oauth:grant-type:device_code"}
    while True:
        sleep(interval)
        if cancelled():
            raise LoginFailed("login cancelled")
        if clock() > deadline:
            raise LoginFailed("the code expired; start the login again")
        data = _post_form(f"{LOGIN}/oauth/access_token", fields, transport)
        if data.get("access_token"):
            return data["access_token"]
        err = data.get("error")
        if err == "authorization_pending":
            continue
        if err == "slow_down":
            interval = int(data.get("interval") or interval + 5)
            continue
        if err == "expired_token":
            raise LoginFailed("the code expired; start the login again")
        if err == "access_denied":
            raise LoginFailed("the login was declined on GitHub")
        raise LoginFailed(data.get("error_description") or err or "GitHub sent no token")


# ---- REST ----------------------------------------------------------------

_REPOS_QUERY = """
query($after: String) {
  viewer {
    repositories(first: 100, after: $after, ownerAffiliations: [OWNER, ORGANIZATION_MEMBER]) {
      pageInfo { hasNextPage endCursor }
      nodes { nameWithOwner url isPrivate isFork isArchived description pushedAt
              defaultBranchRef { name } }
    }
  }
}
"""


@dataclass(frozen=True)
class RemoteRepo:
    full_name: str
    clone_url: str
    private: bool = False
    fork: bool = False
    archived: bool = False
    default_branch: str | None = None
    description: str = ""
    pushed_at: str | None = None

    @property
    def owner(self) -> str:
        return self.full_name.split("/", 1)[0]

    @property
    def name(self) -> str:
        return self.full_name.split("/", 1)[-1]

    @classmethod
    def from_graphql(cls, n: dict) -> RemoteRepo:
        branch = n.get("defaultBranchRef") or {}
        return cls(full_name=n["nameWithOwner"], clone_url=n["url"].rstrip("/") + ".git",
                   private=bool(n.get("isPrivate")), fork=bool(n.get("isFork")),
                   archived=bool(n.get("isArchived")), default_branch=branch.get("name"),
                   description=n.get("description") or "", pushed_at=n.get("pushedAt"))

    def to_json(self) -> dict:
        return asdict(self)

    @classmethod
    def from_json(cls, d: dict) -> RemoteRepo:
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})

    @classmethod
    def from_api(cls, d: dict) -> RemoteRepo:
        return cls(full_name=d["full_name"], clone_url=d["clone_url"],
                   private=bool(d.get("private")), fork=bool(d.get("fork")),
                   archived=bool(d.get("archived")), default_branch=d.get("default_branch"),
                   description=d.get("description") or "", pushed_at=d.get("pushed_at"))


@dataclass(frozen=True)
class User:
    login: str
    scopes: tuple[str, ...] | None     # None: token type that does not report scopes

    @property
    def can_read_private(self) -> bool:
        return self.scopes is None or "repo" in self.scopes


_NEXT = re.compile(r'<([^>]+)>;\s*rel="next"')


class Client:
    def __init__(self, token: str, transport: Transport | None = None):
        self._token = token
        self._transport = transport

    def __repr__(self) -> str:
        return "Client(<token>)"

    def _get(self, url: str) -> tuple[int, dict[str, str], dict | list | None]:
        return self._send("GET", url)

    def _send(self, method: str, url: str, payload: dict | None = None
              ) -> tuple[int, dict[str, str], dict | list | None]:
        if not url.startswith(API + "/"):
            raise GitHubError(f"refusing to send the login to {url}")
        headers = {**_ua(), "Accept": "application/vnd.github+json",
                   "X-GitHub-Api-Version": "2022-11-28", "Authorization": f"Bearer {self._token}"}
        body = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(payload).encode()
        status, h, raw = _transport(self._transport)(method, url, headers, body)
        if status == 401:
            raise LoginRejected("GitHub rejected the login (expired or revoked)", status)
        if status == 404 and method == "GET":
            return status, h, None
        if status >= 400:
            msg = ""
            data = _json(raw) if raw else None
            if isinstance(data, dict):
                msg = data.get("message", "")
                errors = data.get("errors") or []
                if any(isinstance(e, dict) and "already exists" in str(e.get("message", ""))
                       for e in errors):
                    msg = "a repository with this name already exists on this account"
            raise GitHubError(f"GitHub error {status}: {msg}".rstrip(": "), status)
        return status, h, _json(raw)

    def user(self) -> User:
        _, h, data = self._get(f"{API}/user")
        if not isinstance(data, dict) or "login" not in data:
            raise GitHubError("GitHub did not say who is logged in")
        raw = h.get("x-oauth-scopes")
        scopes = None if raw is None else tuple(s.strip() for s in raw.split(",") if s.strip())
        return User(data["login"], scopes)

    def repos(self) -> list[RemoteRepo]:
        """Repos the user owns or reaches through an organization (D36).
        GraphQL first: it sends only the fields used here, about a twentieth
        of REST's full repo objects (430 KB for 100 repos), which took over a
        minute on the maintainer's slow line (D57). REST stays as the
        fallback for a token or server GraphQL refuses."""
        try:
            found = self._repos_graphql()
        except (LoginRejected, NetworkError):
            raise
        except GitHubError:
            found = self._repos_rest()
        return sorted(found, key=lambda r: r.full_name.lower())

    def _repos_graphql(self) -> list[RemoteRepo]:
        out: list[RemoteRepo] = []
        seen: set[str] = set()
        after = None
        for _page in range(100):
            _, _, data = self._send("POST", f"{API}/graphql",
                                    {"query": _REPOS_QUERY, "variables": {"after": after}})
            if not isinstance(data, dict) or data.get("errors") or not data.get("data"):
                raise GitHubError("GitHub GraphQL did not answer the repo list")
            conn = data["data"]["viewer"]["repositories"]
            for n in conn.get("nodes") or []:
                if n and n.get("nameWithOwner") and n["nameWithOwner"] not in seen:
                    seen.add(n["nameWithOwner"])
                    out.append(RemoteRepo.from_graphql(n))
            info = conn.get("pageInfo") or {}
            if not info.get("hasNextPage"):
                return out
            after = info.get("endCursor")
        return out

    def _repos_rest(self) -> list[RemoteRepo]:
        url = f"{API}/user/repos?" + urlencode(
            {"per_page": 100, "affiliation": "owner,organization_member", "sort": "full_name"})
        out: list[RemoteRepo] = []
        seen: set[str] = set()
        while url:
            _, h, data = self._get(url)
            for d in data or []:
                if d.get("full_name") and d["full_name"] not in seen:
                    seen.add(d["full_name"])
                    out.append(RemoteRepo.from_api(d))
            m = _NEXT.search(h.get("link", ""))
            url = m.group(1) if m else ""
        return out

    def create_repo(self, name: str, private: bool = True, description: str = "") -> RemoteRepo:
        """A new, empty repo on the logged-in user's account (D46)."""
        _, _, data = self._send("POST", f"{API}/user/repos", {
            "name": name, "private": private, "description": description, "auto_init": False})
        if not isinstance(data, dict) or not data.get("clone_url"):
            raise GitHubError("GitHub did not return the new repository")
        return RemoteRepo.from_api(data)

    def repo(self, full_name: str) -> RemoteRepo | None:
        """None: no such repo, or this login cannot see it."""
        _, _, data = self._get(f"{API}/repos/{full_name}")
        return RemoteRepo.from_api(data) if isinstance(data, dict) else None
