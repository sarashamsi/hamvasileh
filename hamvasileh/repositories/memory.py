"""In-memory implementation of the persistence ports.

Behaves like a real DB on purpose: reads return COPIES and writes require an
explicit ``update`` so forgotten updates are caught by tests, and the unit of
work rolls back via snapshot on error.
"""
from __future__ import annotations

import copy
from datetime import date
from typing import Any, Callable, Dict, Generic, List, Optional, Sequence, TypeVar

from ..domain.enums import ItemStatus, RentalStatus
from ..domain.models import (Appeal, AuditEntry, Blackout, Block, Category, ConditionReport,
                             Coupon, CouponRedemption, DamageClaim, ExtensionRequest, Favorite,
                             HandoverCode, InboxEntry, Item, LossReport, Message, Payment,
                             Referral, Rental, Review, SafePoint, University, User, UserReport)
from ..domain.enums import AppealStatus, LossStatus, TicketStatus, UserReportStatus, WantedStatus
from ..domain.models import (ItemView, NotificationPreference, Question, SavedSearch,
                             SupportTicket, TicketMessage, UserBadge, WaitlistEntry, WantedAd)
from ..exceptions import NotFoundError
from . import base

T = TypeVar("T")


class InMemoryDatabase:
    """Shared storage; replaceable by a real engine/session factory."""

    def __init__(self) -> None:
        self.tables: Dict[str, Dict[int, Any]] = {}
        self.counters: Dict[str, int] = {}

    def table(self, name: str) -> Dict[int, Any]:
        return self.tables.setdefault(name, {})

    def next_id(self, name: str) -> int:
        self.counters[name] = self.counters.get(name, 0) + 1
        return self.counters[name]

    def snapshot(self):
        return copy.deepcopy((self.tables, self.counters))

    def restore(self, snap) -> None:
        tables, counters = snap
        self.tables.clear()
        self.tables.update(tables)
        self.counters.clear()
        self.counters.update(counters)


class _MemoryRepo(Generic[T]):
    table_name = ""

    def __init__(self, db: InMemoryDatabase) -> None:
        self._db = db

    def _rows(self) -> Dict[int, T]:
        return self._db.table(self.table_name)

    def get(self, entity_id: int) -> Optional[T]:
        return copy.deepcopy(self._rows().get(entity_id))

    def add(self, entity: T) -> T:
        entity.id = self._db.next_id(self.table_name)  # type: ignore[attr-defined]
        self._rows()[entity.id] = copy.deepcopy(entity)  # type: ignore[attr-defined]
        return entity

    def update(self, entity: T) -> T:
        eid = entity.id  # type: ignore[attr-defined]
        if eid not in self._rows():
            raise NotFoundError("رکورد برای به‌روزرسانی پیدا نشد.")
        self._rows()[eid] = copy.deepcopy(entity)
        return entity

    def list_all(self) -> List[T]:
        return [copy.deepcopy(r) for r in self._rows().values()]

    def delete(self, entity_id: int) -> None:
        if self._rows().pop(entity_id, None) is None:
            raise NotFoundError("رکورد برای حذف پیدا نشد.")

    def count(self) -> int:
        return len(self._rows())

    def _where(self, predicate: Callable[[T], bool]) -> List[T]:
        return [copy.deepcopy(r) for r in self._rows().values() if predicate(r)]

    def _first(self, predicate: Callable[[T], bool]) -> Optional[T]:
        found = self._where(predicate)
        return found[0] if found else None


class InMemoryUniversityRepository(_MemoryRepo[University], base.UniversityRepository):
    table_name = "universities"


class InMemoryCategoryRepository(_MemoryRepo[Category], base.CategoryRepository):
    table_name = "categories"

    def list_children(self, parent_id: Optional[int]) -> List[Category]:
        return self._where(lambda c: c.parent_id == parent_id)


class InMemorySafePointRepository(_MemoryRepo[SafePoint], base.SafePointRepository):
    table_name = "safe_points"

    def list_by_university(self, university_id: int) -> List[SafePoint]:
        return self._where(lambda s: s.university_id == university_id)


class InMemoryUserRepository(_MemoryRepo[User], base.UserRepository):
    table_name = "users"

    def get_by_mobile(self, mobile: str) -> Optional[User]:
        return self._first(lambda u: u.mobile == mobile)

    def get_by_student_no(self, student_no: str) -> Optional[User]:
        return self._first(lambda u: u.student_no is not None and u.student_no == student_no)

    def list_by_university(self, university_id: int) -> List[User]:
        return self._where(lambda u: u.university_id == university_id)


