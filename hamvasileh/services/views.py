"""Listing views: "recently viewed", trending items and owner insights."""
from collections import Counter
from dataclasses import dataclass
from datetime import timedelta
from typing import List, Optional

from ..domain.models import Item, ItemView
from ..utils import percent
from .catalog import CatalogService, ItemListing
from .common import get_item, get_user
from .context import BaseService


@dataclass(frozen=True)
class ItemInsight:
    item_id: int
    title: str
    views: int
    unique_viewers: int
    favorites: int
    requests: int
    conversion: float        # % of unique viewers who sent a request


class ItemViewService(BaseService):
    def __init__(self, ctx, catalog: CatalogService) -> None:
        super().__init__(ctx)
        self._catalog = catalog

    def record(self, user_id: int, item_id: int) -> Optional[ItemView]:
        """Count a view; owners' own views and quick repeats are ignored."""
        window = self.ctx.settings.view_dedupe_window
        now = self._now()
        with self._uow() as uow:
            get_user(uow, user_id)
            item = get_item(uow, item_id)
            if item.owner_id == user_id:
                return None
            for v in uow.item_views.list_by_user(user_id):
                if v.item_id == item_id and v.created_at and now - v.created_at < window:
                    return None
            view = ItemView(item_id=item_id, user_id=user_id, created_at=now)
            uow.item_views.add(view)
        return view

    def recently_viewed(self, user_id: int, limit: Optional[int] = None) -> List[Item]:
        limit = limit or self.ctx.settings.recently_viewed_limit
        with self._uow() as uow:
            views = uow.item_views.list_by_user(user_id)
            seen, out = set(), []
            for v in views:
                if v.item_id in seen:
                    continue
                seen.add(v.item_id)
                item = uow.items.get(v.item_id)
                if item is not None:
                    out.append(item)
                if len(out) >= limit:
                    break
        return out

    def clear_history(self, user_id: int) -> int:
        with self._uow() as uow:
            views = uow.item_views.list_by_user(user_id)
            for v in views:
                uow.item_views.delete(v.id)
        return len(views)

    def view_count(self, item_id: int) -> int:
        with self._uow() as uow:
            return len(uow.item_views.list_for_item(item_id))

    def unique_viewers(self, item_id: int) -> int:
        with self._uow() as uow:
            return len({v.user_id for v in uow.item_views.list_for_item(item_id)})

    def trending(self, user_id: int, days: int = 7, limit: int = 10) -> List[ItemListing]:
        """Most viewed (last ``days``) listings visible to the user."""
        since = self._now() - timedelta(days=max(1, days))
        listings = {l.item.id: l for l in self._catalog.search_items(user_id)}
        with self._uow() as uow:
            counts = Counter(v.item_id for v in uow.item_views.list_all()
                             if v.item_id in listings and v.created_at and v.created_at >= since)
        ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
        return [listings[iid] for iid, _ in ranked[:limit]]

    def owner_insights(self, owner_id: int) -> List[ItemInsight]:
        with self._uow() as uow:
            get_user(uow, owner_id)
            out = []
            for item in sorted(uow.items.list_by_owner(owner_id), key=lambda i: i.id):
                views = uow.item_views.list_for_item(item.id)
                viewers = {v.user_id for v in views}
                requesters = {r.renter_id for r in uow.rentals.list_for_item(item.id)}
                out.append(ItemInsight(
                    item_id=item.id, title=item.title, views=len(views),
                    unique_viewers=len(viewers),
                    favorites=len(uow.favorites.list_for_item(item.id)),
                    requests=len(uow.rentals.list_for_item(item.id)),
                    conversion=percent(len(viewers & requesters), len(viewers))))
        return out
