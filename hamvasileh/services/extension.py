"""Extending an ongoing rental: renter asks, owner decides, extra rent is
charged into the same escrow."""
from datetime import date
from typing import List

from ..domain import pricing
from ..domain.enums import ExtensionStatus, NotificationKind
from ..domain.enums import RentalStatus as S
from ..domain.models import ExtensionRequest, Rental
from ..exceptions import (DateConflictError, InvalidStateError, NotFoundError,
                          PaymentFailedError, ValidationError)
from ..utils import fmt_jalali, fmt_rial
from .availability import BOOKED
from .common import get_item, get_rental, require_owner, require_party, require_renter
from .context import BaseService
from .escrow import EscrowService


class ExtensionService(BaseService):
    def __init__(self, ctx, escrow: EscrowService) -> None:
        super().__init__(ctx)
        self._escrow = escrow

    def request(self, renter_id: int, rental_id: int, new_end_date: date,
                note: str = "") -> ExtensionRequest:
        s = self.ctx.settings
        with self._uow() as uow:
            rental = get_rental(uow, rental_id)
            require_renter(rental, renter_id, "درخواست تمدید")
            rental.require_status(S.IN_RENTAL)
            if not isinstance(new_end_date, date) or new_end_date <= rental.end_date:
                raise ValidationError("تاریخ پایان جدید باید بعد از تاریخ پایان فعلی باشد.")
            if (new_end_date - rental.start_date).days > s.max_rental_days:
                raise ValidationError(f"مدت کل اجاره نمی‌تواند بیشتر از {s.max_rental_days} روز باشد.")
            if rental.extension_count >= s.max_extensions:
                raise InvalidStateError("سقف دفعات تمدید این اجاره پر شده است.")
            if any(e.status is ExtensionStatus.PENDING
                   for e in uow.extensions.list_for_rental(rental.id)):
                raise InvalidStateError("یک درخواست تمدید در انتظار پاسخ وجود دارد.")
            self._check_free(uow, rental, new_end_date)
            item = get_item(uow, rental.item_id)
            extra = pricing.rent_for(item.daily_price, (new_end_date - rental.end_date).days)
            ext = ExtensionRequest(rental_id=rental.id, requested_by=renter_id,
                                   new_end_date=new_end_date, extra_rent=extra, note=note,
                                   created_at=self._now())
            uow.extensions.add(ext)
        self._notify(rental.owner_id, NotificationKind.EXTENSION_REQUESTED,
                     f"مستأجر تمدید تا {fmt_jalali(new_end_date)} را درخواست کرد "
                     f"(اجارهٔ اضافه: {fmt_rial(extra)}).")
        return ext

    def decide(self, owner_id: int, extension_id: int, approve: bool) -> ExtensionRequest:
        failure = None
        with self._uow() as uow:
            ext = self._pending(uow, extension_id)
            rental = get_rental(uow, ext.rental_id)
            require_owner(rental, owner_id, "پاسخ به درخواست تمدید")
            rental.require_status(S.IN_RENTAL)
            if approve:
                self._check_free(uow, rental, ext.new_end_date)
                result = self._escrow.collect_extra(uow, rental, ext.extra_rent)
                if result.success:
                    rental.end_date = ext.new_end_date
                    rental.rent_amount += ext.extra_rent
                    rental.extension_count += 1
                    ext.status = ExtensionStatus.APPROVED
                    uow.rentals.update(rental)
                else:
                    failure = result.error or "پرداخت هزینهٔ تمدید ناموفق بود."
            else:
                ext.status = ExtensionStatus.REJECTED
            if failure is None:
                ext.decided_at = self._now()
                uow.extensions.update(ext)
        if failure:
            self._notify(rental.renter_id, NotificationKind.PAYMENT_FAILED,
                         f"تمدید تأیید شد اما پرداخت ناموفق بود: {failure}")
            raise PaymentFailedError(failure)
        text = (f"تمدید تا {fmt_jalali(ext.new_end_date)} تأیید شد." if approve
                else "درخواست تمدید رد شد؛ وسیله را در موعد قبلی بازگردانید.")
        self._notify(rental.renter_id, NotificationKind.EXTENSION_DECIDED, text)
        return ext

    def withdraw(self, renter_id: int, extension_id: int) -> ExtensionRequest:
        with self._uow() as uow:
            ext = self._pending(uow, extension_id)
            rental = get_rental(uow, ext.rental_id)
            require_renter(rental, renter_id, "انصراف از تمدید")
            ext.status, ext.decided_at = ExtensionStatus.WITHDRAWN, self._now()
            uow.extensions.update(ext)
        return ext

    def list_for(self, user_id: int, rental_id: int) -> List[ExtensionRequest]:
        with self._uow() as uow:
            require_party(get_rental(uow, rental_id), user_id)
            return uow.extensions.list_for_rental(rental_id)

    # -- helpers ----------------------------------------------------------
    @staticmethod
    def _pending(uow, extension_id: int) -> ExtensionRequest:
        ext = uow.extensions.get(extension_id)
        if ext is None:
            raise NotFoundError("درخواست تمدید پیدا نشد.")
        if ext.status is not ExtensionStatus.PENDING:
            raise InvalidStateError("این درخواست تمدید قبلاً بررسی شده است.")
        return ext

    @staticmethod
    def _check_free(uow, rental: Rental, new_end: date) -> None:
        for other in uow.rentals.list_for_item(rental.item_id):
            if other.id != rental.id and other.status in BOOKED \
                    and other.start_date < new_end and rental.end_date < other.end_date:
                raise DateConflictError("وسیله در بازهٔ تمدید برای اجارهٔ دیگری رزرو شده است.")
        for b in uow.blackouts.list_for_item(rental.item_id):
            if b.overlaps(rental.end_date, new_end):
                raise DateConflictError("مالک در بازهٔ تمدید وسیله را قرض نمی‌دهد.")
