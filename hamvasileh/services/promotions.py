"""Discount coupons. The discount is taken off the rent (the fee is then
computed on the discounted rent); the deposit is never discounted."""
import re
from datetime import datetime
from typing import List, Optional

from ..domain import pricing
from ..domain.enums import CouponKind
from ..domain.enums import RentalStatus as S
from ..domain.models import Coupon, CouponRedemption, Rental
from ..exceptions import CouponError, DuplicateError, NotFoundError
from .common import get_admin, get_rental, require_positive_int, require_renter
from .context import BaseService

_CODE_RE = re.compile(r"^[A-Z0-9_-]{3,20}$")


class PromotionService(BaseService):
    # -- admin ----------------------------------------------------------------
    def create_coupon(self, admin_id: int, code: str, kind: CouponKind, value: int,
                      max_uses: int = 0, per_user_limit: int = 1, min_rent: int = 0,
                      max_discount: int = 0, valid_from: Optional[datetime] = None,
                      valid_until: Optional[datetime] = None) -> Coupon:
        code = (code or "").strip().upper()
        if not _CODE_RE.match(code):
            raise CouponError("کد تخفیف باید ۳ تا ۲۰ نویسهٔ انگلیسی یا عدد باشد.")
        if not isinstance(kind, CouponKind):
            raise CouponError("نوع کد تخفیف نامعتبر است.")
        require_positive_int(value, "مقدار تخفیف")
        if kind is CouponKind.PERCENT and value > 100:
            raise CouponError("درصد تخفیف نمی‌تواند بیشتر از ۱۰۰ باشد.")
        for v, label in ((max_uses, "سقف استفاده"), (min_rent, "حداقل مبلغ"),
                         (max_discount, "سقف تخفیف")):
            require_positive_int(v, label, allow_zero=True)
        require_positive_int(per_user_limit, "سقف استفادهٔ هر کاربر")
        if valid_from and valid_until and valid_until <= valid_from:
            raise CouponError("بازهٔ اعتبار کد تخفیف نامعتبر است.")
        with self._uow() as uow:
            get_admin(uow, admin_id)
            if uow.coupons.get_by_code(code):
                raise DuplicateError("این کد تخفیف قبلاً ساخته شده است.")
            coupon = Coupon(code=code, kind=kind, value=value, max_uses=max_uses,
                            per_user_limit=per_user_limit, min_rent=min_rent,
                            max_discount=max_discount, valid_from=valid_from,
                            valid_until=valid_until, created_by=admin_id)
            uow.coupons.add(coupon)
        return coupon

    def set_active(self, admin_id: int, code: str, active: bool) -> Coupon:
        with self._uow() as uow:
            get_admin(uow, admin_id)
            coupon = self._get(uow, code)
            coupon.active = active
            uow.coupons.update(coupon)
        return coupon

    def list_coupons(self, admin_id: int) -> List[Coupon]:
        with self._uow() as uow:
            get_admin(uow, admin_id)
            return uow.coupons.list_all()

    # -- renter ---------------------------------------------------------------
    def preview(self, user_id: int, code: str, rent: int) -> int:
        """Discount the code would give on ``rent`` (raises when unusable)."""
        with self._uow() as uow:
            coupon = self._get(uow, code)
            self._check_usable(uow, coupon, user_id)
        return self._discount(coupon, rent)

    def apply(self, renter_id: int, rental_id: int, code: str) -> Rental:
        with self._uow() as uow:
            rental = get_rental(uow, rental_id)
            require_renter(rental, renter_id, "استفاده از کد تخفیف")
            rental.require_status(S.SUBMITTED, S.AWAITING_PAYMENT)
            if rental.coupon_code:
                raise CouponError("برای این اجاره قبلاً کد تخفیف ثبت شده است.")
            coupon = self._get(uow, code)
            self._check_usable(uow, coupon, renter_id)
            discount = self._discount(coupon, rental.rent_amount)
            if discount <= 0:
                raise CouponError("این کد برای مبلغ این اجاره قابل استفاده نیست.")
            rental.rent_amount -= discount
            rental.discount_amount, rental.coupon_code = discount, coupon.code
            coupon.used_count += 1
            uow.coupons.update(coupon)
            uow.redemptions.add(CouponRedemption(coupon_id=coupon.id, user_id=renter_id,
                                                 rental_id=rental.id, discount=discount,
                                                 created_at=self._now()))
            uow.rentals.update(rental)
        return rental

    def remove(self, renter_id: int, rental_id: int) -> Rental:
        with self._uow() as uow:
            rental = get_rental(uow, rental_id)
            require_renter(rental, renter_id, "حذف کد تخفیف")
            rental.require_status(S.SUBMITTED, S.AWAITING_PAYMENT)
            red = uow.redemptions.get_by_rental(rental.id)
            if red is None:
                raise NotFoundError("کد تخفیفی روی این اجاره ثبت نشده است.")
            coupon = uow.coupons.get(red.coupon_id)
            coupon.used_count = max(0, coupon.used_count - 1)
            uow.coupons.update(coupon)
            uow.redemptions.delete(red.id)
            rental.rent_amount += rental.discount_amount
            rental.discount_amount, rental.coupon_code = 0, ""
            uow.rentals.update(rental)
        return rental

    # -- helpers --------------------------------------------------------------
    @staticmethod
    def _get(uow, code: str) -> Coupon:
        coupon = uow.coupons.get_by_code(code or "")
        if coupon is None:
            raise CouponError("کد تخفیف نامعتبر است.")
        return coupon

    def _check_usable(self, uow, coupon: Coupon, user_id: int) -> None:
        if not coupon.is_valid_at(self._now()):
            raise CouponError("کد تخفیف منقضی، غیرفعال یا تمام‌شده است.")
        used = len(uow.redemptions.list_for_user(user_id, coupon.id))
        if used >= coupon.per_user_limit:
            raise CouponError("سقف استفادهٔ شما از این کد تخفیف پر شده است.")

    @staticmethod
    def _discount(coupon: Coupon, rent: int) -> int:
        return pricing.coupon_discount(rent, pricing.CouponTerms(
            coupon.kind.value, coupon.value, coupon.min_rent, coupon.max_discount))
