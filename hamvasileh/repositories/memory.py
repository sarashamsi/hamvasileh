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
from ..domain.models import (Category, ConditionReport, DamageClaim, Item, Payment, Rental,
                             Review, SafePoint, University, User)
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

    def _where(self, predicate: Callable[[T], bool]) -> List[T]:
        return [copy.deepcopy(r) for r in self._rows().values() if predicate(r)]

    def _first(self, predicate: Callable[[T], bool]) -> Optional[T]:
        found = self._where(predicate)
        return found[0] if found else None


class InMemoryUniversityRepository(_MemoryRepo[University], base.UniversityRepository):
    table_name = "universities"


class InMemoryCategoryRepository(_MemoryRepo[Category], base.CategoryRepository):
    table_name = "categories"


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


class InMemoryPaymentRepository(_MemoryRepo[Payment], base.PaymentRepository):
    table_name = "payments"

    def list_for_rental(self, rental_id: int) -> List[Payment]:
        return self._where(lambda p: p.rental_id == rental_id)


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

    def __enter__(self) -> "InMemoryUnitOfWork":
        self._snapshot = self._db.snapshot()
        return self

    def commit(self) -> None:
        self._snapshot = None

    def rollback(self) -> None:
        if self._snapshot is not None:
            self._db.restore(self._snapshot)
            self._snapshot = None
