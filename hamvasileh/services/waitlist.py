"""Waitlist: wait for a booked item and get notified when the period frees up
(a competing rental was cancelled, rejected or expired)."""
from datetime import date
from typing import List, Optional

from ..domain.enums import ItemStatus, NotificationKind
from ..domain.models import WaitlistEntry
from ..exceptions import DuplicateError, NotFoundError, ValidationError
from .availability import AvailabilityService
from .common import (get_item, get_owned_item, get_user, get_verified_user, require_date_range,
                     require_not_blocked, require_same_university)
from .context import BaseService


class WaitlistService(BaseService):
    def __init__(self, ctx, availability: AvailabilityService) -> None:
        super().__init__(ctx)
        self._availability = availability

    def join(self, user_id: int, item_id: int, start: date, end: date) -> WaitlistEntry:
        require_date_range(start, end)
        if start < self._today():
            raise ValidationError("تاریخ شروع نمی‌تواند در گذشته باشد.")
        with self._uow() as uow:
            user = get_verified_user(uow, user_id)
            item = get_item(uow, item_id)
            if item.owner_id == user_id:
                raise ValidationError("برای وسیلهٔ خودتان نمی‌توانید در صف انتظار باشید.")
            require_same_university(user, get_user(uow, item.owner_id))
            require_not_blocked(uow, user_id, item.owner_id)
            if uow.waitlist.find(user_id, item_id):
                raise DuplicateError("شما در صف انتظار این وسیله هستید.")
            if len(uow.waitlist.list_for_user(user_id)) >= self.ctx.settings.max_waitlist_per_user:
                raise ValidationError("تعداد صف‌های انتظار شما به سقف مجاز رسیده است.")
        if self._availability.is_available(item_id, start, end) and \
                item.status is ItemStatus.AVAILABLE:
            raise ValidationError("وسیله در این بازه آزاد است؛ مستقیماً درخواست اجاره بدهید.")
        entry = WaitlistEntry(item_id=item_id, user_id=user_id, start_date=start, end_date=end,
                              created_at=self._now())
        with self._uow() as uow:
            uow.waitlist.add(entry)
        return entry

    def leave(self, user_id: int, item_id: int) -> None:
        with self._uow() as uow:
            entry = uow.waitlist.find(user_id, item_id)
            if entry is None:
                raise NotFoundError("شما در صف انتظار این وسیله نیستید.")
            uow.waitlist.delete(entry.id)

    def my_entries(self, user_id: int) -> List[WaitlistEntry]:
        with self._uow() as uow:
            get_user(uow, user_id)
            return uow.waitlist.list_for_user(user_id)

    def position(self, user_id: int, item_id: int) -> Optional[int]:
        """1-based place in the queue (None when not waiting)."""
        with self._uow() as uow:
            queue = [e for e in uow.waitlist.list_for_item(item_id) if not e.notified]
        for idx, entry in enumerate(queue, start=1):
            if entry.user_id == user_id:
                return idx
        return None

    def queue_for_owner(self, owner_id: int, item_id: int) -> List[WaitlistEntry]:
        with self._uow() as uow:
            get_owned_item(uow, owner_id, item_id)
            return uow.waitlist.list_for_item(item_id)

    def on_period_freed(self, item_id: int) -> List[int]:
        """Notify (once) every waiting user whose period is now bookable.
        Returns the user ids that were told."""
        with self._uow() as uow:
            item = uow.items.get(item_id)
            entries = [e for e in uow.waitlist.list_for_item(item_id) if not e.notified]
        if item is None or item.status is not ItemStatus.AVAILABLE:
            return []
        ready = [e for e in entries
                 if e.end_date > self._today()
                 and self._availability.is_available(item_id, max(e.start_date, self._today()),
                                                     e.end_date)]
        if not ready:
            return []
        with self._uow() as uow:
            for e in ready:
                e.notified = True
                e.notified_at = self._now()
                uow.waitlist.update(e)
        for e in ready:
            self._notify(e.user_id, NotificationKind.WAITLIST_OPEN,
                         f"«{item.title}» در بازهٔ مورد نظر شما آزاد شد؛ همین حالا درخواست بدهید.")
        return [e.user_id for e in ready]

    def cleanup(self) -> int:
        """Scheduler: drop entries whose period is over."""
        today, removed = self._today(), 0
        with self._uow() as uow:
            for e in uow.waitlist.list_all():
                if e.end_date <= today:
                    uow.waitlist.delete(e.id)
                    removed += 1
        return removed

