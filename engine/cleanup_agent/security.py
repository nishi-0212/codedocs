"""Access control and abuse limits for the HTTP API.

The engine sits behind the CodeDocs web app. When CLEANUP_ENGINE_TOKEN is set:

* normal calls must carry the shared secret in ``x-engine-token`` (added by the web app's
  server-side proxy, never sent to browsers)
* uploads come straight from the browser, because the web host caps request bodies. They carry
  a short-lived HMAC ticket in ``x-upload-ticket`` instead: ``<expiry>.<client id>.<signature>``

Without a token the API is open, which is meant for local development only.
"""
from __future__ import annotations

import hashlib
import hmac
import math
import threading
import time

TOKEN_HEADER = "x-engine-token"
TICKET_HEADER = "x-upload-ticket"
CLIENT_HEADER = "x-client-id"


def sign_ticket(secret: str, expires: int, client: str) -> str:
    sig = hmac.new(secret.encode(), f"upload:{expires}:{client}".encode(), hashlib.sha256).hexdigest()
    return f"{expires}.{client}.{sig}"


def verify_ticket(secret: str, ticket: str, now: float | None = None) -> str | None:
    """Return the client id the ticket was issued to, or None if it is invalid or expired."""
    parts = ticket.split(".")
    if len(parts) != 3 or not parts[0].isascii() or not parts[0].isdigit() or len(parts[0]) > 12:
        return None
    expires, client = int(parts[0]), parts[1]
    if not hmac.compare_digest(sign_ticket(secret, expires, client).encode(), ticket.encode()):
        return None
    return client if expires >= (time.time() if now is None else now) else None


def token_matches(secret: str, given: str | None) -> bool:
    return given is not None and hmac.compare_digest(secret.encode(), given.encode())


class RateLimiter:
    """In-memory token bucket per key. The engine runs as a single process, so this is global."""

    MAX_KEYS = 5000

    def __init__(self, per_minute: int) -> None:
        self.per_minute = max(1, per_minute)
        self._buckets: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str) -> int:
        """Take one token. Returns 0 if allowed, else the seconds to wait."""
        now = time.monotonic()
        rate = self.per_minute / 60
        with self._lock:
            tokens, updated = self._buckets.get(key, (float(self.per_minute), now))
            tokens = min(self.per_minute, tokens + (now - updated) * rate)
            wait = 0 if tokens >= 1 else max(1, math.ceil((1 - tokens) / rate))
            self._buckets[key] = (tokens if wait else tokens - 1, now)
            if len(self._buckets) > self.MAX_KEYS:
                # a bucket idle for a minute is full again, so dropping it changes nothing
                self._buckets = {k: v for k, v in self._buckets.items() if now - v[1] < 60}
        return wait
