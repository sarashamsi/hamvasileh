"""Append-only audit trail of business actions (who did what, when)."""
from typing import List, Optional

from ..domain.enums import AuditAction
from ..domain.models import AuditEntry
from .common import get_admin, get_rental, require_party_or_admin
from .context import BaseService


class AuditService(BaseService):
    def record(self, actor_id: Optional[int], action: AuditAction, entity: str,
               entity_id: Optional[int], details: str = "") -> AuditEntry:
        entry = AuditEntry(actor_id=actor_id, action=action, entity=entity,
                           entity_id=entity_id, details=details[:500], created_at=self._now())
        with self._uow() as uow:
            uow.audit.add(entry)
        return entry

    def history(self, entity: str, entity_id: int) -> List[AuditEntry]:
        with self._uow() as uow:
            return sorted(uow.audit.list_for_entity(entity, entity_id), key=lambda e: e.id)

    def rental_history(self, user_id: int, rental_id: int) -> List[AuditEntry]:
        with self._uow() as uow:
            require_party_or_admin(uow, get_rental(uow, rental_id), user_id)
        return self.history("rental", rental_id)

    def by_actor(self, admin_id: int, actor_id: int) -> List[AuditEntry]:
        with self._uow() as uow:
            get_admin(uow, admin_id)
            return uow.audit.list_by_actor(actor_id)

    def recent(self, admin_id: int, limit: int = 50) -> List[AuditEntry]:
        with self._uow() as uow:
            get_admin(uow, admin_id)
            rows = uow.audit.list_all()
        return sorted(rows, key=lambda e: e.id, reverse=True)[:max(1, limit)]
