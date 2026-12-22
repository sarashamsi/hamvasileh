"""Bearer-token sessions for the HTTP API.

The platform's ``login`` is still the mock described in the README (a real
deployment adds an SMS OTP step before :meth:`TokenStore.issue`). What this
module guarantees is that, once logged in, the acting ``user_id`` comes from
the session and never from the request body.
"""
import secrets
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from ..clock import Clock, SystemClock


@dataclass
class Session:
    token: str
    user_id: int
    created_at: datetime
    expires_at: datetime
    last_seen: datetime


class TokenStore:
    def __init__(self, clock: Optional[Clock] = None, ttl: timedelta = timedelta(days=7),
                 max_sessions_per_user: int = 5) -> None:
        self._clock = clock or SystemClock()
        self.ttl = ttl
        self.max_sessions_per_user = max_sessions_per_user
        self._sessions: Dict[str, Session] = {}
        self._lock = threading.Lock()

    def issue(self, user_id: int) -> Session:
        now = self._clock.now()
        token = secrets.token_urlsafe(32)
        session = Session(token, user_id, now, now + self.ttl, now)
        with self._lock:
            self._sessions[token] = session
            self._trim(user_id)
        return session

    def resolve(self, token: Optional[str]) -> Optional[Session]:
        """Valid session for ``token`` (sliding last_seen) or None."""
        if not token:
            return None
        now = self._clock.now()
        with self._lock:
            session = self._sessions.get(token)
            if session is None:
                return None
            if now >= session.expires_at:
                del self._sessions[token]
                return None
            session.last_seen = now
            return session

    def revoke(self, token: str) -> bool:
        with self._lock:
            return self._sessions.pop(token, None) is not None

    def revoke_user(self, user_id: int) -> int:
        """Log a user out everywhere (e.g. after suspension)."""
        with self._lock:
            tokens = [t for t, s in self._sessions.items() if s.user_id == user_id]
            for t in tokens:
                del self._sessions[t]
        return len(tokens)

    def sessions_of(self, user_id: int) -> List[Session]:
        with self._lock:
            return sorted((s for s in self._sessions.values() if s.user_id == user_id),
                          key=lambda s: s.created_at)

    def purge_expired(self) -> int:
        now = self._clock.now()
        with self._lock:
            dead = [t for t, s in self._sessions.items() if now >= s.expires_at]
            for t in dead:
                del self._sessions[t]
        return len(dead)

    def _trim(self, user_id: int) -> None:
        mine = sorted((s for s in self._sessions.values() if s.user_id == user_id),
                      key=lambda s: s.created_at)
        for old in mine[:-self.max_sessions_per_user]:
            self._sessions.pop(old.token, None)


def bearer_token(headers: Dict[str, str]) -> Optional[str]:
    value = headers.get("authorization", "")
    if value.lower().startswith("bearer "):
        return value[7:].strip() or None
    return None
