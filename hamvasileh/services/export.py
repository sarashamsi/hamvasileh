"""CSV exports for admins and a personal-data export for users."""
import csv
import io
import json
from dataclasses import asdict, is_dataclass
from datetime import date, datetime
from enum import Enum
from typing import Any, Iterable, List, Sequence

from .common import get_admin, get_user
from .context import BaseService

RENTAL_COLUMNS = ("id", "item_id", "renter_id", "owner_id", "start_date", "end_date", "status",
                  "rent_amount", "deposit_amount", "platform_fee", "damage_amount", "late_fee",
                  "insurance_premium", "discount_amount", "created_at", "settled_at")
PAYMENT_COLUMNS = ("id", "rental_id", "type", "amount", "status", "user_id", "gateway_ref",
                   "created_at")


def _plain(value: Any) -> Any:
    """JSON/CSV friendly representation of enums, dates and dataclasses."""
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if is_dataclass(value):
        return {k: _plain(v) for k, v in asdict(value).items()}
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def to_csv(rows: Iterable[Any], columns: Sequence[str]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(columns)
    for row in rows:
        writer.writerow(["" if getattr(row, c, None) is None else _plain(getattr(row, c))
                         for c in columns])
    return buf.getvalue()


class ExportService(BaseService):
    def rentals_csv(self, admin_id: int) -> str:
        with self._uow() as uow:
            get_admin(uow, admin_id)
            rows = sorted(uow.rentals.list_all(), key=lambda r: r.id)
        return to_csv(rows, RENTAL_COLUMNS)

    def payments_csv(self, admin_id: int) -> str:
        with self._uow() as uow:
            get_admin(uow, admin_id)
            rows = sorted(uow.payments.list_all(), key=lambda p: p.id)
        return to_csv(rows, PAYMENT_COLUMNS)

    def my_data(self, user_id: int) -> str:
        """Everything the platform stores about the user, as JSON (data portability)."""
        with self._uow() as uow:
            user = get_user(uow, user_id)
            data = {
                "user": _plain(user),
                "items": _plain(uow.items.list_by_owner(user_id)),
                "rentals": _plain(uow.rentals.list_for_user(user_id)),
                "payments": _plain(uow.payments.list_for_user(user_id)),
                "reviews_received": _plain(uow.reviews.list_for_reviewee(user_id)),
                "favorites": _plain(uow.favorites.list_for_user(user_id)),
                "inbox": _plain(uow.inbox.list_for_user(user_id)),
            }
        return json.dumps(data, ensure_ascii=False, indent=2)

    @staticmethod
    def parse_csv(text: str) -> List[dict]:
        return list(csv.DictReader(io.StringIO(text)))
