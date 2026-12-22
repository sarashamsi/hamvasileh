"""Achievement badges computed from a user's activity (gamification).

Badges are awarded once, stored in ``user_badges`` and announced with a
notification. Definitions are data, so new badges need no new code paths.
"""
from dataclasses import dataclass
from typing import Callable, Dict, List

from ..domain.enums import NotificationKind, WantedStatus
from ..domain.enums import RentalStatus as S
from ..domain.models import UserBadge
from .common import get_user
from .context import BaseService
from .review import rating_stats

_DONE = (S.SETTLED, S.COMPLETED)


@dataclass(frozen=True)
class ActivityStats:
    user_id: int
    rented: int            # finished rentals as renter
    lent: int              # finished rentals as owner
    free_lends: int        # finished rentals of free items as owner
    items_listed: int
    rating_avg: float
    rating_count: int
    trust_points: int
    answered_questions: int
    referrals_rewarded: int
    wanted_fulfilled: int


@dataclass(frozen=True)
class BadgeDefinition:
    code: str
    name: str
    description: str
    icon: str
    rule: Callable[[ActivityStats], bool]


BADGES: Dict[str, BadgeDefinition] = {b.code: b for b in (
    BadgeDefinition("first_rent", "اولین قرض", "اولین اجارهٔ موفق به‌عنوان مستأجر", "🎒",
                    lambda s: s.rented >= 1),
    BadgeDefinition("first_lend", "اولین امانت", "اولین اجارهٔ موفق به‌عنوان مالک", "🤝",
                    lambda s: s.lent >= 1),
    BadgeDefinition("lender_5", "امانت‌دار", "۵ اجارهٔ موفق به‌عنوان مالک", "🏅",
                    lambda s: s.lent >= 5),
    BadgeDefinition("lender_20", "کتابخانهٔ سیار", "۲۰ اجارهٔ موفق به‌عنوان مالک", "🏆",
                    lambda s: s.lent >= 20),
    BadgeDefinition("renter_5", "مشتری ثابت", "۵ اجارهٔ موفق به‌عنوان مستأجر", "⭐",
                    lambda s: s.rented >= 5),
    BadgeDefinition("generous", "دست‌ودل‌باز", "قرض رایگان دادن یک وسیله", "💚",
                    lambda s: s.free_lends >= 1),
    BadgeDefinition("shop_owner", "ویترین پر", "ثبت حداقل ۵ آگهی", "🏪",
                    lambda s: s.items_listed >= 5),
    BadgeDefinition("top_rated", "خوش‌نام", "میانگین امتیاز ۴٫۵ با حداقل ۵ نظر", "🌟",
                    lambda s: s.rating_count >= 5 and s.rating_avg >= 4.5),
    BadgeDefinition("trusted", "معتمد محله", "کسب ۱۰۰ امتیاز اعتماد", "🛡️",
                    lambda s: s.trust_points >= 100),
    BadgeDefinition("helpful", "پاسخ‌گو", "پاسخ به ۵ پرسش دربارهٔ آگهی‌ها", "💬",
                    lambda s: s.answered_questions >= 5),
    BadgeDefinition("ambassador", "سفیر هم‌وسیله", "دعوت موفق ۳ دوست", "📣",
                    lambda s: s.referrals_rewarded >= 3),
    BadgeDefinition("matchmaker", "گره‌گشا", "پیدا کردن وسیله از طریق تابلوی نیازمندی", "🧩",
                    lambda s: s.wanted_fulfilled >= 1),
)}


@dataclass(frozen=True)
class BadgeView:
    code: str
    name: str
    description: str
    icon: str
    earned: bool


class BadgeService(BaseService):
    def stats(self, user_id: int) -> ActivityStats:
        with self._uow() as uow:
            user = get_user(uow, user_id)
            rentals = [r for r in uow.rentals.list_for_user(user_id) if r.status in _DONE]
            avg, count = rating_stats(uow, user_id)
            items = uow.items.list_by_owner(user_id)
            free_ids = {i.id for i in items if i.is_free}
            answered = sum(1 for i in items for q in uow.questions.list_for_item(i.id)
                           if q.is_answered)
            rewarded = sum(1 for r in uow.referrals.list_by_referrer(user_id) if r.rewarded)
            fulfilled = sum(1 for w in uow.wanted.list_by_user(user_id)
                            if w.status is WantedStatus.FULFILLED)
        return ActivityStats(
            user_id=user_id,
            rented=sum(1 for r in rentals if r.renter_id == user_id),
            lent=sum(1 for r in rentals if r.owner_id == user_id),
            free_lends=sum(1 for r in rentals if r.owner_id == user_id and r.item_id in free_ids),
            items_listed=len(items), rating_avg=avg or 0.0, rating_count=count,
            trust_points=user.trust_points, answered_questions=answered,
            referrals_rewarded=rewarded, wanted_fulfilled=fulfilled)

    def evaluate(self, user_id: int) -> List[str]:
        """Award every newly satisfied badge; returns the new badge codes."""
        stats = self.stats(user_id)
        with self._uow() as uow:
            owned = {b.code for b in uow.badges.list_for_user(user_id)}
            new = [code for code, d in BADGES.items() if code not in owned and d.rule(stats)]
            for code in new:
                uow.badges.add(UserBadge(user_id=user_id, code=code, awarded_at=self._now()))
        for code in new:
            d = BADGES[code]
            self._notify(user_id, NotificationKind.BADGE_EARNED,
                         f"{d.icon} نشان «{d.name}» را گرفتید: {d.description}")
        return new

    def earned(self, user_id: int) -> List[BadgeView]:
        with self._uow() as uow:
            codes = [b.code for b in uow.badges.list_for_user(user_id)]
        return [self._view(code, True) for code in codes if code in BADGES]

    def all_with_progress(self, user_id: int) -> List[BadgeView]:
        with self._uow() as uow:
            owned = {b.code for b in uow.badges.list_for_user(user_id)}
        return [self._view(code, code in owned) for code in BADGES]

    @staticmethod
    def catalog() -> List[BadgeView]:
        return [BadgeService._view(code, False) for code in BADGES]

    @staticmethod
    def _view(code: str, earned: bool) -> BadgeView:
        d = BADGES[code]
        return BadgeView(d.code, d.name, d.description, d.icon, earned)
