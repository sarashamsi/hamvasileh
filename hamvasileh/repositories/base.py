"""Persistence contracts (ports). Services depend ONLY on these abstractions.

To attach a real database, implement these interfaces (e.g. with SQLAlchemy)
plus a ``UnitOfWork`` that owns one DB session/transaction, then pass the new
``uow_factory`` to ``build_platform``. No service code changes.
"""
from abc import ABC, abstractmethod
from datetime import date
from typing import Generic, List, Optional, Sequence, TypeVar

from ..domain.enums import ItemStatus, RentalStatus
from ..domain.models import (Appeal, AuditEntry, Blackout, Block, Category, ConditionReport,
                             Coupon, CouponRedemption, DamageClaim, ExtensionRequest, Favorite,
                             HandoverCode, InboxEntry, Item, LossReport, Message, Payment,
                             Referral, Rental, Review, SafePoint, University, User, UserReport)
from ..domain.models import (ItemView, NotificationPreference, Question, SavedSearch,
                             SupportTicket, TicketMessage, UserBadge, WaitlistEntry, WantedAd)
from ..domain.enums import TicketStatus

T = TypeVar("T")


class Repository(ABC, Generic[T]):
    @abstractmethod
    def get(self, entity_id: int) -> Optional[T]: ...

    @abstractmethod
    def add(self, entity: T) -> T:
        """Persist a new entity, assign ``entity.id`` and return it."""

    @abstractmethod
    def update(self, entity: T) -> T:
        """Persist changes of an existing entity (explicit; no change tracking assumed)."""

    @abstractmethod
    def list_all(self) -> List[T]:
        """Every row (admin reports / exports). SQL: add paging when tables grow."""

    @abstractmethod
    def delete(self, entity_id: int) -> None:
        """Hard delete (used only for join-like rows: favorites, blocks)."""

    def count(self) -> int:
        return len(self.list_all())


class UniversityRepository(Repository[University], ABC):
    pass


class CategoryRepository(Repository[Category], ABC):
    @abstractmethod
    def list_children(self, parent_id: Optional[int]) -> List[Category]: ...


class SafePointRepository(Repository[SafePoint], ABC):
    @abstractmethod
    def list_by_university(self, university_id: int) -> List[SafePoint]: ...


class UserRepository(Repository[User], ABC):
    @abstractmethod
    def get_by_mobile(self, mobile: str) -> Optional[User]: ...

    @abstractmethod
    def get_by_student_no(self, student_no: str) -> Optional[User]: ...

    @abstractmethod
    def list_by_university(self, university_id: int) -> List[User]: ...


class ItemRepository(Repository[Item], ABC):
    @abstractmethod
    def search(self, query: str = "", category_id: Optional[int] = None,
               status: Optional[ItemStatus] = ItemStatus.AVAILABLE) -> List[Item]: ...

    @abstractmethod
    def list_by_owner(self, owner_id: int) -> List[Item]: ...


class RentalRepository(Repository[Rental], ABC):
    @abstractmethod
    def list_overlapping(self, item_id: int, start: date, end: date,
                         statuses: Sequence[RentalStatus]) -> List[Rental]: ...

    @abstractmethod
    def list_by_statuses(self, statuses: Sequence[RentalStatus]) -> List[Rental]: ...

    @abstractmethod
    def list_for_user(self, user_id: int) -> List[Rental]: ...

    @abstractmethod
    def list_for_item(self, item_id: int) -> List[Rental]: ...


class PaymentRepository(Repository[Payment], ABC):
    @abstractmethod
    def list_for_rental(self, rental_id: int) -> List[Payment]: ...

    @abstractmethod
    def list_for_user(self, user_id: int) -> List[Payment]: ...


class ConditionReportRepository(Repository[ConditionReport], ABC):
    @abstractmethod
    def list_for_rental(self, rental_id: int) -> List[ConditionReport]: ...


