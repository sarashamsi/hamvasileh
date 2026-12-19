"""Late returns (UC-16): mark overdue rentals, send reminders, preview late fees."""
from dataclasses import dataclass
from datetime import date
from typing import List

from ..domain import pricing
from ..domain.enums import NotificationKind
from ..domain.enums import RentalStatus as S
from ..domain.models import Rental
from ..utils import fmt_jalali, fmt_rial
from .common import get_item, get_rental, require_party_or_admin
from .context import BaseService


@dataclass(frozen=True)
class LatePreview:
    rental_id: int
    days_late: int
    late_fee: int
    trust_penalty: int
    deposit_left: int


class OverdueService(BaseService):
    def mark_overdue(self) -> List[int]:
        """Sweep: IN_RENTAL rentals past their end date -> OVERDUE (+ notify both)."""
        today = self._today()
        changed: List[Rental] = []
        with self._uow() as uow:
            for rental in uow.rentals.list_by_statuses([S.IN_RENTAL]):
                if rental.end_date < today:
                    rental.transition_to(S.OVERDUE)
                    uow.rentals.update(rental)
                    changed.append(rental)
        for r in changed:
            days = r.days_late_on(today)
            self._notify(r.renter_id, NotificationKind.OVERDUE,
                         f"مهلت بازگرداندن وسیله {days} روز گذشته است؛ هر روز تأخیر جریمه دارد.")
            self._notify(r.owner_id, NotificationKind.OVERDUE,
                         "مستأجر هنوز وسیله را بازنگردانده است؛ موضوع پیگیری می‌شود.")
        return [r.id for r in changed]

    def send_return_reminders(self) -> List[int]:
        """Remind renters whose rental ends within ``reminder_before``."""
        today = self._today()
        horizon = (self._now() + self.ctx.settings.reminder_before).date()
        with self._uow() as uow:
            due = [r for r in uow.rentals.list_by_statuses([S.IN_RENTAL])
                   if today <= r.end_date <= horizon]
        for r in due:
            self._notify(r.renter_id, NotificationKind.REMINDER,
                         f"یادآوری: مهلت بازگرداندن وسیله {fmt_jalali(r.end_date)} است.")
        return [r.id for r in due]

    def send_payment_reminders(self) -> List[int]:
        """Remind renters with approved but unpaid requests."""
        with self._uow() as uow:
            pending = uow.rentals.list_by_statuses([S.AWAITING_PAYMENT])
        for r in pending:
            self._notify(r.renter_id, NotificationKind.REMINDER,
                         f"درخواست شما تأیید شده؛ برای نهایی شدن {fmt_rial(r.total_due)} پرداخت کنید.")
        return [r.id for r in pending]

    def preview(self, user_id: int, rental_id: int, on: date = None) -> LatePreview:
        """What returning on ``on`` (default: today) would cost."""
        s = self.ctx.settings
        on = on or self._today()
        with self._uow() as uow:
            rental = get_rental(uow, rental_id)
            require_party_or_admin(uow, rental, user_id)
            item = get_item(uow, rental.item_id)
        days = rental.days_late_on(on)
        fee = pricing.late_fee(item.daily_price, days, s.late_fee_multiplier_bps,
                               rental.deposit_amount)
        pts = pricing.late_penalty_points(days, s.late_penalty_points_per_day,
                                          s.late_penalty_max_points)
        return LatePreview(rental.id, days, fee, pts, rental.deposit_amount - fee)

    def list_overdue(self) -> List[Rental]:
        with self._uow() as uow:
            return uow.rentals.list_by_statuses([S.OVERDUE])
