"""Saved searches with alerts when a new matching item is listed."""
from typing import List, Optional

from ..domain.enums import ItemStatus, NotificationKind
from ..domain.models import Item, SavedSearch
from ..exceptions import NotFoundError, PermissionDeniedError, ValidationError
from ..utils import Page
from .common import get_category, get_user, get_verified_user, require_positive_int, require_text
from .context import BaseService
from .matching import item_matches_text, price_ok
from .search import SearchFilters, SearchService


class SavedSearchService(BaseService):
    def __init__(self, ctx, search: SearchService) -> None:
        super().__init__(ctx)
        self._search = search

    def save(self, user_id: int, name: str, query: str = "", category_id: Optional[int] = None,
             max_price: Optional[int] = None, free_only: bool = False,
             alerts: bool = True) -> SavedSearch:
        name = require_text(name, "نام جست‌وجو", 60)
        if max_price is not None:
            require_positive_int(max_price, "سقف قیمت", allow_zero=True)
        if not (query.strip() or category_id is not None or max_price is not None or free_only):
            raise ValidationError("حداقل یک شرط جست‌وجو لازم است.")
        with self._uow() as uow:
            get_verified_user(uow, user_id)
            if category_id is not None:
                get_category(uow, category_id)
            if len(uow.saved_searches.list_for_user(user_id)) >= self.ctx.settings.max_saved_searches:
                raise ValidationError("تعداد جست‌وجوهای ذخیره‌شده به سقف مجاز رسیده است.")
            saved = SavedSearch(user_id=user_id, name=name, query=query.strip(),
                                category_id=category_id, max_price=max_price,
                                free_only=free_only, alerts=alerts, created_at=self._now())
            uow.saved_searches.add(saved)
        return saved

    def list(self, user_id: int) -> List[SavedSearch]:
        with self._uow() as uow:
            get_user(uow, user_id)
            return uow.saved_searches.list_for_user(user_id)

    def delete(self, user_id: int, saved_id: int) -> None:
        with self._uow() as uow:
            uow.saved_searches.delete(self._own(uow, user_id, saved_id).id)

    def set_alerts(self, user_id: int, saved_id: int, enabled: bool) -> SavedSearch:
        with self._uow() as uow:
            saved = self._own(uow, user_id, saved_id)
            saved.alerts = enabled
            uow.saved_searches.update(saved)
        return saved

    def run(self, user_id: int, saved_id: int, page: int = 1) -> Page:
        with self._uow() as uow:
            saved = self._own(uow, user_id, saved_id)
        return self._search.search(user_id, self.to_filters(saved, page))

    def notify_new_item(self, item: Item) -> int:
        """Alert every subscribed user of the owner's university whose saved
        search matches the new listing. Returns how many alerts were sent."""
        if item.status is not ItemStatus.AVAILABLE:
            return 0
        alerted: List[SavedSearch] = []
        with self._uow() as uow:
            owner = get_user(uow, item.owner_id)
            for saved in uow.saved_searches.list_alerting():
                if saved.user_id == item.owner_id:
                    continue
                user = uow.users.get(saved.user_id)
                if user is None or user.university_id != owner.university_id:
                    continue
                if not self.matches(saved, item):
                    continue
                saved.match_count += 1
                saved.last_alert_at = self._now()
                uow.saved_searches.update(saved)
                alerted.append(saved)
        for saved in alerted:
            self._notify(saved.user_id, NotificationKind.SAVED_SEARCH_MATCH,
                         f"آگهی تازه برای جست‌وجوی «{saved.name}»: «{item.title}».")
        return len(alerted)

    # -- helpers --------------------------------------------------------------
    def matches(self, saved: SavedSearch, item: Item) -> bool:
        if not price_ok(item, saved.max_price, saved.free_only):
            return False
        if saved.category_id is not None:
            allowed = self._search._category_ids(saved.category_id, True)
            if item.category_id not in allowed:
                return False
        return item_matches_text(item, saved.query)

    @staticmethod
    def to_filters(saved: SavedSearch, page: int = 1) -> SearchFilters:
        return SearchFilters(query=saved.query, category_id=saved.category_id,
                             max_price=saved.max_price, free_only=saved.free_only, page=page)

    @staticmethod
    def _own(uow, user_id: int, saved_id: int) -> SavedSearch:
        saved = uow.saved_searches.get(saved_id)
        if saved is None:
            raise NotFoundError("جست‌وجوی ذخیره‌شده پیدا نشد.")
        if saved.user_id != user_id:
            raise PermissionDeniedError("این جست‌وجو متعلق به شما نیست.")
        return saved
