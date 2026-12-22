"""Sustainability impact of sharing instead of buying (estimates).

Every finished rental means one purchase that did not happen. We report the
money the renter saved (item value minus what they paid) and a rough CO2
estimate proportional to the value of the avoided purchase; the factor is a
``Settings`` value so it can be calibrated with real data later.
"""
from dataclasses import dataclass
from typing import Iterable, Optional

from ..domain.enums import RentalStatus as S
from ..domain.models import Rental
from .common import get_admin, get_user
from .context import BaseService

_DONE = (S.SETTLED, S.COMPLETED)


@dataclass(frozen=True)
class Impact:
    rentals: int
    shared_days: int
    money_saved: int          # rials not spent on buying
    co2_kg: float             # estimated, avoided by not buying new
    items_reused: int         # distinct items that circulated

    @property
    def trees_equivalent(self) -> float:
        """~21 kg CO2 absorbed by one tree per year."""
        return round(self.co2_kg / 21, 1)


class ImpactService(BaseService):
    def personal(self, user_id: int) -> Impact:
        """Impact of the user's borrowing *and* lending."""
        with self._uow() as uow:
            get_user(uow, user_id)
            rentals = [r for r in uow.rentals.list_for_user(user_id) if r.status in _DONE]
            values = self._values(uow, rentals)
        return self._compute(rentals, values)

    def platform(self, admin_id: int, university_id: Optional[int] = None) -> Impact:
        with self._uow() as uow:
            get_admin(uow, admin_id)
            rentals = uow.rentals.list_by_statuses(_DONE)
            if university_id is not None:
                owners = {u.id for u in uow.users.list_by_university(university_id)}
                rentals = [r for r in rentals if r.owner_id in owners]
            values = self._values(uow, rentals)
        return self._compute(rentals, values)

    def public_total(self) -> Impact:
        """Headline numbers for the landing page (no personal data)."""
        with self._uow() as uow:
            rentals = uow.rentals.list_by_statuses(_DONE)
            values = self._values(uow, rentals)
        return self._compute(rentals, values)

    # -- helpers -------------------------------------------------------------
    @staticmethod
    def _values(uow, rentals: Iterable[Rental]) -> dict:
        out = {}
        for r in rentals:
            if r.item_id not in out:
                item = uow.items.get(r.item_id)
                out[r.item_id] = item.value if item else 0
        return out

    def _compute(self, rentals, values: dict) -> Impact:
        factor = self.ctx.settings.co2_grams_per_million_rial
        saved = sum(max(0, values.get(r.item_id, 0) - r.rent_amount) for r in rentals)
        avoided_value = sum(values.get(r.item_id, 0) for r in rentals)
        return Impact(rentals=len(rentals), shared_days=sum(r.days for r in rentals),
                      money_saved=saved,
                      co2_kg=round(avoided_value / 1_000_000 * factor / 1000, 2),
                      items_reused=len({r.item_id for r in rentals}))
