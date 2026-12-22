"""Per-user notification preferences (mute reminders, marketing, ...).

Muting affects only the external channel (SMS / push): every notification is
still kept in the in-app inbox. Security- and money-critical kinds can never
be muted.
"""
from typing import Callable, Iterable, List

from ..domain.enums import NotificationKind
from ..domain.models import NotificationPreference
from ..exceptions import ValidationError
from ..integrations.interfaces import Notifier
from ..repositories.base import UnitOfWork
from .common import get_user
from .context import BaseService

MANDATORY_KINDS = frozenset({
    NotificationKind.IDENTITY, NotificationKind.PAYMENT_FAILED,
    NotificationKind.HANDOVER_CODE, NotificationKind.MODERATION,
    NotificationKind.DAMAGE_REPORTED, NotificationKind.LOSS_REPORTED,
    NotificationKind.OVERDUE,
})


class PreferenceService(BaseService):
    def get(self, user_id: int) -> NotificationPreference:
        with self._uow() as uow:
            get_user(uow, user_id)
            pref = uow.preferences.get_by_user(user_id)
        return pref or NotificationPreference(user_id=user_id)

    def mute(self, user_id: int, kind: NotificationKind) -> NotificationPreference:
        return self.set_muted(user_id, set(self.muted_kinds(user_id)) | {kind})

    def unmute(self, user_id: int, kind: NotificationKind) -> NotificationPreference:
        return self.set_muted(user_id, set(self.muted_kinds(user_id)) - {kind})

    def set_muted(self, user_id: int, kinds: Iterable[NotificationKind]) -> NotificationPreference:
        kinds = list(dict.fromkeys(kinds))
        bad = [k for k in kinds if k in MANDATORY_KINDS]
        if bad:
            raise ValidationError("اعلان‌های امنیتی و مالی قابل خاموش کردن نیستند.")
        with self._uow() as uow:
            get_user(uow, user_id)
            pref = uow.preferences.get_by_user(user_id)
            values = sorted(k.value for k in kinds)
            if pref is None:
                pref = NotificationPreference(user_id=user_id, muted=values)
                uow.preferences.add(pref)
            else:
                pref.muted = values
                uow.preferences.update(pref)
        return pref

    def muted_kinds(self, user_id: int) -> List[NotificationKind]:
        return [NotificationKind(v) for v in self.get(user_id).muted]

    @staticmethod
    def mutable_kinds() -> List[NotificationKind]:
        return [k for k in NotificationKind if k not in MANDATORY_KINDS]


class PreferenceAwareNotifier(Notifier):
    """Decorator for the external channel: drops kinds the user muted."""

    def __init__(self, inner: Notifier, uow_factory: Callable[[], UnitOfWork]) -> None:
        self.inner = inner
        self._uow_factory = uow_factory
        self.suppressed = 0

    def send(self, user_id: int, kind: NotificationKind, message: str) -> None:
        if kind not in MANDATORY_KINDS:
            with self._uow_factory() as uow:
                pref = uow.preferences.get_by_user(user_id)
            if pref is not None and pref.is_muted(kind):
                self.suppressed += 1
                return
        self.inner.send(user_id, kind, message)