class InMemoryItemRepository(_MemoryRepo[Item], base.ItemRepository):
    table_name = "items"

    def search(self, query: str = "", category_id: Optional[int] = None,
               status: Optional[ItemStatus] = ItemStatus.AVAILABLE) -> List[Item]:
        q = query.strip().casefold()

        def match(i: Item) -> bool:
            if status is not None and i.status is not status:
                return False
            if category_id is not None and i.category_id != category_id:
                return False
            return not q or q in i.title.casefold() or q in i.description.casefold()

        return self._where(match)

    def list_by_owner(self, owner_id: int) -> List[Item]:
        return self._where(lambda i: i.owner_id == owner_id)


class InMemoryRentalRepository(_MemoryRepo[Rental], base.RentalRepository):
    table_name = "rentals"

    def list_overlapping(self, item_id: int, start: date, end: date,
                         statuses: Sequence[RentalStatus]) -> List[Rental]:
        return self._where(lambda r: r.item_id == item_id and r.status in statuses
                           and r.start_date < end and start < r.end_date)

    def list_by_statuses(self, statuses: Sequence[RentalStatus]) -> List[Rental]:
        return self._where(lambda r: r.status in statuses)

    def list_for_user(self, user_id: int) -> List[Rental]:
        return self._where(lambda r: r.involves(user_id))

    def list_for_item(self, item_id: int) -> List[Rental]:
        return self._where(lambda r: r.item_id == item_id)


class InMemoryPaymentRepository(_MemoryRepo[Payment], base.PaymentRepository):
    table_name = "payments"

    def list_for_rental(self, rental_id: int) -> List[Payment]:
        return self._where(lambda p: p.rental_id == rental_id)

    def list_for_user(self, user_id: int) -> List[Payment]:
        return self._where(lambda p: p.user_id == user_id)


class InMemoryConditionReportRepository(_MemoryRepo[ConditionReport], base.ConditionReportRepository):
    table_name = "condition_reports"

    def list_for_rental(self, rental_id: int) -> List[ConditionReport]:
        return self._where(lambda r: r.rental_id == rental_id)


class InMemoryDamageClaimRepository(_MemoryRepo[DamageClaim], base.DamageClaimRepository):
    table_name = "damage_claims"

    def get_by_rental(self, rental_id: int) -> Optional[DamageClaim]:
        return self._first(lambda c: c.rental_id == rental_id)


class InMemoryReviewRepository(_MemoryRepo[Review], base.ReviewRepository):
    table_name = "reviews"

    def list_for_rental(self, rental_id: int) -> List[Review]:
        return self._where(lambda r: r.rental_id == rental_id)

    def list_for_reviewee(self, user_id: int) -> List[Review]:
        return self._where(lambda r: r.reviewee_id == user_id)


class InMemoryAppealRepository(_MemoryRepo[Appeal], base.AppealRepository):
    table_name = "appeals"

    def list_for_rental(self, rental_id: int) -> List[Appeal]:
        return self._where(lambda a: a.rental_id == rental_id)

    def list_pending(self) -> List[Appeal]:
        return self._where(lambda a: a.status is AppealStatus.PENDING)


class InMemoryReferralRepository(_MemoryRepo[Referral], base.ReferralRepository):
    table_name = "referrals"

    def get_by_referred(self, referred_id: int) -> Optional[Referral]:
        return self._first(lambda r: r.referred_id == referred_id)

    def list_by_referrer(self, referrer_id: int) -> List[Referral]:
        return self._where(lambda r: r.referrer_id == referrer_id)


class InMemoryHandoverCodeRepository(_MemoryRepo[HandoverCode], base.HandoverCodeRepository):
    table_name = "handover_codes"

    def get_by_rental(self, rental_id: int) -> Optional[HandoverCode]:
        return self._first(lambda c: c.rental_id == rental_id)


class InMemoryLossReportRepository(_MemoryRepo[LossReport], base.LossReportRepository):
    table_name = "loss_reports"

    def get_by_rental(self, rental_id: int) -> Optional[LossReport]:
        return self._first(lambda r: r.rental_id == rental_id)

    def list_pending(self) -> List[LossReport]:
        return self._where(lambda r: r.status is LossStatus.PENDING)


class InMemoryFavoriteRepository(_MemoryRepo[Favorite], base.FavoriteRepository):
    table_name = "favorites"

    def find(self, user_id: int, item_id: int) -> Optional[Favorite]:
        return self._first(lambda f: f.user_id == user_id and f.item_id == item_id)

    def list_for_user(self, user_id: int) -> List[Favorite]:
        return self._where(lambda f: f.user_id == user_id)

    def list_for_item(self, item_id: int) -> List[Favorite]:
        return self._where(lambda f: f.item_id == item_id)


class InMemoryMessageRepository(_MemoryRepo[Message], base.MessageRepository):
    table_name = "messages"

    def list_for_rental(self, rental_id: int) -> List[Message]:
        return sorted(self._where(lambda m: m.rental_id == rental_id), key=lambda m: m.id)

    def list_unread_for(self, user_id: int) -> List[Message]:
        return self._where(lambda m: m.recipient_id == user_id and not m.read)