class DamageClaimRepository(Repository[DamageClaim], ABC):
    @abstractmethod
    def get_by_rental(self, rental_id: int) -> Optional[DamageClaim]: ...


class ReviewRepository(Repository[Review], ABC):
    @abstractmethod
    def list_for_rental(self, rental_id: int) -> List[Review]: ...

    @abstractmethod
    def list_for_reviewee(self, user_id: int) -> List[Review]: ...


class AppealRepository(Repository[Appeal], ABC):
    @abstractmethod
    def list_for_rental(self, rental_id: int) -> List[Appeal]: ...

    @abstractmethod
    def list_pending(self) -> List[Appeal]: ...


class ReferralRepository(Repository[Referral], ABC):
    @abstractmethod
    def get_by_referred(self, referred_id: int) -> Optional[Referral]: ...

    @abstractmethod
    def list_by_referrer(self, referrer_id: int) -> List[Referral]: ...


class HandoverCodeRepository(Repository[HandoverCode], ABC):
    @abstractmethod
    def get_by_rental(self, rental_id: int) -> Optional[HandoverCode]: ...


class LossReportRepository(Repository[LossReport], ABC):
    @abstractmethod
    def get_by_rental(self, rental_id: int) -> Optional[LossReport]: ...

    @abstractmethod
    def list_pending(self) -> List[LossReport]: ...


class FavoriteRepository(Repository[Favorite], ABC):
    @abstractmethod
    def find(self, user_id: int, item_id: int) -> Optional[Favorite]: ...

    @abstractmethod
    def list_for_user(self, user_id: int) -> List[Favorite]: ...

    @abstractmethod
    def list_for_item(self, item_id: int) -> List[Favorite]: ...


class MessageRepository(Repository[Message], ABC):
    @abstractmethod
    def list_for_rental(self, rental_id: int) -> List[Message]: ...

    @abstractmethod
    def list_unread_for(self, user_id: int) -> List[Message]: ...


class InboxRepository(Repository[InboxEntry], ABC):
    @abstractmethod
    def list_for_user(self, user_id: int, unread_only: bool = False) -> List[InboxEntry]: ...


class BlackoutRepository(Repository[Blackout], ABC):
    @abstractmethod
    def list_for_item(self, item_id: int) -> List[Blackout]: ...


class UserReportRepository(Repository[UserReport], ABC):
    @abstractmethod
    def list_open(self) -> List[UserReport]: ...

    @abstractmethod
    def list_against(self, user_id: int) -> List[UserReport]: ...


class BlockRepository(Repository[Block], ABC):
    @abstractmethod
    def find(self, blocker_id: int, blocked_id: int) -> Optional[Block]: ...

    @abstractmethod
    def list_by_blocker(self, blocker_id: int) -> List[Block]: ...

    def is_blocked_either_way(self, a: int, b: int) -> bool:
        return self.find(a, b) is not None or self.find(b, a) is not None


class AuditRepository(Repository[AuditEntry], ABC):
    @abstractmethod
    def list_for_entity(self, entity: str, entity_id: int) -> List[AuditEntry]: ...

    @abstractmethod
    def list_by_actor(self, actor_id: int) -> List[AuditEntry]: ...


class CouponRepository(Repository[Coupon], ABC):
    @abstractmethod
    def get_by_code(self, code: str) -> Optional[Coupon]: ...


class CouponRedemptionRepository(Repository[CouponRedemption], ABC):
    @abstractmethod
    def list_for_user(self, user_id: int, coupon_id: int) -> List[CouponRedemption]: ...

    @abstractmethod
    def get_by_rental(self, rental_id: int) -> Optional[CouponRedemption]: ...


class ExtensionRepository(Repository[ExtensionRequest], ABC):
    @abstractmethod
    def list_for_rental(self, rental_id: int) -> List[ExtensionRequest]: ...


