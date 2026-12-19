"""Persistence contracts (ports). Services depend ONLY on these abstractions.

To attach a real database, implement these interfaces (e.g. with SQLAlchemy)
plus a ``UnitOfWork`` that owns one DB session/transaction, then pass the new
``uow_factory`` to ``build_platform``. No service code changes.
"""
from abc import ABC, abstractmethod
from datetime import date
from typing import Generic, List, Optional, Sequence, TypeVar

from ..domain.enums import ItemStatus, RentalStatus
from ..domain.models import (Category, ConditionReport, DamageClaim, Item, Payment, Rental,
                             Review, SafePoint, University, User)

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


class UniversityRepository(Repository[University], ABC):
    pass


class CategoryRepository(Repository[Category], ABC):
    pass


class SafePointRepository(Repository[SafePoint], ABC):
    @abstractmethod
    def list_by_university(self, university_id: int) -> List[SafePoint]: ...


class UserRepository(Repository[User], ABC):
    @abstractmethod
    def get_by_mobile(self, mobile: str) -> Optional[User]: ...

    @abstractmethod
    def get_by_student_no(self, student_no: str) -> Optional[User]: ...


class ItemRepository(Repository[Item], ABC):
    @abstractmethod
    def search(self, query: str = "", category_id: Optional[int] = None,
               status: Optional[ItemStatus] = ItemStatus.AVAILABLE) -> List[Item]: ...


class RentalRepository(Repository[Rental], ABC):
    @abstractmethod
    def list_overlapping(self, item_id: int, start: date, end: date,
                         statuses: Sequence[RentalStatus]) -> List[Rental]: ...

    @abstractmethod
    def list_by_statuses(self, statuses: Sequence[RentalStatus]) -> List[Rental]: ...

    @abstractmethod
    def list_for_user(self, user_id: int) -> List[Rental]: ...


class PaymentRepository(Repository[Payment], ABC):
    @abstractmethod
    def list_for_rental(self, rental_id: int) -> List[Payment]: ...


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