class InMemoryInboxRepository(_MemoryRepo[InboxEntry], base.InboxRepository):
    table_name = "inbox"

    def list_for_user(self, user_id: int, unread_only: bool = False) -> List[InboxEntry]:
        rows = self._where(lambda e: e.user_id == user_id and (not unread_only or not e.read))
        return sorted(rows, key=lambda e: e.id, reverse=True)


class InMemoryBlackoutRepository(_MemoryRepo[Blackout], base.BlackoutRepository):
    table_name = "blackouts"

    def list_for_item(self, item_id: int) -> List[Blackout]:
        return sorted(self._where(lambda b: b.item_id == item_id), key=lambda b: b.start_date)


class InMemoryUserReportRepository(_MemoryRepo[UserReport], base.UserReportRepository):
    table_name = "user_reports"

    def list_open(self) -> List[UserReport]:
        return self._where(lambda r: r.status is UserReportStatus.OPEN)

    def list_against(self, user_id: int) -> List[UserReport]:
        return self._where(lambda r: r.reported_id == user_id)


class InMemoryBlockRepository(_MemoryRepo[Block], base.BlockRepository):
    table_name = "blocks"

    def find(self, blocker_id: int, blocked_id: int) -> Optional[Block]:
        return self._first(lambda b: b.blocker_id == blocker_id and b.blocked_id == blocked_id)

    def list_by_blocker(self, blocker_id: int) -> List[Block]:
        return self._where(lambda b: b.blocker_id == blocker_id)


class InMemoryAuditRepository(_MemoryRepo[AuditEntry], base.AuditRepository):
    table_name = "audit_log"

    def list_for_entity(self, entity: str, entity_id: int) -> List[AuditEntry]:
        return self._where(lambda a: a.entity == entity and a.entity_id == entity_id)

    def list_by_actor(self, actor_id: int) -> List[AuditEntry]:
        return self._where(lambda a: a.actor_id == actor_id)


class InMemoryCouponRepository(_MemoryRepo[Coupon], base.CouponRepository):
    table_name = "coupons"

    def get_by_code(self, code: str) -> Optional[Coupon]:
        key = code.strip().upper()
        return self._first(lambda c: c.code == key)


class InMemoryCouponRedemptionRepository(_MemoryRepo[CouponRedemption],
                                         base.CouponRedemptionRepository):
    table_name = "coupon_redemptions"

    def list_for_user(self, user_id: int, coupon_id: int) -> List[CouponRedemption]:
        return self._where(lambda r: r.user_id == user_id and r.coupon_id == coupon_id)

    def get_by_rental(self, rental_id: int) -> Optional[CouponRedemption]:
        return self._first(lambda r: r.rental_id == rental_id)


class InMemoryExtensionRepository(_MemoryRepo[ExtensionRequest], base.ExtensionRepository):
    table_name = "extension_requests"

    def list_for_rental(self, rental_id: int) -> List[ExtensionRequest]:
        return sorted(self._where(lambda e: e.rental_id == rental_id), key=lambda e: e.id)


# -- phase 3 ------------------------------------------------------------------
class InMemoryQuestionRepository(_MemoryRepo[Question], base.QuestionRepository):
    table_name = "questions"

    def list_for_item(self, item_id: int) -> List[Question]:
        return sorted(self._where(lambda q: q.item_id == item_id), key=lambda q: q.id)

    def list_by_asker(self, asker_id: int) -> List[Question]:
        return sorted(self._where(lambda q: q.asker_id == asker_id), key=lambda q: q.id)


class InMemoryWantedRepository(_MemoryRepo[WantedAd], base.WantedRepository):
    table_name = "wanted_ads"

    def list_open(self, university_id: Optional[int]) -> List[WantedAd]:
        rows = self._where(lambda w: w.status is WantedStatus.OPEN
                           and (university_id is None or w.university_id == university_id))
        return sorted(rows, key=lambda w: w.id, reverse=True)

    def list_by_user(self, user_id: int) -> List[WantedAd]:
        return sorted(self._where(lambda w: w.user_id == user_id), key=lambda w: w.id)


class InMemorySavedSearchRepository(_MemoryRepo[SavedSearch], base.SavedSearchRepository):
    table_name = "saved_searches"

    def list_for_user(self, user_id: int) -> List[SavedSearch]:
        return sorted(self._where(lambda s: s.user_id == user_id), key=lambda s: s.id)

    def list_alerting(self) -> List[SavedSearch]:
        return sorted(self._where(lambda s: s.alerts), key=lambda s: s.id)


