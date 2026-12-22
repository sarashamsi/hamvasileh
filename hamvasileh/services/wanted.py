""""Wanted" board: students post what they are looking for, owners offer items.

New listings are matched against open wanted ads automatically, so the poster
is told as soon as someone on campus lists a matching item.
"""
from datetime import date
from typing import List, Optional

from ..domain.enums import ItemStatus, NotificationKind, WantedStatus
from ..domain.models import Item, WantedAd
from ..exceptions import (DuplicateError, InvalidStateError, NotFoundError,
                          PermissionDeniedError, ValidationError)
from .common import (get_owned_item, get_user, get_verified_user, require_positive_int,
                     require_same_university, require_text)
from .context import BaseService
from .matching import item_matches_text, overlap, price_ok, relevance, tokenize


class WantedService(BaseService):
    def post(self, user_id: int, title: str, description: str = "",
             max_daily_price: Optional[int] = None, needed_from: Optional[date] = None,
             needed_to: Optional[date] = None) -> WantedAd:
        title = require_text(title, "عنوان درخواست", 120)
        if max_daily_price is not None:
            require_positive_int(max_daily_price, "سقف قیمت روزانه", allow_zero=True)
        if needed_from and needed_to and needed_to <= needed_from:
            raise ValidationError("تاریخ پایان نیاز باید بعد از تاریخ شروع باشد.")
        if needed_to and needed_to < self._today():
            raise ValidationError("تاریخ نیاز نمی‌تواند در گذشته باشد.")
        with self._uow() as uow:
            user = get_verified_user(uow, user_id)
            open_ads = [w for w in uow.wanted.list_by_user(user_id) if w.is_open]
            if len(open_ads) >= self.ctx.settings.max_open_wanted_per_user:
                raise ValidationError("تعداد درخواست‌های باز شما به سقف مجاز رسیده است.")
            ad = WantedAd(user_id=user_id, university_id=user.university_id, title=title,
                          description=description.strip(), max_daily_price=max_daily_price,
                          needed_from=needed_from, needed_to=needed_to,
                          created_at=self._now())
            uow.wanted.add(ad)
        return ad

    def board(self, user_id: int, query: str = "") -> List[WantedAd]:
        """Open ads of the viewer's university (newest first), own ads excluded."""
        with self._uow() as uow:
            user = get_verified_user(uow, user_id)
            ads = [w for w in uow.wanted.list_open(user.university_id) if w.user_id != user_id]
        tokens = tokenize(query)
        if tokens:
            ads = [w for w in ads if overlap(tokens, tokenize(w.title + " " + w.description))]
        return ads

    def my_ads(self, user_id: int) -> List[WantedAd]:
        with self._uow() as uow:
            get_user(uow, user_id)
            return uow.wanted.list_by_user(user_id)

    def close(self, user_id: int, wanted_id: int, fulfilled: bool = False) -> WantedAd:
        with self._uow() as uow:
            ad = self._get(uow, wanted_id)
            if ad.user_id != user_id:
                raise PermissionDeniedError("فقط ثبت‌کنندهٔ درخواست می‌تواند آن را ببندد.")
            if not ad.is_open:
                raise InvalidStateError("این درخواست قبلاً بسته شده است.")
            ad.status = WantedStatus.FULFILLED if fulfilled else WantedStatus.CLOSED
            ad.closed_at = self._now()
            uow.wanted.update(ad)
        return ad

    def offer_item(self, owner_id: int, wanted_id: int, item_id: int) -> WantedAd:
        """An owner points the poster to one of their own listings."""
        with self._uow() as uow:
            ad = self._get(uow, wanted_id)
            if not ad.is_open:
                raise InvalidStateError("این درخواست دیگر باز نیست.")
            owner = get_verified_user(uow, owner_id)
            if ad.user_id == owner_id:
                raise ValidationError("نمی‌توانید به درخواست خودتان پیشنهاد دهید.")
            require_same_university(owner, get_user(uow, ad.user_id))
            item = get_owned_item(uow, owner_id, item_id)
            if item.status is not ItemStatus.AVAILABLE:
                raise ValidationError("فقط آگهی‌های فعال را می‌توان پیشنهاد داد.")
            if item.id in ad.offers:
                raise DuplicateError("این وسیله قبلاً پیشنهاد شده است.")
            ad.offers.append(item.id)
            uow.wanted.update(ad)
            title, owner_name = item.title, owner.name
        self._notify(ad.user_id, NotificationKind.WANTED_OFFER,
                     f"{owner_name} برای درخواست «{ad.title}» وسیلهٔ «{title}» را پیشنهاد داد.")
        return ad

    def offers(self, user_id: int, wanted_id: int) -> List[Item]:
        with self._uow() as uow:
            ad = self._get(uow, wanted_id)
            if ad.user_id != user_id:
                raise PermissionDeniedError("پیشنهادها فقط برای ثبت‌کنندهٔ درخواست قابل مشاهده است.")
            return [i for i in (uow.items.get(iid) for iid in ad.offers) if i is not None]

    def matches(self, user_id: int, wanted_id: int, limit: int = 10) -> List[Item]:
        """Listed items on campus that fit the ad, best match first."""
        with self._uow() as uow:
            ad = self._get(uow, wanted_id)
            if ad.user_id != user_id:
                raise PermissionDeniedError("فقط ثبت‌کنندهٔ درخواست این فهرست را می‌بیند.")
            items = [i for i in uow.items.search() if i.owner_id != user_id
                     and self._same_uni(uow, i, ad) and self.fits(ad, i)]
        return sorted(items, key=lambda i: (-relevance(i, ad.title), i.daily_price))[:limit]

    def notify_new_item(self, item: Item) -> int:
        """Called after a new listing; tells every open ad whose text matches."""
        with self._uow() as uow:
            owner = get_user(uow, item.owner_id)
            targets = [w for w in uow.wanted.list_open(owner.university_id)
                       if w.user_id != item.owner_id and self.fits(w, item)]
        for ad in targets:
            self._notify(ad.user_id, NotificationKind.WANTED_MATCH,
                         f"وسیله‌ای مطابق درخواست «{ad.title}» ثبت شد: «{item.title}».")
        return len(targets)

    def expire_old(self) -> List[int]:
        """Scheduler: close ads whose ``needed_to`` date has passed."""
        today, closed = self._today(), []
        with self._uow() as uow:
            for ad in uow.wanted.list_open(None):
                if ad.needed_to and ad.needed_to < today:
                    ad.status = WantedStatus.CLOSED
                    ad.closed_at = self._now()
                    uow.wanted.update(ad)
                    closed.append(ad.id)
        return closed

    # -- helpers -------------------------------------------------------------
    @staticmethod
    def fits(ad: WantedAd, item: Item) -> bool:
        if item.status is not ItemStatus.AVAILABLE:
            return False
        if not price_ok(item, ad.max_daily_price):
            return False
        return item_matches_text(item, ad.title)

    @staticmethod
    def _same_uni(uow, item: Item, ad: WantedAd) -> bool:
        owner = uow.users.get(item.owner_id)
        return owner is not None and owner.university_id == ad.university_id

    @staticmethod
    def _get(uow, wanted_id: int) -> WantedAd:
        ad = uow.wanted.get(wanted_id)
        if ad is None:
            raise NotFoundError("درخواست پیدا نشد.")
        return ad
