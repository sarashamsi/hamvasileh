"""In-app notification inbox (persisted by ``InboxNotifier``)."""
from typing import List

from ..domain.enums import NotificationKind
from ..domain.models import InboxEntry
from ..exceptions import NotFoundError, PermissionDeniedError
from .common import get_user
from .context import BaseService


class InboxService(BaseService):
    def list(self, user_id: int, unread_only: bool = False, limit: int = 50) -> List[InboxEntry]:
        with self._uow() as uow:
            get_user(uow, user_id)
            return uow.inbox.list_for_user(user_id, unread_only)[:max(1, limit)]

    def unread_count(self, user_id: int) -> int:
        with self._uow() as uow:
            return len(uow.inbox.list_for_user(user_id, unread_only=True))

    def mark_read(self, user_id: int, entry_id: int) -> InboxEntry:
        with self._uow() as uow:
            entry = uow.inbox.get(entry_id)
            if entry is None:
                raise NotFoundError("اعلان پیدا نشد.")
            if entry.user_id != user_id:
                raise PermissionDeniedError("این اعلان متعلق به شما نیست.")
            entry.read = True
            uow.inbox.update(entry)
        return entry

    def mark_all_read(self, user_id: int) -> int:
        with self._uow() as uow:
            unread = uow.inbox.list_for_user(user_id, unread_only=True)
            for e in unread:
                e.read = True
                uow.inbox.update(e)
        return len(unread)

    def by_kind(self, user_id: int, kind: NotificationKind) -> List[InboxEntry]:
        return [e for e in self.list(user_id, limit=10_000) if e.kind is kind]
