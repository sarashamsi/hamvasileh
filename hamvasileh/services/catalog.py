"""Categories, safe points, item listing and search (UC-04, UC-05)."""
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence

from ..domain.enums import ItemStatus
from ..domain.models import Category, Item, SafePoint
from ..exceptions import NotFoundError, PermissionDeniedError, ValidationError
from .common import get_admin, get_item, get_user, get_verified_user, require_positive_int
from .context import BaseService
from .trust import TrustService


@dataclass(frozen=True)
class ItemListing:
    item: Item
    locked: bool          # above the searcher's trust cap
    owner_name: str
    owner_level: int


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
                 images: Sequence[str] = (), attributes: Optional[Dict[str, Any]] = None) -> Item:
        if not title or not title.strip():
            raise ValidationError("عنوان وسیله الزامی است.")
        require_positive_int(daily_price, "قیمت روزانه", allow_zero=True)  # 0 = free lending
        require_positive_int(deposit_amount, "مبلغ ودیعه", allow_zero=True)
        require_positive_int(value, "ارزش وسیله")
        if deposit_amount > value:
            raise ValidationError("ودیعه نمی‌تواند از ارزش وسیله بیشتر باشد.")
        with self._uow() as uow:
            get_verified_user(uow, owner_id)
            if category_id is not None and uow.categories.get(category_id) is None:
                raise NotFoundError("دسته‌بندی پیدا نشد.")
            item = Item(owner_id=owner_id, title=title.strip(), daily_price=daily_price,
                        deposit_amount=deposit_amount, value=value, category_id=category_id,
                        description=description, images=list(images),
                        attributes=dict(attributes or {}), created_at=self.ctx.clock.now())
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
