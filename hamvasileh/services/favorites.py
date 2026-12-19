"""Wish-list: users bookmark items and get notified when they become listed again."""
from typing import List

from ..domain.enums import NotificationKind
from ..domain.models import Favorite, Item
from ..exceptions import DuplicateError, NotFoundError, ValidationError
from .common import get_item, get_verified_user
from .context import BaseService


class FavoriteService(BaseService):
    def add(self, user_id: int, item_id: int) -> Favorite:
        with self._uow() as uow:
            get_verified_user(uow, user_id)
            item = get_item(uow, item_id)
            if item.owner_id == user_id:
                raise ValidationError("نمی‌توانید وسیلهٔ خودتان را نشان کنید.")
            if uow.favorites.find(user_id, item_id):
                raise DuplicateError("این وسیله قبلاً در فهرست علاقه‌مندی‌ها است.")
            fav = Favorite(user_id=user_id, item_id=item_id, created_at=self._now())
            uow.favorites.add(fav)
        return fav

    def remove(self, user_id: int, item_id: int) -> None:
        with self._uow() as uow:
            fav = uow.favorites.find(user_id, item_id)
            if fav is None:
                raise NotFoundError("این وسیله در فهرست علاقه‌مندی‌ها نیست.")
            uow.favorites.delete(fav.id)

    def toggle(self, user_id: int, item_id: int) -> bool:
        """Returns True when the item is now a favorite."""
        with self._uow() as uow:
            exists = uow.favorites.find(user_id, item_id) is not None
        if exists:
            self.remove(user_id, item_id)
            return False
        self.add(user_id, item_id)
        return True

    def list_items(self, user_id: int) -> List[Item]:
        with self._uow() as uow:
            get_verified_user(uow, user_id)
            favs = uow.favorites.list_for_user(user_id)
            return [i for i in (uow.items.get(f.item_id) for f in favs) if i is not None]

    def is_favorite(self, user_id: int, item_id: int) -> bool:
        with self._uow() as uow:
            return uow.favorites.find(user_id, item_id) is not None

    def popularity(self, item_id: int) -> int:
        with self._uow() as uow:
            return len(uow.favorites.list_for_item(item_id))

    def notify_relisted(self, item: Item) -> int:
        """Called when an owner re-lists an item; returns how many users were told."""
        with self._uow() as uow:
            fans = [f.user_id for f in uow.favorites.list_for_item(item.id)]
        self._notify_many(fans, NotificationKind.FAVORITE_AVAILABLE,
                          f"«{item.title}» که نشان کرده بودید دوباره قابل اجاره است.")
        return len(fans)
