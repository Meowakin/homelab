"""The portal's login: one password, one user.

What protects it, and from what:

- The password is stored only as a bcrypt hash, which is slow to check on
  purpose, so a stolen hash is expensive to guess from.
- A lock: after LOCK_TRIES wrong passwords within LOCK_MINUTES, every login is
  refused until LOCK_MINUTES have passed, even one with the right password. It counts
  all devices together, because on a home network it's easy to get another
  address. A browser that is already logged in keeps working.
- The session cookie holds a random number that means nothing by itself. It is
  HttpOnly (the page's scripts can't read it), Secure (HTTPS only) and
  SameSite=Strict (the browser doesn't send it with requests started by another
  website).
- SameSite counts the homelab's other pages as the same site, so every request that isn't a plain
  GET must also say it came from the portal's own address (Origin). See main.py.

Sessions and the lock live in memory: restarting the portal logs everyone out.
"""

import hashlib
import secrets
import threading
import time

import bcrypt

# The __Host- prefix makes the browser refuse this cookie from any other name.
COOKIE = "__Host-portal"


class Login:
    def __init__(self, password_hash: str, lock_tries: int, lock_minutes: float, session_days: float):
        self._hash = password_hash.encode()
        self._tries = lock_tries
        self._lock_seconds = lock_minutes * 60
        self.session_seconds = int(session_days * 86400)
        self._mutex = threading.Lock()
        self._wrong: list[float] = []            # when each recent wrong try was
        self._sessions: dict[str, float] = {}    # hash of the cookie -> when it ends

    @staticmethod
    def _key(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    def try_password(self, password: str) -> tuple[str, str | None]:
        """Returns ("ok", cookie value), ("wrong", None) or ("locked", None)."""
        # One at a time, so many guesses at once can't slip past the count.
        with self._mutex:
            now = time.monotonic()
            self._wrong = [t for t in self._wrong if now - t < self._lock_seconds]
            if len(self._wrong) >= self._tries:
                return "locked", None
            try:
                right = bcrypt.checkpw(password.encode(), self._hash)
            except ValueError:   # bcrypt takes at most 72 bytes
                right = False
            if not right:
                self._wrong.append(now)
                return ("locked" if len(self._wrong) >= self._tries else "wrong"), None
            self._wrong.clear()
            self._sessions = {k: end for k, end in self._sessions.items() if end > now}
            token = secrets.token_urlsafe(32)
            self._sessions[self._key(token)] = now + self.session_seconds
            return "ok", token

    def logged_in(self, token: str | None) -> bool:
        if not token:
            return False
        with self._mutex:
            return self._sessions.get(self._key(token), 0) > time.monotonic()

    def log_out(self, token: str | None) -> None:
        if token:
            with self._mutex:
                self._sessions.pop(self._key(token), None)
