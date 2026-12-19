"""Item calendar: owner blackout periods, booked ranges, free-date lookup."""
from dataclasses import dataclass
from datetime import date, timedelta
from typing import List, Optional, Tuple

from ..domain.enums import RentalStatus as S
from ..domain.models import Blackout
from ..exceptions import DateConflictError, NotFoundError, ValidationError
from .common import get_item, get_owned_item, require_text
from .context import BaseService

# Statuses that hold the item for their period (incl. the item being out).
BOOKED = (S.AWAITING_PAYMENT, S.ACTIVE, S.IN_RENTAL, S.OVERDUE)

FREE, BOOKED_DAY, BLACKOUT_DAY = "free", "booked", "blackout"


@dataclass(frozen=True)
class DayState:
    day: date
    state: str


class AvailabilityService(BaseService):
    def add_blackout(self, owner_id: int, item_id: int, start: date, end: date,
                     reason: str = "") -> Blackout:
        if not isinstance(start, date) or not isinstance(end, date) or end <= start:
            raise ValidationError("بازهٔ عدم دسترسی نامعتبر است.")
        if reason:
            reason = require_text(reason, "دلیل", 200)
        with self._uow() as uow:
            get_owned_item(uow, owner_id, item_id)
            for r in uow.rentals.list_for_item(item_id):
                if r.status in BOOKED and r.start_date < end and start < r.end_date:
                    raise DateConflictError("در این بازه اجارهٔ قطعی وجود دارد.")
            b = Blackout(item_id=item_id, start_date=start, end_date=end, reason=reason)
            uow.blackouts.add(b)
        return b

    def remove_blackout(self, owner_id: int, blackout_id: int) -> None:
        with self._uow() as uow:
            b = uow.blackouts.get(blackout_id)
            if b is None:
                raise NotFoundError("بازهٔ عدم دسترسی پیدا نشد.")
            get_owned_item(uow, owner_id, b.item_id)
            uow.blackouts.delete(blackout_id)

    def list_blackouts(self, item_id: int) -> List[Blackout]:
        with self._uow() as uow:
            get_item(uow, item_id)
            return uow.blackouts.list_for_item(item_id)

    def booked_ranges(self, item_id: int) -> List[Tuple[date, date]]:
        with self._uow() as uow:
            get_item(uow, item_id)
            ranges = [(r.start_date, r.end_date) for r in uow.rentals.list_for_item(item_id)
                      if r.status in BOOKED]
        return sorted(ranges)

    def is_available(self, item_id: int, start: date, end: date) -> bool:
        if end <= start:
            return False
        blocked = self.booked_ranges(item_id) + [(b.start_date, b.end_date)
                                                 for b in self.list_blackouts(item_id)]
        return not any(s < end and start < e for s, e in blocked)

    def calendar(self, item_id: int, start: date, days: int = 30) -> List[DayState]:
        booked = self.booked_ranges(item_id)
        blackouts = [(b.start_date, b.end_date) for b in self.list_blackouts(item_id)]
        out = []
        for i in range(max(0, days)):
            d = start + timedelta(days=i)
            if any(s <= d < e for s, e in booked):
                state = BOOKED_DAY
            elif any(s <= d < e for s, e in blackouts):
                state = BLACKOUT_DAY
            else:
                state = FREE
            out.append(DayState(d, state))
        return out

    def next_free_window(self, item_id: int, length_days: int,
                         search_from: Optional[date] = None, horizon: int = 120) -> Optional[date]:
        """Earliest start date (>= search_from) with ``length_days`` free days in a row."""
        if length_days <= 0:
            raise ValidationError("طول بازه باید مثبت باشد.")
        search_from = search_from or self._today()
        cal = self.calendar(item_id, search_from, horizon + length_days)
        run = 0
        for i, ds in enumerate(cal):
            run = run + 1 if ds.state == FREE else 0
            if run >= length_days:
                return cal[i - length_days + 1].day
        return None

    def utilization(self, item_id: int, start: date, days: int = 30) -> float:
        """Share (0..1) of days in the window that are booked."""
        cal = self.calendar(item_id, start, days)
        return round(sum(1 for d in cal if d.state == BOOKED_DAY) / len(cal), 3) if cal else 0.0