class InMemoryWaitlistRepository(_MemoryRepo[WaitlistEntry], base.WaitlistRepository):
    table_name = "waitlist"

    def list_for_item(self, item_id: int) -> List[WaitlistEntry]:
        return sorted(self._where(lambda w: w.item_id == item_id), key=lambda w: w.id)

    def list_for_user(self, user_id: int) -> List[WaitlistEntry]:
        return sorted(self._where(lambda w: w.user_id == user_id), key=lambda w: w.id)

    def find(self, user_id: int, item_id: int) -> Optional[WaitlistEntry]:
        return self._first(lambda w: w.user_id == user_id and w.item_id == item_id)


class InMemoryTicketRepository(_MemoryRepo[SupportTicket], base.TicketRepository):
    table_name = "support_tickets"

    def list_for_user(self, user_id: int) -> List[SupportTicket]:
        return sorted(self._where(lambda t: t.user_id == user_id), key=lambda t: t.id,
                      reverse=True)

    def list_by_status(self, statuses: Sequence[TicketStatus]) -> List[SupportTicket]:
        return sorted(self._where(lambda t: t.status in statuses), key=lambda t: t.id)


class InMemoryTicketMessageRepository(_MemoryRepo[TicketMessage], base.TicketMessageRepository):
    table_name = "ticket_messages"

    def list_for_ticket(self, ticket_id: int) -> List[TicketMessage]:
        return sorted(self._where(lambda m: m.ticket_id == ticket_id), key=lambda m: m.id)


class InMemoryItemViewRepository(_MemoryRepo[ItemView], base.ItemViewRepository):
    table_name = "item_views"

    def list_for_item(self, item_id: int) -> List[ItemView]:
        return self._where(lambda v: v.item_id == item_id)

    def list_by_user(self, user_id: int) -> List[ItemView]:
        return sorted(self._where(lambda v: v.user_id == user_id), key=lambda v: v.id,
                      reverse=True)


class InMemoryPreferenceRepository(_MemoryRepo[NotificationPreference], base.PreferenceRepository):
    table_name = "notification_preferences"

    def get_by_user(self, user_id: int) -> Optional[NotificationPreference]:
        return self._first(lambda p: p.user_id == user_id)


class InMemoryBadgeRepository(_MemoryRepo[UserBadge], base.BadgeRepository):
    table_name = "user_badges"

    def list_for_user(self, user_id: int) -> List[UserBadge]:
        return sorted(self._where(lambda b: b.user_id == user_id), key=lambda b: b.id)


class InMemoryUnitOfWork(base.UnitOfWork):
    def __init__(self, db: InMemoryDatabase) -> None:
        self._db = db
        self._snapshot = None
        self.universities = InMemoryUniversityRepository(db)
        self.categories = InMemoryCategoryRepository(db)
        self.safe_points = InMemorySafePointRepository(db)
        self.users = InMemoryUserRepository(db)
        self.items = InMemoryItemRepository(db)
        self.rentals = InMemoryRentalRepository(db)
        self.payments = InMemoryPaymentRepository(db)
        self.reports = InMemoryConditionReportRepository(db)
        self.claims = InMemoryDamageClaimRepository(db)
        self.reviews = InMemoryReviewRepository(db)
        self.appeals = InMemoryAppealRepository(db)
        self.referrals = InMemoryReferralRepository(db)
        self.handover_codes = InMemoryHandoverCodeRepository(db)
        self.losses = InMemoryLossReportRepository(db)
        self.favorites = InMemoryFavoriteRepository(db)
        self.messages = InMemoryMessageRepository(db)
        self.inbox = InMemoryInboxRepository(db)
        self.blackouts = InMemoryBlackoutRepository(db)
        self.user_reports = InMemoryUserReportRepository(db)
        self.blocks = InMemoryBlockRepository(db)
        self.audit = InMemoryAuditRepository(db)
        self.coupons = InMemoryCouponRepository(db)
        self.redemptions = InMemoryCouponRedemptionRepository(db)
        self.extensions = InMemoryExtensionRepository(db)
        self.questions = InMemoryQuestionRepository(db)
        self.wanted = InMemoryWantedRepository(db)
        self.saved_searches = InMemorySavedSearchRepository(db)
        self.waitlist = InMemoryWaitlistRepository(db)
        self.tickets = InMemoryTicketRepository(db)
        self.ticket_messages = InMemoryTicketMessageRepository(db)
        self.item_views = InMemoryItemViewRepository(db)
        self.preferences = InMemoryPreferenceRepository(db)
        self.badges = InMemoryBadgeRepository(db)

    def __enter__(self) -> "InMemoryUnitOfWork":
        self._snapshot = self._db.snapshot()
        return self

    def commit(self) -> None:
        self._snapshot = None

    def rollback(self) -> None:
        if self._snapshot is not None:
            self._db.restore(self._snapshot)
            self._snapshot = None