# -- phase 3 ------------------------------------------------------------------
class QuestionRepository(Repository[Question], ABC):
    @abstractmethod
    def list_for_item(self, item_id: int) -> List[Question]: ...

    @abstractmethod
    def list_by_asker(self, asker_id: int) -> List[Question]: ...


class WantedRepository(Repository[WantedAd], ABC):
    @abstractmethod
    def list_open(self, university_id: Optional[int]) -> List[WantedAd]: ...

    @abstractmethod
    def list_by_user(self, user_id: int) -> List[WantedAd]: ...


class SavedSearchRepository(Repository[SavedSearch], ABC):
    @abstractmethod
    def list_for_user(self, user_id: int) -> List[SavedSearch]: ...

    @abstractmethod
    def list_alerting(self) -> List[SavedSearch]: ...


class WaitlistRepository(Repository[WaitlistEntry], ABC):
    @abstractmethod
    def list_for_item(self, item_id: int) -> List[WaitlistEntry]: ...

    @abstractmethod
    def list_for_user(self, user_id: int) -> List[WaitlistEntry]: ...

    @abstractmethod
    def find(self, user_id: int, item_id: int) -> Optional[WaitlistEntry]: ...


class TicketRepository(Repository[SupportTicket], ABC):
    @abstractmethod
    def list_for_user(self, user_id: int) -> List[SupportTicket]: ...

    @abstractmethod
    def list_by_status(self, statuses: Sequence[TicketStatus]) -> List[SupportTicket]: ...


class TicketMessageRepository(Repository[TicketMessage], ABC):
    @abstractmethod
    def list_for_ticket(self, ticket_id: int) -> List[TicketMessage]: ...


class ItemViewRepository(Repository[ItemView], ABC):
    @abstractmethod
    def list_for_item(self, item_id: int) -> List[ItemView]: ...

    @abstractmethod
    def list_by_user(self, user_id: int) -> List[ItemView]: ...


class PreferenceRepository(Repository[NotificationPreference], ABC):
    @abstractmethod
    def get_by_user(self, user_id: int) -> Optional[NotificationPreference]: ...


class BadgeRepository(Repository[UserBadge], ABC):
    @abstractmethod
    def list_for_user(self, user_id: int) -> List[UserBadge]: ...


class UnitOfWork(ABC):
    """One business transaction: commit on normal exit, rollback on exception.

    ``with uow_factory() as uow:`` is the only way services touch storage, so
    multi-step operations (escrow settlement + trust update + state change)
    are atomic.
    """

    universities: UniversityRepository
    categories: CategoryRepository
    safe_points: SafePointRepository
    users: UserRepository
    items: ItemRepository
    rentals: RentalRepository
    payments: PaymentRepository
    reports: ConditionReportRepository
    claims: DamageClaimRepository
    reviews: ReviewRepository
    appeals: AppealRepository
    referrals: ReferralRepository
    handover_codes: HandoverCodeRepository
    losses: LossReportRepository
    favorites: FavoriteRepository
    messages: MessageRepository
    inbox: InboxRepository
    blackouts: BlackoutRepository
    user_reports: UserReportRepository
    blocks: BlockRepository
    audit: AuditRepository
    coupons: CouponRepository
    redemptions: CouponRedemptionRepository
    extensions: ExtensionRepository
    # phase 3
    questions: QuestionRepository
    wanted: WantedRepository
    saved_searches: SavedSearchRepository
    waitlist: WaitlistRepository
    tickets: TicketRepository
    ticket_messages: TicketMessageRepository
    item_views: ItemViewRepository
    preferences: PreferenceRepository
    badges: BadgeRepository

    def __enter__(self) -> "UnitOfWork":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        if exc_type is None:
            self.commit()
        else:
            self.rollback()
        return False  # never swallow the exception

    @abstractmethod
    def commit(self) -> None: ...

    @abstractmethod
    def rollback(self) -> None: ...
