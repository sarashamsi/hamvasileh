"""Trust levels: cap checks, care-score outcomes, summaries (report chapter 6)."""
from dataclasses import dataclass
from typing import Optional

from ..domain.enums import NotificationKind
from ..domain.models import Item, User
from ..domain.trust import TrustLevel, next_level
from ..exceptions import TrustLevelError, ValidationError
from ..repositories.base import UnitOfWork
from ..utils import fmt_rial
from .common import get_user
from .context import BaseService


@dataclass(frozen=True)
class TrustSummary:
    user_id: int
    points: int
    good_rentals: int
    level: int
    level_name: str
    max_item_value: int
    next_level: Optional[int]
    points_to_next: int
    good_rentals_to_next: int


@dataclass(frozen=True)
class TrustChange:
    user_id: int
    old: TrustLevel
    new: TrustLevel


class TrustService(BaseService):
    def level_of(self, user: User) -> TrustLevel:
        return user.trust_level(self.ctx.settings.trust_levels)

    def check_cap(self, renter: User, item: Item) -> None:
        """Raise if the item is worth more than the renter's level allows.
        Called both at request time and at owner approval (level may change in between)."""
        level = self.level_of(renter)
        if item.value > level.max_item_value:
            raise TrustLevelError(
                f"ارزش «{item.title}» ({fmt_rial(item.value)}) از سقف سطح {level.level} "
                f"«{level.name}» ({fmt_rial(level.max_item_value)}) بیشتر است."
            )

    def apply_outcome(self, uow: UnitOfWork, renter_id: int, owner_id: int,
                      care_score: Optional[int] = None,
                      damage_confirmed: bool = False) -> Optional[TrustChange]:
        """Update the renter's trust inside the caller's transaction.
        Returns a TrustChange when the *level* changed (caller announces it after commit)."""
        s = self.ctx.settings
        renter = get_user(uow, renter_id)
        old = self.level_of(renter)

        if damage_confirmed:
            renter.trust_points = max(0, renter.trust_points + s.damage_penalty_points)
            renter.good_rentals //= 2
        else:
            if care_score not in s.care_points:
                raise ValidationError("نمره مراقبت باید عددی از ۱ تا ۵ باشد.")
            rule = s.care_points[care_score]
            if rule.points_delta > 0:
                counted = renter.positive_from_owners.get(owner_id, 0)
                if counted >= s.max_positive_per_owner:
                    return None  # anti-collusion: neither points nor good rental counted
                renter.positive_from_owners[owner_id] = counted + 1
            renter.trust_points = max(0, renter.trust_points + rule.points_delta)
            if rule.good_rental:
                renter.good_rentals += 1

        uow.users.update(renter)
        new = self.level_of(renter)
        return TrustChange(renter_id, old, new) if new.level != old.level else None

    def apply_points(self, uow: UnitOfWork, user_id: int, delta: int) -> Optional[TrustChange]:
        """Raw points adjustment (late penalty, referral bonus, appeal reversal).
        Points never go below zero; good-rental counter is untouched."""
        if delta == 0:
            return None
        user = get_user(uow, user_id)
        old = self.level_of(user)
        user.trust_points = max(0, user.trust_points + delta)
        uow.users.update(user)
        new = self.level_of(user)
        return TrustChange(user_id, old, new) if new.level != old.level else None

    def restore_after_damage(self, uow: UnitOfWork, user_id: int,
                             good_rentals_lost: int) -> Optional[TrustChange]:
        """Undo a confirmed-damage penalty (appeal overturned)."""
        user = get_user(uow, user_id)
        old = self.level_of(user)
        user.trust_points = max(0, user.trust_points - self.ctx.settings.damage_penalty_points)
        user.good_rentals += max(0, good_rentals_lost)
        uow.users.update(user)
        new = self.level_of(user)
        return TrustChange(user_id, old, new) if new.level != old.level else None

    def can_rent_value(self, user: User, value: int) -> bool:
        return value <= self.level_of(user).max_item_value

    def progress_percent(self, user: User) -> int:
        """0..100 progress towards the next level (min of points / rentals progress)."""
        levels = self.ctx.settings.trust_levels
        lv = self.level_of(user)
        nxt = next_level(lv, levels)
        if nxt is None:
            return 100
        def part(cur: int, lo: int, hi: int) -> float:
            return 1.0 if hi <= lo else max(0.0, min(1.0, (cur - lo) / (hi - lo)))
        p = min(part(user.trust_points, lv.min_points, nxt.min_points),
                part(user.good_rentals, lv.min_good_rentals, nxt.min_good_rentals))
        return int(p * 100)

    def announce(self, change: Optional[TrustChange]) -> None:
        if change is None:
            return
        if change.new.level > change.old.level:
            self.ctx.notifier.send(
                change.user_id, NotificationKind.TRUST_UP,
                f"تبریک! سطح شما به {change.new.level} «{change.new.name}» ارتقا یافت؛ "
                f"اکنون می‌توانید وسایل تا {fmt_rial(change.new.max_item_value)} را اجاره کنید.")
        else:
            self.ctx.notifier.send(
                change.user_id, NotificationKind.TRUST_DOWN,
                f"سطح شما به {change.new.level} «{change.new.name}» کاهش یافت.")

    # -- public API ------------------------------------------------------
    def update_trust(self, renter_id: int, owner_id: int, care_score: Optional[int] = None,
                     damage_confirmed: bool = False) -> Optional[TrustChange]:
        with self._uow() as uow:
            change = self.apply_outcome(uow, renter_id, owner_id, care_score, damage_confirmed)
        self.announce(change)
        return change

    def summary(self, user_id: int) -> TrustSummary:
        with self._uow() as uow:
            user = get_user(uow, user_id)
        lv = self.level_of(user)
        nxt = next_level(lv, self.ctx.settings.trust_levels)
        return TrustSummary(
            user_id=user.id, points=user.trust_points, good_rentals=user.good_rentals,
            level=lv.level, level_name=lv.name, max_item_value=lv.max_item_value,
            next_level=nxt.level if nxt else None,
            points_to_next=max(0, nxt.min_points - user.trust_points) if nxt else 0,
            good_rentals_to_next=max(0, nxt.min_good_rentals - user.good_rentals) if nxt else 0,
        )
