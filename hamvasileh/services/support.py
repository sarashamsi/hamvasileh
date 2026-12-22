"""Help-desk tickets between users and platform staff (admins)."""
from collections import Counter
from dataclasses import dataclass
from typing import Dict, List, Optional

from ..domain.enums import NotificationKind, TicketCategory, TicketStatus
from ..domain.models import SupportTicket, TicketMessage
from ..exceptions import InvalidStateError, NotFoundError, PermissionDeniedError, ValidationError
from .common import (get_admin, get_rental, get_user, require_in_range, require_party,
                     require_text)
from .context import BaseService

_ACTIVE = (TicketStatus.OPEN, TicketStatus.PENDING, TicketStatus.ANSWERED)


@dataclass(frozen=True)
class SupportStats:
    total: int
    by_status: Dict[str, int]
    by_category: Dict[str, int]
    unassigned: int
    avg_satisfaction: Optional[float]


class SupportService(BaseService):
    def open_ticket(self, user_id: int, subject: str, body: str,
                    category: TicketCategory = TicketCategory.OTHER,
                    rental_id: Optional[int] = None, priority: int = 2) -> SupportTicket:
        subject = require_text(subject, "موضوع", 120)
        body = require_text(body, "متن پیام", self.ctx.settings.max_ticket_message_length)
        require_in_range(priority, 1, 3, "اولویت")
        if not isinstance(category, TicketCategory):
            raise ValidationError("دستهٔ پشتیبانی نامعتبر است.")
        with self._uow() as uow:
            get_user(uow, user_id)
            if rental_id is not None:
                require_party(get_rental(uow, rental_id), user_id)
            now = self._now()
            ticket = SupportTicket(user_id=user_id, subject=subject, category=category,
                                   rental_id=rental_id, priority=priority,
                                   created_at=now, updated_at=now)
            uow.tickets.add(ticket)
            uow.ticket_messages.add(TicketMessage(ticket_id=ticket.id, author_id=user_id,
                                                  body=body, created_at=now))
        return ticket

    def reply(self, user_id: int, ticket_id: int, body: str) -> TicketMessage:
        body = require_text(body, "متن پیام", self.ctx.settings.max_ticket_message_length)
        with self._uow() as uow:
            ticket = self._get(uow, ticket_id)
            author = get_user(uow, user_id)
            staff = author.is_admin and author.id != ticket.user_id
            if not staff and ticket.user_id != user_id:
                raise PermissionDeniedError("این تیکت متعلق به شما نیست.")
            if ticket.is_closed:
                raise InvalidStateError("این تیکت بسته شده است؛ تیکت تازه باز کنید.")
            msg = TicketMessage(ticket_id=ticket.id, author_id=user_id, body=body,
                                from_staff=staff, created_at=self._now())
            uow.ticket_messages.add(msg)
            ticket.status = TicketStatus.ANSWERED if staff else TicketStatus.PENDING
            if staff and ticket.assigned_to is None:
                ticket.assigned_to = user_id
            ticket.updated_at = self._now()
            uow.tickets.update(ticket)
        if staff:
            self._notify(ticket.user_id, NotificationKind.SUPPORT_REPLY,
                         f"پشتیبانی به تیکت «{ticket.subject}» پاسخ داد.")
        return msg

    def assign(self, admin_id: int, ticket_id: int, assignee_id: int) -> SupportTicket:
        with self._uow() as uow:
            get_admin(uow, admin_id)
            get_admin(uow, assignee_id)
            ticket = self._get(uow, ticket_id)
            ticket.assigned_to = assignee_id
            ticket.updated_at = self._now()
            uow.tickets.update(ticket)
        return ticket

    def set_priority(self, admin_id: int, ticket_id: int, priority: int) -> SupportTicket:
        require_in_range(priority, 1, 3, "اولویت")
        with self._uow() as uow:
            get_admin(uow, admin_id)
            ticket = self._get(uow, ticket_id)
            ticket.priority = priority
            uow.tickets.update(ticket)
        return ticket

    def close(self, user_id: int, ticket_id: int) -> SupportTicket:
        with self._uow() as uow:
            ticket = self._get(uow, ticket_id)
            user = get_user(uow, user_id)
            if not (user.is_admin or ticket.user_id == user_id):
                raise PermissionDeniedError("اجازهٔ بستن این تیکت را ندارید.")
            if ticket.is_closed:
                raise InvalidStateError("این تیکت قبلاً بسته شده است.")
            ticket.status = TicketStatus.CLOSED
            ticket.closed_at = ticket.updated_at = self._now()
            uow.tickets.update(ticket)
        return ticket

    def rate(self, user_id: int, ticket_id: int, satisfaction: int) -> SupportTicket:
        require_in_range(satisfaction, 1, 5, "رضایت")
        with self._uow() as uow:
            ticket = self._get(uow, ticket_id)
            if ticket.user_id != user_id:
                raise PermissionDeniedError("فقط صاحب تیکت می‌تواند به پشتیبانی امتیاز دهد.")
            if not ticket.is_closed:
                raise InvalidStateError("امتیازدهی پس از بسته شدن تیکت ممکن است.")
            ticket.satisfaction = satisfaction
            uow.tickets.update(ticket)
        return ticket

    def my_tickets(self, user_id: int) -> List[SupportTicket]:
        with self._uow() as uow:
            get_user(uow, user_id)
            return uow.tickets.list_for_user(user_id)

    def thread(self, user_id: int, ticket_id: int) -> List[TicketMessage]:
        with self._uow() as uow:
            ticket = self._get(uow, ticket_id)
            user = get_user(uow, user_id)
            if not (user.is_admin or ticket.user_id == user_id):
                raise PermissionDeniedError("اجازهٔ مشاهدهٔ این تیکت را ندارید.")
            return uow.ticket_messages.list_for_ticket(ticket_id)

    def queue(self, admin_id: int, mine_only: bool = False) -> List[SupportTicket]:
        """Staff work queue: waiting tickets, highest priority and oldest first."""
        with self._uow() as uow:
            get_admin(uow, admin_id)
            rows = uow.tickets.list_by_status([TicketStatus.OPEN, TicketStatus.PENDING])
        if mine_only:
            rows = [t for t in rows if t.assigned_to == admin_id]
        return sorted(rows, key=lambda t: (t.priority, t.id))

    def stats(self, admin_id: int) -> SupportStats:
        with self._uow() as uow:
            get_admin(uow, admin_id)
            rows = uow.tickets.list_all()
        rated = [t.satisfaction for t in rows if t.satisfaction]
        return SupportStats(
            total=len(rows),
            by_status=dict(Counter(t.status.value for t in rows)),
            by_category=dict(Counter(t.category.value for t in rows)),
            unassigned=sum(1 for t in rows if t.status in _ACTIVE and t.assigned_to is None),
            avg_satisfaction=round(sum(rated) / len(rated), 2) if rated else None,
        )

    @staticmethod
    def _get(uow, ticket_id: int) -> SupportTicket:
        ticket = uow.tickets.get(ticket_id)
        if ticket is None:
            raise NotFoundError("تیکت پشتیبانی پیدا نشد.")
        return ticket
