"""Admin dashboard figures (computed on demand from the repositories)."""
from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from ..domain.enums import ClaimStatus, PaymentStatus, PaymentType
from ..domain.enums import RentalStatus as S
from ..domain.models import Rental
from ..utils import percent
from .common import get_admin, get_user
from .context import BaseService
from .review import rating_stats

_MONEY_DONE = (S.SETTLED, S.COMPLETED, S.LOST)


@dataclass(frozen=True)
class Dashboard:
    users: int
    verified_users: int
    suspended_users: int
    items: int
    listed_items: int
    rentals: int
    by_status: Dict[str, int]
    gross_rent: int            # rent of money-closed rentals
    platform_fees: int
    insurance_premiums: int
    damage_paid: int
    late_fees: int
    dispute_rate: float        # % of returned rentals with a damage claim
    completion_rate: float     # % of requests that reached settlement
    avg_rental_days: float
    top_items: List[Tuple[str, int]] = field(default_factory=list)
    top_owners: List[Tuple[str, int]] = field(default_factory=list)


@dataclass(frozen=True)
class OwnerStats:
    user_id: int
    items: int
    rentals: int
    completed: int
    income: int
    avg_care_score: Optional[float]
    rating_avg: Optional[float]
    rating_count: int


class AnalyticsService(BaseService):
    def dashboard(self, admin_id: int, university_id: Optional[int] = None,
                  top: int = 5) -> Dashboard:
        with self._uow() as uow:
            get_admin(uow, admin_id)
            users = [u for u in uow.users.list_all() if not u.is_admin]
            if university_id is not None:
                users = [u for u in users if u.university_id == university_id]
            ids = {u.id for u in users}
            names = {u.id: u.name for u in users}
            items = [i for i in uow.items.list_all() if i.owner_id in ids]
            titles = {i.id: i.title for i in items}
            rentals = [r for r in uow.rentals.list_all() if r.owner_id in ids]
            payments = [p for r in rentals for p in uow.payments.list_for_rental(r.id)
                        if p.status is PaymentStatus.PAID]
            claims = [c for c in (uow.claims.get_by_rental(r.id) for r in rentals) if c]
        closed = [r for r in rentals if r.status in _MONEY_DONE]
        returned = [r for r in rentals if r.returned_at is not None]

        def paid(ptype: PaymentType) -> int:
            return sum(p.amount for p in payments if p.type is ptype and p.user_id is None) \
                if ptype in (PaymentType.FEE, PaymentType.INSURANCE) else \
                sum(p.amount for p in payments if p.type is ptype)

        return Dashboard(
            users=len(users), verified_users=sum(1 for u in users if u.is_verified),
            suspended_users=sum(1 for u in users if u.is_suspended),
            items=len(items), listed_items=sum(1 for i in items if i.is_listed),
            rentals=len(rentals), by_status=dict(Counter(r.status.value for r in rentals)),
            gross_rent=sum(r.rent_amount for r in closed),
            platform_fees=paid(PaymentType.FEE), insurance_premiums=paid(PaymentType.INSURANCE),
            damage_paid=sum(c.approved_amount for c in claims
                            if c.status is ClaimStatus.APPROVED),
            late_fees=paid(PaymentType.LATE_FEE),
            dispute_rate=percent(len(claims), len(returned)),
            completion_rate=percent(len(closed), len(rentals)),
            avg_rental_days=round(sum(r.days for r in rentals) / len(rentals), 2) if rentals else 0.0,
            top_items=self._top(Counter(r.item_id for r in rentals), titles, top),
            top_owners=self._top(Counter(r.owner_id for r in closed), names, top),
        )

    def owner_stats(self, user_id: int) -> OwnerStats:
        with self._uow() as uow:
            get_user(uow, user_id)
            items = uow.items.list_by_owner(user_id)
            rentals = [r for r in uow.rentals.list_for_user(user_id) if r.owner_id == user_id]
            income = sum(p.amount for r in rentals for p in uow.payments.list_for_rental(r.id)
                         if p.user_id == user_id and p.status is PaymentStatus.PAID
                         and p.type in (PaymentType.PAYOUT, PaymentType.PENALTY,
                                        PaymentType.LATE_FEE, PaymentType.COMPENSATION))
            avg, count = rating_stats(uow, user_id)
        cares = [r.care_score for r in rentals if r.care_score is not None]
        return OwnerStats(user_id, len(items), len(rentals),
                          sum(1 for r in rentals if r.status in _MONEY_DONE), income,
                          round(sum(cares) / len(cares), 2) if cares else None, avg, count)

    def monthly_volume(self, admin_id: int) -> Dict[str, int]:
        """``{"2026-11": rent_total, ...}`` of rentals by request month."""
        with self._uow() as uow:
            get_admin(uow, admin_id)
            rentals = uow.rentals.list_all()
        out: Dict[str, int] = {}
        for r in rentals:
            if r.created_at:
                key = r.created_at.strftime("%Y-%m")
                out[key] = out.get(key, 0) + r.rent_amount
        return dict(sorted(out.items()))

    def funnel(self, admin_id: int) -> Dict[str, int]:
        """How many rentals reached each stage of the happy path."""
        with self._uow() as uow:
            get_admin(uow, admin_id)
            rentals = uow.rentals.list_all()

        def reached(r: Rental, attr: str) -> bool:
            return getattr(r, attr) is not None

        return {"requested": len(rentals),
                "approved": sum(reached(r, "approved_at") for r in rentals),
                "paid": sum(reached(r, "paid_at") for r in rentals),
                "handed_over": sum(reached(r, "handed_over_at") for r in rentals),
                "returned": sum(reached(r, "returned_at") for r in rentals),
                "settled": sum(reached(r, "settled_at") for r in rentals),
                "completed": sum(r.status is S.COMPLETED for r in rentals)}

    def trust_distribution(self, admin_id: int) -> Dict[int, int]:
        levels = self.ctx.settings.trust_levels
        with self._uow() as uow:
            get_admin(uow, admin_id)
            users = [u for u in uow.users.list_all() if not u.is_admin]
        dist = {lv.level: 0 for lv in levels}
        for u in users:
            dist[u.trust_level(levels).level] += 1
        return dist

    @staticmethod
    def _top(counter: Counter, names: Dict[int, str], n: int) -> List[Tuple[str, int]]:
        return [(names.get(k, str(k)), v) for k, v in counter.most_common(n)]
