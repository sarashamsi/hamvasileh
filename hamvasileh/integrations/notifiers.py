"""Notifier decorators: persist to the in-app inbox, fan out, filter."""
from typing import Callable, Iterable, List, Optional, Set

from ..clock import Clock
from ..domain.enums import NotificationKind
from ..domain.models import InboxEntry
from ..repositories.base import UnitOfWork
from .interfaces import Notifier


class InboxNotifier(Notifier):
    """Writes every notification to the ``inbox`` table and then forwards it to
    the wrapped channel (SMS / push). The inbox write uses its own short
    transaction because notifications are sent after the business commit."""

    def __init__(self, inner: Notifier, uow_factory: Callable[[], UnitOfWork],
                 clock: Clock) -> None:
        self.inner = inner
        self._uow_factory = uow_factory
        self._clock = clock

    def send(self, user_id: int, kind: NotificationKind, message: str) -> None:
        with self._uow_factory() as uow:
            uow.inbox.add(InboxEntry(user_id=user_id, kind=kind, message=message,
                                     created_at=self._clock.now()))
        self.inner.send(user_id, kind, message)


class FanoutNotifier(Notifier):
    """Send to several channels; one failing channel does not stop the others."""

    def __init__(self, channels: Iterable[Notifier]) -> None:
        self.channels: List[Notifier] = list(channels)
        self.errors: List[str] = []

    def send(self, user_id: int, kind: NotificationKind, message: str) -> None:
        for ch in self.channels:
            try:
                ch.send(user_id, kind, message)
            except Exception as exc:  # noqa: BLE001 - a channel must never break business flow
                self.errors.append(f"{type(ch).__name__}: {exc}")


class FilteringNotifier(Notifier):
    """Drop some kinds (e.g. users who muted reminders)."""

    def __init__(self, inner: Notifier, muted: Optional[Set[NotificationKind]] = None) -> None:
        self.inner = inner
        self.muted: Set[NotificationKind] = set(muted or ())

    def mute(self, kind: NotificationKind) -> None:
        self.muted.add(kind)

    def unmute(self, kind: NotificationKind) -> None:
        self.muted.discard(kind)

    def send(self, user_id: int, kind: NotificationKind, message: str) -> None:
        if kind not in self.muted:
            self.inner.send(user_id, kind, message)


class NullNotifier(Notifier):
    def send(self, user_id: int, kind: NotificationKind, message: str) -> None:
        return None
