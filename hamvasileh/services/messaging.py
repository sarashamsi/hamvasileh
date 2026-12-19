"""In-app chat between the two parties of a rental (no phone numbers exposed)."""
import re
from typing import List

from ..domain.enums import NotificationKind
from ..domain.models import Message
from ..exceptions import ValidationError
from ..utils import truncate
from .common import get_rental, require_not_blocked, require_party, require_text
from .context import BaseService

# A message must not leak contact details (keeps deals on the platform).
_PHONE_RE = re.compile(r"(\+?98|0)?9\d{2}[\s-]?\d{3}[\s-]?\d{4}")


class MessagingService(BaseService):
    def send(self, sender_id: int, rental_id: int, body: str) -> Message:
        body = require_text(body, "متن پیام", self.ctx.settings.max_message_length)
        if _PHONE_RE.search(body.replace("‌", "")):
            raise ValidationError("ارسال شماره تماس در پیام مجاز نیست؛ از گفت‌وگوی داخل برنامه استفاده کنید.")
        with self._uow() as uow:
            rental = get_rental(uow, rental_id)
            require_party(rental, sender_id)
            require_not_blocked(uow, rental.renter_id, rental.owner_id)
            if not rental.status.is_open:
                raise ValidationError("گفت‌وگو برای اجاره‌های بسته‌شده امکان‌پذیر نیست.")
            msg = Message(rental_id=rental.id, sender_id=sender_id,
                          recipient_id=rental.other_party(sender_id), body=body,
                          created_at=self._now())
            uow.messages.add(msg)
        self._notify(msg.recipient_id, NotificationKind.MESSAGE, f"پیام جدید: {truncate(body, 60)}")
        return msg

    def thread(self, user_id: int, rental_id: int, mark_read: bool = True) -> List[Message]:
        with self._uow() as uow:
            rental = get_rental(uow, rental_id)
            require_party(rental, user_id)
            msgs = uow.messages.list_for_rental(rental_id)
            if mark_read:
                for m in msgs:
                    if m.recipient_id == user_id and not m.read:
                        m.read = True
                        uow.messages.update(m)
        return msgs

    def unread_count(self, user_id: int) -> int:
        with self._uow() as uow:
            return len(uow.messages.list_unread_for(user_id))

    def conversations(self, user_id: int) -> List[int]:
        """Rental ids that have at least one message involving ``user_id``."""
        with self._uow() as uow:
            ids = {m.rental_id for r in uow.rentals.list_for_user(user_id)
                   for m in uow.messages.list_for_rental(r.id)}
        return sorted(ids)
