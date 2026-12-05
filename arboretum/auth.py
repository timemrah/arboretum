"""Credentials per remote host (D32).

A token comes from the keyring (the user logged in through Arboretum) or from
the GitHub CLI. It reaches git only through the environment of the git child
process: never in argv, URLs, config files or logs.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import urlsplit

GITHUB = "github.com"
TOKEN_ENV = "ARBORETUM_GIT_TOKEN"
SCHEMA_NAME = "io.github.timemrah.Arboretum.Token"

# A credential helper defined inline. git appends the action ("get", "store",
# "erase") as $1; only "get" answers, so git never hands the token to any
# other store. GitHub ignores the user name when the password is a token.
_HELPER = ('!f() { test "$1" = get && printf "username=x-access-token\\npassword=%s\\n" '
           f'"${TOKEN_ENV}"; }}; f')


class AuthError(Exception):
    pass


class SecretStore(Protocol):
    def lookup(self, host: str) -> str | None: ...
    def store(self, host: str, token: str) -> None: ...
    def clear(self, host: str) -> None: ...


class KeyringStore:
    """libsecret (GNOME Keyring). gi is imported on first use so the core and
    its tests do not need it."""

    def __init__(self) -> None:
        self._secret = None
        self._schema = None

    def _lib(self):
        if self._secret is None:
            import gi
            gi.require_version("Secret", "1")
            from gi.repository import Secret
            self._secret = Secret
            self._schema = Secret.Schema.new(
                SCHEMA_NAME, Secret.SchemaFlags.NONE, {"host": Secret.SchemaAttributeType.STRING})
        return self._secret, self._schema

    def lookup(self, host: str) -> str | None:
        try:
            secret, schema = self._lib()
            return secret.password_lookup_sync(schema, {"host": host}, None) or None
        except Exception:   # no keyring, locked, no D-Bus: behave as "not logged in"
            return None

    def store(self, host: str, token: str) -> None:
        secret, schema = self._lib()
        try:
            ok = secret.password_store_sync(schema, {"host": host}, secret.COLLECTION_DEFAULT,
                                            f"Arboretum: {host}", token, None)
        except Exception as exc:
            raise AuthError(f"could not save the login in the keyring: {exc}") from exc
        if not ok:
            raise AuthError("could not save the login in the keyring")

    def clear(self, host: str) -> None:
        secret, schema = self._lib()
        try:
            secret.password_clear_sync(schema, {"host": host}, None)
        except Exception as exc:
            raise AuthError(f"could not remove the login from the keyring: {exc}") from exc


class MemoryStore:
    """For tests and for machines without a keyring."""

    def __init__(self) -> None:
        self.tokens: dict[str, str] = {}

    def lookup(self, host: str) -> str | None:
        return self.tokens.get(host)

    def store(self, host: str, token: str) -> None:
        self.tokens[host] = token

    def clear(self, host: str) -> None:
        self.tokens.pop(host, None)


def gh_token(host: str) -> str | None:
    """The token of a logged-in GitHub CLI, read from its stdout."""
    try:
        proc = subprocess.run(["gh", "auth", "token", "--hostname", host], stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return None
    token = proc.stdout.strip()
    return token if proc.returncode == 0 and token else None


@dataclass(frozen=True)
class Credential:
    host: str
    source: str                          # "keyring" or "gh"
    token: str = field(repr=False)


def https_host(remote: str) -> str | None:
    parts = urlsplit(remote)
    if parts.scheme.lower() != "https" or not parts.hostname:
        return None
    return parts.hostname.lower()


class Auth:
    """Which token to use per host. A login made in Arboretum wins over gh:
    it is the more deliberate choice."""

    def __init__(self, secrets: SecretStore | None = None,
                 gh: Callable[[str], str | None] | None = None):
        self._secrets = secrets
        self._gh = gh
        self._cache: dict[str, Credential | None] = {}

    @property
    def secrets(self) -> SecretStore:
        if self._secrets is None:
            self._secrets = KeyringStore()
        return self._secrets

    def credential(self, host: str = GITHUB) -> Credential | None:
        if host not in self._cache:
            cred = None
            token = self.secrets.lookup(host)
            if token:
                cred = Credential(host, "keyring", token)
            elif host == GITHUB:
                token = (self._gh or gh_token)(host)
                if token:
                    cred = Credential(host, "gh", token)
            self._cache[host] = cred
        return self._cache[host]

    def save(self, host: str, token: str) -> None:
        self.secrets.store(host, token)
        self._cache.pop(host, None)

    def forget(self, host: str) -> None:
        self.secrets.clear(host)
        self._cache.pop(host, None)

    def git_env(self, remote: str) -> dict[str, str]:
        """Extra environment for a git command that talks to *remote*. Empty
        when there is no token for its host, so the user's own credential
        helpers and ssh setup work as in their terminal."""
        host = https_host(remote)
        if host != GITHUB:
            return {}
        cred = self.credential(host)
        if cred is None:
            return {}
        return credential_env(host, cred.token)


def credential_env(host: str, token: str) -> dict[str, str]:
    """Replace every credential helper for https://<host> with one that reads
    the token from this environment. Appended after any GIT_CONFIG_* pairs the
    caller already has; command-line config is read last, so the empty value
    clears helpers from system, global and repo config."""
    try:
        n = int(os.environ.get("GIT_CONFIG_COUNT", "0"))
    except ValueError:
        n = 0
    key = f"credential.https://{host}.helper"
    return {
        "GIT_CONFIG_COUNT": str(n + 2),
        f"GIT_CONFIG_KEY_{n}": key, f"GIT_CONFIG_VALUE_{n}": "",
        f"GIT_CONFIG_KEY_{n + 1}": key, f"GIT_CONFIG_VALUE_{n + 1}": _HELPER,
        TOKEN_ENV: token,
    }
