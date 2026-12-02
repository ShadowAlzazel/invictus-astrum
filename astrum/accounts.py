"""Who may sign in, and who is signed in. The web process's alone: the simulation never knows a
user, only the side and level a request is made for (astrum/lobby.py says which).

The users are a document (data/users.toml): a name, its password's hash, and a role ("admin" may
edit the shared data from the map; none, look). A guest has no account: a session of its own, under
a name made for it, that may look and give nothing (config.toml [preview]). A
session is a random token in a cookie, kept in the web process's memory: the server started
again, everyone signs in again. Basic on purpose, for a local network:

    python -m astrum.accounts NAME PASSWORD      # a [[user]] entry for data/users.toml
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import sys
import threading
import tomllib
from pathlib import Path

ROUNDS = 100_000
COOKIE = "astrum_session"
GUESTS_MAX = 1000         # guests' sessions kept; past it, the oldest goes (that browser is a guest again on asking)


def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(8)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), ROUNDS).hex()
    return f"pbkdf2_sha256${ROUNDS}${salt}${digest}"


def matches(password: str, stored: str) -> bool:
    try:
        kind, rounds, salt, digest = stored.split("$")
    except ValueError:
        return False
    got = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(rounds)).hex()
    return kind == "pbkdf2_sha256" and hmac.compare_digest(got, digest)


def load_users(path: str | Path) -> dict[str, str]:
    """name -> its password's hash. Names are matched without case; shown as written."""
    path = Path(path)
    if not path.exists():
        return {}
    with path.open("rb") as f:
        doc = tomllib.load(f)
    return {u["name"]: u["password"] for u in doc.get("user", []) if u.get("name") and u.get("password")}


def load_roles(path: str | Path) -> dict[str, str]:
    """name -> its role, for the users that have one."""
    path = Path(path)
    if not path.exists():
        return {}
    with path.open("rb") as f:
        doc = tomllib.load(f)
    return {u["name"]: u["role"] for u in doc.get("user", []) if u.get("name") and u.get("role")}


class Accounts:
    def __init__(self, path: str | Path):
        self.path = path
        self._sessions: dict[str, str] = {}               # token -> user
        self._guests: dict[str, str] = {}                 # a guest's token -> name, oldest first
        self._guest_names: set[str] = set()
        self._lock = threading.Lock()

    def sign_in(self, name: str, password: str) -> tuple[str, str] | None:
        """(user as written, a new session's token), or None."""
        users = load_users(self.path)                     # (read each time: added users count at once)
        user = next((u for u in users if u.lower() == (name or "").strip().lower()), None)
        if user is None or not matches(password or "", users[user]):
            return None
        token = secrets.token_urlsafe(24)
        with self._lock:
            self._sessions[token] = user
        return user, token

    def guest(self) -> tuple[str, str]:
        """A guest's session: (its name, "guest-" and six hex digits, and its token)."""
        token, name = secrets.token_urlsafe(24), f"guest-{secrets.token_hex(3)}"
        with self._lock:
            self._guests[token] = name
            self._guest_names.add(name)
            while len(self._guests) > GUESTS_MAX:
                self._guest_names.discard(self._guests.pop(next(iter(self._guests))))
        return name, token

    def is_guest(self, user: str | None) -> bool:
        return user in self._guest_names

    def who(self, token: str | None) -> str | None:
        return self._sessions.get(token or "") or self._guests.get(token or "")

    def role(self, user: str | None) -> str | None:
        return load_roles(self.path).get(user) if user else None   # (read each time, as sign_in does)

    def sign_out(self, token: str | None) -> None:
        with self._lock:
            self._sessions.pop(token or "", None)
            self._guest_names.discard(self._guests.pop(token or "", None))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("python -m astrum.accounts NAME PASSWORD")
    print(f'[[user]]\nname = "{sys.argv[1]}"\npassword = "{hash_password(sys.argv[2])}"')
