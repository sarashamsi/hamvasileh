"""Advanced search on top of the catalog: filters, sorting, paging, quotes."""
from dataclasses import dataclass
from datetime import date
from typing import List, Optional, Set

from ..domain import pricing
from ..domain.enums import SortOrder
from ..utils import Page, normalize_fa, paginate
from .availability import AvailabilityService
from .catalog import CatalogService, ItemListing
from .common import get_category, get_item, get_verified_user
from .context import BaseService
from .favorites import FavoriteService


@dataclass(frozen=True)
class SearchFilters:
    query: str = ""
    category_id: Optional[int] = None
    include_subcategories: bool = True
    min_price: Optional[int] = None
    max_price: Optional[int] = None
    free_only: bool = False
    max_deposit: Optional[int] = None
    available_from: Optional[date] = None
    available_to: Optional[date] = None
    include_locked: bool = False
    sort: SortOrder = SortOrder.NEWEST
    page: int = 1
    per_page: int = 20


_SORT_KEYS = {
    SortOrder.NEWEST: (lambda l: -(l.item.id or 0)),
    SortOrder.PRICE_ASC: (lambda l: (l.item.daily_price, l.item.id)),
    SortOrder.PRICE_DESC: (lambda l: (-l.item.daily_price, l.item.id)),
    SortOrder.VALUE_ASC: (lambda l: (l.item.value, l.item.id)),
    SortOrder.VALUE_DESC: (lambda l: (-l.item.value, l.item.id)),
    SortOrder.OWNER_LEVEL: (lambda l: (-l.owner_level, l.item.id)),
    SortOrder.TITLE: (lambda l: (l.item.title, l.item.id)),
}


class SearchService(BaseService):
    def __init__(self, ctx, catalog: CatalogService, availability: AvailabilityService,
                 favorites: FavoriteService) -> None:
        super().__init__(ctx)
        self._catalog = catalog
        self._availability = availability
        self._favorites = favorites

    def search(self, user_id: int, f: SearchFilters = SearchFilters()) -> Page:
        base = self._catalog.search_items(user_id, "", None, f.include_locked)
        cats = self._category_ids(f.category_id, f.include_subcategories) \
            if f.category_id is not None else None
        q = normalize_fa(f.query)
        out: List[ItemListing] = []
        for listing in base:
            it = listing.item
            if q and q not in normalize_fa(it.title) and q not in normalize_fa(it.description):
                continue
            if cats is not None and it.category_id not in cats:
                continue
            if f.free_only and it.daily_price != 0:
                continue
            if f.min_price is not None and it.daily_price < f.min_price:
                continue
            if f.max_price is not None and it.daily_price > f.max_price:
                continue
            if f.max_deposit is not None and it.deposit_amount > f.max_deposit:
                continue
            if f.available_from and f.available_to and not self._availability.is_available(
                    it.id, f.available_from, f.available_to):
                continue
            out.append(listing)
        out.sort(key=_SORT_KEYS.get(f.sort, _SORT_KEYS[SortOrder.NEWEST]))
        return paginate(out, f.page, f.per_page)

    def suggestions(self, user_id: int, prefix: str, limit: int = 5) -> List[str]:
        """Autocomplete: titles that start with (or contain) ``prefix``."""
        p = normalize_fa(prefix)
        if not p:
            return []
        titles = [l.item.title for l in self._catalog.search_items(user_id, include_locked=True)]
        starts = [t for t in titles if normalize_fa(t).startswith(p)]
        contains = [t for t in titles if p in normalize_fa(t) and t not in starts]
        return list(dict.fromkeys(starts + contains))[:limit]

    def similar(self, user_id: int, item_id: int, limit: int = 5) -> List[ItemListing]:
        with self._uow() as uow:
            ref = get_item(uow, item_id)
        pool = [l for l in self._catalog.search_items(user_id) if l.item.id != item_id]

        def score(l: ItemListing) -> tuple:
            same_cat = l.item.category_id == ref.category_id and ref.category_id is not None
            words = set(normalize_fa(ref.title).split()) & set(normalize_fa(l.item.title).split())
            return (-int(same_cat), -len(words), abs(l.item.daily_price - ref.daily_price))

        return sorted(pool, key=score)[:limit]

    def popular(self, user_id: int, limit: int = 10) -> List[ItemListing]:
        """Most favorited / most rented items visible to the user."""
        listings = self._catalog.search_items(user_id)
        with self._uow() as uow:
            rentals = {l.item.id: len(uow.rentals.list_for_item(l.item.id)) for l in listings}
        return sorted(listings, key=lambda l: (-(rentals[l.item.id]
                                                 + self._favorites.popularity(l.item.id)),
                                               l.item.id))[:limit]

    def quote(self, user_id: int, item_id: int, start: date, end: date,
              coupon_discount: int = 0, insured: bool = False) -> pricing.Quote:
        s = self.ctx.settings
        with self._uow() as uow:
            get_verified_user(uow, user_id)
            item = get_item(uow, item_id)
        days = max(0, (end - start).days)
        premium = pricing.insurance_premium(item.value, s.insurance_premium_bps,
                                            s.insurance_min_premium) if insured else 0
        q = pricing.build_quote(item.daily_price, days, item.deposit_amount,
                                s.platform_fee_bps, s.weekly_discount_bps,
                                s.monthly_discount_bps, insurance=premium)
        if coupon_discount:
            d = min(coupon_discount, q.rent)
            q = pricing.Quote(q.days, q.gross_rent, q.duration_discount, d, q.rent - d,
                              q.deposit, q.insurance, pricing.platform_fee(q.rent - d,
                                                                           s.platform_fee_bps))
        return q

    def _category_ids(self, root: int, recursive: bool) -> Set[int]:
        with self._uow() as uow:
            get_category(uow, root)
            ids, stack = {root}, [root]
            while recursive and stack:
                for child in uow.categories.list_children(stack.pop()):
                    if child.id not in ids:
                        ids.add(child.id)
                        stack.append(child.id)
        return ids
