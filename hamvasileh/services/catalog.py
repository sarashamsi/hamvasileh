"""Categories, safe points, item listing and search (UC-04, UC-05)."""
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence

from ..domain.enums import ItemCondition, ItemStatus
from ..domain.models import Category, Item, SafePoint
from ..exceptions import NotFoundError, PermissionDeniedError, ValidationError
from .common import (get_admin, get_item, get_owned_item, get_user, get_verified_user,
                     require_positive_int)
from .context import BaseService
from .trust import TrustService


@dataclass(frozen=True)
class ItemListing:
    item: Item
    locked: bool          # above the searcher's trust cap
    owner_name: str
    owner_level: int


def _check_condition(condition) -> None:
    if not isinstance(condition, ItemCondition):
        raise ValidationError("وضعیت ظاهری وسیله نامعتبر است.")


class CatalogService(BaseService):
    def __init__(self, ctx, trust: TrustService) -> None:
        super().__init__(ctx)
        self._trust = trust

    # -- administration -------------------------------------------------
    def add_category(self, admin_id: int, name: str, parent_id: Optional[int] = None,
                     attributes_schema: Optional[Dict[str, Any]] = None) -> Category:
        if not name.strip():
            raise ValidationError("نام دسته الزامی است.")
        with self._uow() as uow:
            get_admin(uow, admin_id)
            if parent_id is not None and uow.categories.get(parent_id) is None:
                raise NotFoundError("دسته والد پیدا نشد.")
            cat = Category(name=name.strip(), parent_id=parent_id,
                           attributes_schema=dict(attributes_schema or {}))
            uow.categories.add(cat)
        return cat

    def add_safe_point(self, admin_id: int, university_id: int, name: str) -> SafePoint:
        if not name.strip():
            raise ValidationError("نام نقطه امن الزامی است.")
        with self._uow() as uow:
            get_admin(uow, admin_id)
            if uow.universities.get(university_id) is None:
                raise NotFoundError("دانشگاه پیدا نشد.")
            sp = SafePoint(university_id=university_id, name=name.strip())
            uow.safe_points.add(sp)
        return sp

    def list_safe_points(self, university_id: int) -> List[SafePoint]:
        with self._uow() as uow:
            return uow.safe_points.list_by_university(university_id)

    # -- items ----------------------------------------------------------
    def add_item(self, owner_id: int, title: str, daily_price: int, deposit_amount: int,
                 value: int, category_id: Optional[int] = None, description: str = "",
                 images: Sequence[str] = (), attributes: Optional[Dict[str, Any]] = None,
                 condition: ItemCondition = ItemCondition.GOOD,
                 location_note: str = "") -> Item:
        if not title or not title.strip():
            raise ValidationError("عنوان وسیله الزامی است.")
        require_positive_int(daily_price, "قیمت روزانه", allow_zero=True)  # 0 = free lending
        require_positive_int(deposit_amount, "مبلغ ودیعه", allow_zero=True)
        require_positive_int(value, "ارزش وسیله")
        if deposit_amount > value:
            raise ValidationError("ودیعه نمی‌تواند از ارزش وسیله بیشتر باشد.")
        _check_condition(condition)
        with self._uow() as uow:
            get_verified_user(uow, owner_id)
            if category_id is not None and uow.categories.get(category_id) is None:
                raise NotFoundError("دسته‌بندی پیدا نشد.")
            item = Item(owner_id=owner_id, title=title.strip(), daily_price=daily_price,
                        deposit_amount=deposit_amount, value=value, category_id=category_id,
                        description=description, images=list(images),
                        attributes=dict(attributes or {}), condition=condition,
                        location_note=location_note.strip()[:200],
                        created_at=self.ctx.clock.now())
            uow.items.add(item)
        return item

    def set_item_listed(self, owner_id: int, item_id: int, listed: bool) -> Item:
        with self._uow() as uow:
            item = get_item(uow, item_id)
            if item.owner_id != owner_id:
                raise PermissionDeniedError("فقط مالک می‌تواند آگهی را تغییر دهد.")
            item.status = ItemStatus.AVAILABLE if listed else ItemStatus.UNLISTED
            uow.items.update(item)
        return item

    def search_items(self, user_id: int, query: str = "", category_id: Optional[int] = None,
                     include_locked: bool = False) -> List[ItemListing]:
        """Items of the searcher's university, excluding own items. By default only
        items within the searcher's trust cap; ``include_locked`` also returns the
        higher-value ones flagged ``locked`` (upgrade incentive)."""
        with self._uow() as uow:
            user = get_verified_user(uow, user_id)
            level = self._trust.level_of(user)
            results: List[ItemListing] = []
            for item in uow.items.search(query, category_id):
                if item.owner_id == user.id:
                    continue
                owner = get_user(uow, item.owner_id)
                if owner.university_id != user.university_id:
                    continue
                locked = item.value > level.max_item_value
                if locked and not include_locked:
                    continue
                results.append(ItemListing(item, locked, owner.name,
                                           self._trust.level_of(owner).level))
        return results

    # -- phase 2 helpers --------------------------------------------------
    def update_item(self, owner_id: int, item_id: int, **changes) -> Item:
        """Edit title / description / prices / images of an own item."""
        allowed = {"title", "description", "daily_price", "deposit_amount", "value", "images",
                   "category_id", "attributes", "condition", "location_note"}
        unknown = set(changes) - allowed
        if unknown:
            raise ValidationError(f"فیلدهای نامعتبر: {', '.join(sorted(unknown))}")
        with self._uow() as uow:
            item = get_owned_item(uow, owner_id, item_id)
            for key, val in changes.items():
                if key in ("daily_price", "deposit_amount"):
                    require_positive_int(val, key, allow_zero=True)
                elif key == "value":
                    require_positive_int(val, "ارزش وسیله")
                elif key == "title" and not str(val).strip():
                    raise ValidationError("عنوان وسیله الزامی است.")
                elif key == "category_id" and val is not None and uow.categories.get(val) is None:
                    raise NotFoundError("دسته‌بندی پیدا نشد.")
                elif key == "condition":
                    _check_condition(val)
                setattr(item, key, list(val) if key == "images" else val)
            if item.deposit_amount > item.value:
                raise ValidationError("ودیعه نمی‌تواند از ارزش وسیله بیشتر باشد.")
            uow.items.update(item)
        return item

    def my_items(self, owner_id: int) -> List[Item]:
        with self._uow() as uow:
            get_user(uow, owner_id)
            return sorted(uow.items.list_by_owner(owner_id), key=lambda i: i.id)

    def get_item(self, item_id: int) -> Item:
        with self._uow() as uow:
            return get_item(uow, item_id)

    def list_categories(self) -> List[Category]:
        with self._uow() as uow:
            return sorted(uow.categories.list_all(), key=lambda c: c.id)

    def category_tree(self) -> Dict[Optional[int], List[Category]]:
        """parent_id -> children (``None`` key holds the roots)."""
        tree: Dict[Optional[int], List[Category]] = {}
        for c in self.list_categories():
            tree.setdefault(c.parent_id, []).append(c)
        return tree

    def category_path(self, category_id: int) -> List[str]:
        """Breadcrumb names from the root down to ``category_id``."""
        names: List[str] = []
        with self._uow() as uow:
            current = uow.categories.get(category_id)
            while current is not None and len(names) < 20:
                names.append(current.name)
                current = uow.categories.get(current.parent_id) if current.parent_id else None
        return list(reversed(names))

