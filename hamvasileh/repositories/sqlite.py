"""SQLite implementation of the persistence ports (standard library only).

Every table has the shape ``(id INTEGER PRIMARY KEY, data TEXT)`` where
``data`` is the JSON form of the domain dataclass (see ``serialization``).
Hot lookups (mobile number, rental id, item id, ...) use expression indexes on
``json_extract`` so they stay fast while the schema needs no migrations.

Transactions: a unit of work maps to a SAVEPOINT, so nested units of work are
safe - only the outermost one really commits, and an inner failure rolls back
just its own changes, exactly like the in-memory snapshot implementation.

    from hamvasileh.repositories.sqlite import sqlite_uow_factory
    platform = build_platform(uow_factory=sqlite_uow_factory("hamvasileh.db"))
"""
from __future__ import annotations

import os
import sqlite3
import threading
import weakref
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple, Type

from ..domain import models as m
from ..exceptions import NotFoundError
from . import base, memory
from .serialization import dumps, loads

SCHEMA_VERSION = 1


class SqliteDatabase:
    """Owns the connection, the schema and the savepoint stack."""

    def __init__(self, path: str = ":memory:") -> None:
        self.path = path
        if path != ":memory:":
            folder = os.path.dirname(os.path.abspath(path))
            os.makedirs(folder, exist_ok=True)
        self.conn = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._finalizer = weakref.finalize(self, self.conn.close)
        self.lock = threading.RLock()
        self._depth = 0
        self._tables: set = set()
        self._indexes: set = set()
        if path != ":memory:":
            self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self._init_meta()

    # -- schema -----------------------------------------------------------
    def _init_meta(self) -> None:
        self.conn.execute("CREATE TABLE IF NOT EXISTS _meta (key TEXT PRIMARY KEY, value TEXT)")
        if self.get_meta("schema_version") is None:
            self.set_meta("schema_version", str(SCHEMA_VERSION))

    def get_meta(self, key: str) -> Optional[str]:
        row = self.conn.execute("SELECT value FROM _meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def set_meta(self, key: str, value: str) -> None:
        self.conn.execute("INSERT INTO _meta(key, value) VALUES(?, ?) "
                          "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))

    def ensure_table(self, name: str) -> None:
        if name in self._tables:
            return
        self.conn.execute(f'CREATE TABLE IF NOT EXISTS "{name}" '
                          "(id INTEGER PRIMARY KEY AUTOINCREMENT, data TEXT NOT NULL)")
        self._tables.add(name)

    def ensure_index(self, table: str, field: str) -> None:
        key = (table, field)
        if key in self._indexes:
            return
        self.ensure_table(table)
        self.conn.execute(f'CREATE INDEX IF NOT EXISTS "ix_{table}_{field}" ON "{table}" '
                          f"(json_extract(data, '$.{field}'))")
        self._indexes.add(key)

    def table_names(self) -> List[str]:
        rows = self.conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' "
                                 "AND name NOT LIKE 'sqlite_%' AND name != '_meta' "
                                 "ORDER BY name").fetchall()
        return [r["name"] for r in rows]

    def row_counts(self) -> Dict[str, int]:
        return {t: self.conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
                for t in self.table_names()}

    # -- transactions (savepoint stack) -------------------------------------
    def begin(self) -> None:
        self.lock.acquire()
        self._depth += 1
        self.conn.execute(f"SAVEPOINT uow_{self._depth}")

    def commit(self) -> None:
        try:
            self.conn.execute(f"RELEASE SAVEPOINT uow_{self._depth}")
        finally:
            self._depth -= 1
            self.lock.release()

    def rollback(self) -> None:
        try:
            self.conn.execute(f"ROLLBACK TO SAVEPOINT uow_{self._depth}")
            self.conn.execute(f"RELEASE SAVEPOINT uow_{self._depth}")
        finally:
            self._depth -= 1
            self.lock.release()

    @property
    def in_transaction(self) -> bool:
        return self._depth > 0

    # -- maintenance --------------------------------------------------------
    def backup_to(self, target_path: str) -> str:
        """Online copy of the whole database (safe while the app runs)."""
        with self.lock:
            target = sqlite3.connect(target_path)
            try:
                self.conn.backup(target)
            finally:
                target.close()
        return target_path

    def vacuum(self) -> None:
        with self.lock:
            if not self.in_transaction:
                self.conn.execute("VACUUM")

    def integrity_ok(self) -> bool:
        return self.conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"

    def close(self) -> None:
        self._finalizer()


class _SqliteRepo:
    """Generic storage primitives. Concrete repositories also inherit the
    in-memory class, whose query methods are written only in terms of
    ``_where`` / ``_first`` and therefore work unchanged on SQLite."""

    # ``table_name`` deliberately comes from the in-memory class later in the MRO
    table_name: str
    model: Type[Any] = object
    indexed: Tuple[str, ...] = ()

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db
        db.ensure_table(self.table_name)
        for field in self.indexed:
            db.ensure_index(self.table_name, field)

    # -- row helpers -----------------------------------------------------------
    def _decode(self, row) -> Any:
        entity = loads(self.model, row["data"])
        entity.id = row["id"]
        return entity

    def _rows_iter(self, sql: str = "", params: tuple = ()) -> Iterator[Any]:
        query = f'SELECT id, data FROM "{self.table_name}" {sql} ORDER BY id'
        for row in self._db.conn.execute(query, params):
            yield self._decode(row)

    def _by_field(self, field: str, value: Any) -> List[Any]:
        """Indexed equality lookup on a top-level JSON field."""
        return list(self._rows_iter(f"WHERE json_extract(data, '$.{field}') = ?", (value,)))

    # -- Repository contract ----------------------------------------------------
    def get(self, entity_id: Optional[int]) -> Optional[Any]:
        if entity_id is None:
            return None
        row = self._db.conn.execute(f'SELECT id, data FROM "{self.table_name}" WHERE id = ?',
                                    (entity_id,)).fetchone()
        return self._decode(row) if row else None

    def add(self, entity: Any) -> Any:
        entity.id = None
        cur = self._db.conn.execute(f'INSERT INTO "{self.table_name}"(data) VALUES(?)',
                                    (dumps(entity),))
        entity.id = cur.lastrowid
        return entity

    def update(self, entity: Any) -> Any:
        cur = self._db.conn.execute(f'UPDATE "{self.table_name}" SET data = ? WHERE id = ?',
                                    (dumps(entity), entity.id))
        if cur.rowcount == 0:
            raise NotFoundError("رکورد برای به‌روزرسانی پیدا نشد.")
        return entity

    def list_all(self) -> List[Any]:
        return list(self._rows_iter())

    def delete(self, entity_id: int) -> None:
        cur = self._db.conn.execute(f'DELETE FROM "{self.table_name}" WHERE id = ?', (entity_id,))
        if cur.rowcount == 0:
            raise NotFoundError("رکورد برای حذف پیدا نشد.")

    def count(self) -> int:
        return self._db.conn.execute(f'SELECT COUNT(*) FROM "{self.table_name}"').fetchone()[0]

    def _where(self, predicate: Callable[[Any], bool]) -> List[Any]:
        return [e for e in self._rows_iter() if predicate(e)]

    def _first(self, predicate: Callable[[Any], bool]) -> Optional[Any]:
        for e in self._rows_iter():
            if predicate(e):
                return e
        return None


# ---------------------------------------------------------------------------
# concrete repositories (indexed overrides for the hottest lookups)
# ---------------------------------------------------------------------------
class SqliteUserRepository(_SqliteRepo, memory.InMemoryUserRepository):
    model, indexed = m.User, ("mobile", "student_no", "university_id")

    def get_by_mobile(self, mobile: str) -> Optional[m.User]:
        found = self._by_field("mobile", mobile)
        return found[0] if found else None

    def get_by_student_no(self, student_no: str) -> Optional[m.User]:
        found = self._by_field("student_no", student_no) if student_no is not None else []
        return found[0] if found else None

    def list_by_university(self, university_id: int) -> List[m.User]:
        return self._by_field("university_id", university_id)


class SqliteItemRepository(_SqliteRepo, memory.InMemoryItemRepository):
    model, indexed = m.Item, ("owner_id",)

    def list_by_owner(self, owner_id: int) -> List[m.Item]:
        return self._by_field("owner_id", owner_id)


class SqliteRentalRepository(_SqliteRepo, memory.InMemoryRentalRepository):
    model, indexed = m.Rental, ("item_id", "renter_id", "owner_id", "status")

    def list_for_item(self, item_id: int) -> List[m.Rental]:
        return self._by_field("item_id", item_id)

    def list_for_user(self, user_id: int) -> List[m.Rental]:
        return list(self._rows_iter("WHERE json_extract(data, '$.renter_id') = ? "
                                    "OR json_extract(data, '$.owner_id') = ?",
                                    (user_id, user_id)))

    def list_by_statuses(self, statuses) -> List[m.Rental]:
        values = [s.value for s in statuses]
        if not values:
            return []
        marks = ",".join("?" * len(values))
        return list(self._rows_iter(f"WHERE json_extract(data, '$.status') IN ({marks})",
                                    tuple(values)))


class SqlitePaymentRepository(_SqliteRepo, memory.InMemoryPaymentRepository):
    model, indexed = m.Payment, ("rental_id", "user_id")

    def list_for_rental(self, rental_id: int) -> List[m.Payment]:
        return self._by_field("rental_id", rental_id)

    def list_for_user(self, user_id: int) -> List[m.Payment]:
        return self._by_field("user_id", user_id)


class SqliteInboxRepository(_SqliteRepo, memory.InMemoryInboxRepository):
    model, indexed = m.InboxEntry, ("user_id",)


class SqliteAuditRepository(_SqliteRepo, memory.InMemoryAuditRepository):
    model, indexed = m.AuditEntry, ("entity_id",)


def _plain(memory_cls: type, model: type, name: str) -> type:
    """SQLite twin of an in-memory repository that needs no custom SQL."""
    return type(name, (_SqliteRepo, memory_cls), {"model": model})


# attribute on the unit of work -> repository class
_REPOS: Dict[str, type] = {
    "universities": _plain(memory.InMemoryUniversityRepository, m.University, "SqliteUniversityRepository"),
    "categories": _plain(memory.InMemoryCategoryRepository, m.Category, "SqliteCategoryRepository"),
    "safe_points": _plain(memory.InMemorySafePointRepository, m.SafePoint, "SqliteSafePointRepository"),
    "users": SqliteUserRepository,
    "items": SqliteItemRepository,
    "rentals": SqliteRentalRepository,
    "payments": SqlitePaymentRepository,
    "reports": _plain(memory.InMemoryConditionReportRepository, m.ConditionReport, "SqliteConditionReportRepository"),
    "claims": _plain(memory.InMemoryDamageClaimRepository, m.DamageClaim, "SqliteDamageClaimRepository"),
    "reviews": _plain(memory.InMemoryReviewRepository, m.Review, "SqliteReviewRepository"),
    "appeals": _plain(memory.InMemoryAppealRepository, m.Appeal, "SqliteAppealRepository"),
    "referrals": _plain(memory.InMemoryReferralRepository, m.Referral, "SqliteReferralRepository"),
    "handover_codes": _plain(memory.InMemoryHandoverCodeRepository, m.HandoverCode, "SqliteHandoverCodeRepository"),
    "losses": _plain(memory.InMemoryLossReportRepository, m.LossReport, "SqliteLossReportRepository"),
    "favorites": _plain(memory.InMemoryFavoriteRepository, m.Favorite, "SqliteFavoriteRepository"),
    "messages": _plain(memory.InMemoryMessageRepository, m.Message, "SqliteMessageRepository"),
    "inbox": SqliteInboxRepository,
    "blackouts": _plain(memory.InMemoryBlackoutRepository, m.Blackout, "SqliteBlackoutRepository"),
    "user_reports": _plain(memory.InMemoryUserReportRepository, m.UserReport, "SqliteUserReportRepository"),
    "blocks": _plain(memory.InMemoryBlockRepository, m.Block, "SqliteBlockRepository"),
    "audit": SqliteAuditRepository,
    "coupons": _plain(memory.InMemoryCouponRepository, m.Coupon, "SqliteCouponRepository"),
    "redemptions": _plain(memory.InMemoryCouponRedemptionRepository, m.CouponRedemption, "SqliteCouponRedemptionRepository"),
    "extensions": _plain(memory.InMemoryExtensionRepository, m.ExtensionRequest, "SqliteExtensionRepository"),
    "questions": _plain(memory.InMemoryQuestionRepository, m.Question, "SqliteQuestionRepository"),
    "wanted": _plain(memory.InMemoryWantedRepository, m.WantedAd, "SqliteWantedRepository"),
    "saved_searches": _plain(memory.InMemorySavedSearchRepository, m.SavedSearch, "SqliteSavedSearchRepository"),
    "waitlist": _plain(memory.InMemoryWaitlistRepository, m.WaitlistEntry, "SqliteWaitlistRepository"),
    "tickets": _plain(memory.InMemoryTicketRepository, m.SupportTicket, "SqliteTicketRepository"),
    "ticket_messages": _plain(memory.InMemoryTicketMessageRepository, m.TicketMessage, "SqliteTicketMessageRepository"),
    "item_views": _plain(memory.InMemoryItemViewRepository, m.ItemView, "SqliteItemViewRepository"),
    "preferences": _plain(memory.InMemoryPreferenceRepository, m.NotificationPreference, "SqlitePreferenceRepository"),
    "badges": _plain(memory.InMemoryBadgeRepository, m.UserBadge, "SqliteBadgeRepository"),
}


class SqliteUnitOfWork(base.UnitOfWork):
    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db
        for attr, repo_cls in _REPOS.items():
            setattr(self, attr, repo_cls(db))

    def __enter__(self) -> "SqliteUnitOfWork":
        self._db.begin()
        return self

    def commit(self) -> None:
        self._db.commit()

    def rollback(self) -> None:
        self._db.rollback()


def sqlite_uow_factory(path: str = ":memory:") -> Callable[[], SqliteUnitOfWork]:
    """Ready-made ``uow_factory`` for :func:`hamvasileh.container.build_platform`.
    The database object is exposed as ``factory.database`` for maintenance."""
    db = SqliteDatabase(path)

    def factory() -> SqliteUnitOfWork:
        return SqliteUnitOfWork(db)

    factory.database = db  # type: ignore[attr-defined]
    return factory


def repository_names() -> List[str]:
    return sorted(_REPOS)
