"""Rental lifecycle (UC-06..UC-11, phase-2 cancel/expiry): follows the state machine."""
from datetime import date
from typing import List, Optional, Sequence

from ..domain.enums import ItemStatus, NotificationKind, ReportPhase
from ..domain.enums import RentalStatus as S
from ..domain.models import ConditionReport, DamageClaim, Rental
from ..domain import pricing
from ..exceptions import (DateConflictError, HandoverCodeError, PaymentFailedError,
                          PermissionDeniedError, SafePointError, ValidationError)
from ..utils import fmt_rial
from .common import (get_item, get_rental, get_safe_point, get_user, get_verified_user,
                     require_not_blocked, require_party, require_positive_int)
from .context import BaseService
from .escrow import EscrowService, escrow_ref_for
from .trust import TrustService

# Statuses in which an item is committed to a period (blocks overlapping approvals).
_BLOCKING = (S.AWAITING_PAYMENT, S.ACTIVE, S.IN_RENTAL, S.OVERDUE)


class RentalService(BaseService):
    def __init__(self, ctx, trust: TrustService, escrow: EscrowService, codes=None) -> None:
        super().__init__(ctx)
        self._trust = trust
        self._escrow = escrow
        self._codes = codes   # HandoverCodeService (optional, phase 2)

    def attach_codes(self, codes) -> None:
        self._codes = codes

    # ------------------------------------------------------------------
    # UC-06  request
    # ------------------------------------------------------------------
    def request_rental(self, renter_id: int, item_id: int, start_date: date, end_date: date,
                       message: str = "") -> Rental:
        self._validate_dates(start_date, end_date)
        with self._uow() as uow:
            renter = get_verified_user(uow, renter_id)
            item = get_item(uow, item_id)
            if item.status is not ItemStatus.AVAILABLE:
                raise ValidationError("این وسیله در حال حاضر در دسترس نیست.")
            if item.owner_id == renter.id:
                raise ValidationError("نمی‌توانید وسیله خودتان را اجاره کنید.")
            require_not_blocked(uow, renter.id, item.owner_id)
            self._check_blackouts(uow, item.id, start_date, end_date)
            self._trust.check_cap(renter, item)
            days = (end_date - start_date).days
            s = self.ctx.settings
            rental = Rental(item_id=item.id, renter_id=renter.id, owner_id=item.owner_id,
                            start_date=start_date, end_date=end_date,
                            rent_amount=pricing.rent_for(item.daily_price, days,
                                                         s.weekly_discount_bps,
                                                         s.monthly_discount_bps),
                            deposit_amount=item.deposit_amount, message=message,
                            original_end_date=end_date,
                            created_at=self.ctx.clock.now())
            uow.rentals.add(rental)
            title, renter_name = item.title, renter.name
        self.ctx.notifier.send(rental.owner_id, NotificationKind.REQUEST_RECEIVED,
                               f"درخواست اجاره «{title}» از طرف {renter_name} رسید.")
        return rental

    # ------------------------------------------------------------------
    # UC-07  owner decision (+ safe point)
    # ------------------------------------------------------------------
    def decide_request(self, owner_id: int, rental_id: int, approve: bool,
                       safe_point_id: Optional[int] = None, reason: str = "") -> Rental:
        self._auto_expire(rental_id)
        with self._uow() as uow:
            rental = get_rental(uow, rental_id)
            if rental.owner_id != owner_id:
                raise PermissionDeniedError("فقط مالک وسیله می‌تواند درخواست را بررسی کند.")
            rental.require_status(S.SUBMITTED)
            item = get_item(uow, rental.item_id)
            if not approve:
                rental.cancel_reason = reason
                rental.transition_to(S.REJECTED)
            else:
                if safe_point_id is None:
                    raise SafePointError("برای تأیید باید نقطه امن تحویل انتخاب شود.")
                sp = get_safe_point(uow, safe_point_id)
                owner, renter = get_user(uow, owner_id), get_user(uow, rental.renter_id)
                if not (sp.university_id == owner.university_id == renter.university_id):
                    raise SafePointError("نقطه امن باید در دانشگاهِ مشترک هر دو طرف باشد.")
                self._trust.check_cap(renter, item)  # level may have dropped since the request
                if uow.rentals.list_overlapping(item.id, rental.start_date, rental.end_date, _BLOCKING):
                    raise DateConflictError("این وسیله در بازه درخواستی برای اجارهٔ دیگری رزرو شده است.")
                rental.safe_point_id = sp.id
                rental.approved_at = self.ctx.clock.now()
                rental.transition_to(S.AWAITING_PAYMENT)
            uow.rentals.update(rental)
            title, sp_name = item.title, (sp.name if approve else "")
        if approve:
            self.ctx.notifier.send(
                rental.renter_id, NotificationKind.REQUEST_APPROVED,
                f"درخواست شما برای «{title}» تأیید شد. نقطه تحویل: {sp_name}. "
                f"مبلغ قابل پرداخت: {fmt_rial(rental.total_due)}.")
        else:
            self.ctx.notifier.send(rental.renter_id, NotificationKind.REQUEST_REJECTED,
                                   f"درخواست شما برای «{title}» رد شد.")
        return rental

    # ------------------------------------------------------------------
    # UC-08  payment into escrow
    # ------------------------------------------------------------------
    def pay(self, renter_id: int, rental_id: int) -> Rental:
        self._auto_expire(rental_id)
        failure: Optional[str] = None
        code: Optional[str] = None
        with self._uow() as uow:
            rental = get_rental(uow, rental_id)
            if rental.renter_id != renter_id:
                raise PermissionDeniedError("فقط مستأجر می‌تواند پرداخت کند.")
            rental.require_status(S.AWAITING_PAYMENT)
            result = self._escrow.collect(uow, rental)  # failed attempts are recorded too
            if result.success:
                rental.escrow_ref = escrow_ref_for(rental) if rental.total_due > 0 else None
                rental.paid_at = self.ctx.clock.now()
                rental.transition_to(S.ACTIVE)
                uow.rentals.update(rental)
                code = self._issue_code(uow, rental)
            else:
                failure = result.error or "پرداخت ناموفق بود."
        if failure is not None:
            self.ctx.notifier.send(renter_id, NotificationKind.PAYMENT_FAILED,
                                   f"پرداخت ناموفق بود: {failure} پس از رفع مشکل دوباره تلاش کنید.")
            raise PaymentFailedError(failure)
        self.ctx.notifier.send(renter_id, NotificationKind.PAYMENT_RECEIVED,
                               "پرداخت با موفقیت انجام شد و قرارداد فعال است.")
        self.ctx.notifier.send(rental.owner_id, NotificationKind.PAYMENT_RECEIVED,
                               "مستأجر مبلغ اجاره و ودیعه را پرداخت کرد؛ برای تحویل وسیله هماهنگ کنید.")
        if code:
            self.ctx.notifier.send(renter_id, NotificationKind.HANDOVER_CODE,
                                   f"کد تحویل شما: {code} — هنگام تحویل وسیله آن را به مالک بگویید.")
        return rental

    # ------------------------------------------------------------------
    # UC-09  handover with initial photos
    # ------------------------------------------------------------------
    def handover(self, user_id: int, rental_id: int, safe_point_id: int,
                 photos: Sequence[str], notes: str = "", code: Optional[str] = None) -> Rental:
        if self.ctx.settings.require_handover_code and photos:
            self._check_code(rental_id, code)   # own tx: failed attempts must persist
        with self._uow() as uow:
            rental = get_rental(uow, rental_id)
            require_party(rental, user_id)
            rental.require_status(S.ACTIVE)
            self._require_agreed_safe_point(rental, safe_point_id)
            if not photos:
                raise ValidationError("ثبت حداقل یک تصویر از وضعیت اولیهٔ وسیله الزامی است.")
            if self.ctx.settings.require_handover_code:
                self._codes.mark_used(uow, rental)
            uow.reports.add(ConditionReport(rental_id=rental.id, created_by=user_id,
                                            phase=ReportPhase.HANDOVER, photos=list(photos),
                                            notes=notes, created_at=self.ctx.clock.now()))
            rental.handed_over_at = self.ctx.clock.now()
            rental.transition_to(S.IN_RENTAL)
            uow.rentals.update(rental)
        self.ctx.notifier.send(rental.other_party(user_id), NotificationKind.HANDOVER,
                               "تحویل وسیله ثبت شد و دوره اجاره آغاز شد.")
        return rental

    # ------------------------------------------------------------------
    # UC-10  return
    # ------------------------------------------------------------------
    def return_item(self, renter_id: int, rental_id: int, safe_point_id: int,
                    photos: Sequence[str] = (), notes: str = "") -> Rental:
        change = None
        with self._uow() as uow:
            rental = get_rental(uow, rental_id)
            if rental.renter_id != renter_id:
                raise PermissionDeniedError("فقط مستأجر می‌تواند وسیله را بازگرداند.")
            rental.require_status(S.IN_RENTAL, S.OVERDUE)
            self._require_agreed_safe_point(rental, safe_point_id)
            uow.reports.add(ConditionReport(rental_id=rental.id, created_by=renter_id,
                                            phase=ReportPhase.RETURN, photos=list(photos),
                                            notes=notes, created_at=self.ctx.clock.now()))
            rental.returned_at = self.ctx.clock.now()
            change = self._apply_lateness(uow, rental)
            rental.transition_to(S.RETURNED)
            uow.rentals.update(rental)
        msg = "مستأجر وسیله را بازگرداند؛ لطفاً وضعیت آن را بررسی و ثبت کنید."
        if rental.late_fee:
            msg += f" جریمهٔ تأخیر {rental.days_late} روزه: {fmt_rial(rental.late_fee)}."
            self.ctx.notifier.send(renter_id, NotificationKind.LATE_FEE,
                                   f"به دلیل {rental.days_late} روز تأخیر، "
                                   f"{fmt_rial(rental.late_fee)} از ودیعه کسر می‌شود.")
        self.ctx.notifier.send(rental.owner_id, NotificationKind.RETURNED, msg)
        self._trust.announce(change)
        return rental

    # ------------------------------------------------------------------
    # UC-10/11/13  owner inspection -> settle or open damage claim
    # ------------------------------------------------------------------
    def inspect_return(self, owner_id: int, rental_id: int, intact: bool,
                       care_score: Optional[int] = None, claimed_amount: Optional[int] = None,
                       evidence: Sequence[str] = (), notes: str = "") -> Rental:
        s = self.ctx.settings
        change = None
        with self._uow() as uow:
            rental = get_rental(uow, rental_id)
            if rental.owner_id != owner_id:
                raise PermissionDeniedError("فقط مالک وسیله می‌تواند وضعیت بازگشت را ثبت کند.")
            rental.require_status(S.RETURNED)
            if intact:
                if isinstance(care_score, bool) or not isinstance(care_score, int) \
                        or care_score not in s.care_points:
                    raise ValidationError("ثبت «نمره مراقبت از وسیله» (۱ تا ۵) الزامی است.")
                rental.care_score = care_score
                self._escrow.settle(uow, rental, damage_amount=0)
                change = self._trust.apply_outcome(uow, rental.renter_id, rental.owner_id,
                                                   care_score=care_score)
                rental.transition_to(S.SETTLED)
            else:
                if not evidence:
                    raise ValidationError("برای گزارش خسارت ارائهٔ مدرک (تصویر) الزامی است.")
                require_positive_int(claimed_amount, "مبلغ خسارت")
                available = self._escrow.free_deposit(rental)
                if claimed_amount > available:
                    raise ValidationError(
                        f"مبلغ خسارت نمی‌تواند از ودیعهٔ باقی‌مانده ({fmt_rial(available)}) بیشتر باشد.")
                uow.claims.add(DamageClaim(rental_id=rental.id, reported_by=owner_id,
                                           claimed_amount=claimed_amount, evidence=list(evidence),
                                           notes=notes, created_at=self.ctx.clock.now()))
                rental.transition_to(S.UNDER_REVIEW)
            uow.rentals.update(rental)
        if intact:
            msg = "وسیله سالم تأیید شد و تسویه انجام گرفت؛ ودیعه آزاد شد."
            for uid in (rental.renter_id, rental.owner_id):
                self.ctx.notifier.send(uid, NotificationKind.SETTLED, msg)
            self._trust.announce(change)
        else:
            self.ctx.notifier.send(rental.renter_id, NotificationKind.DAMAGE_REPORTED,
                                   "مالک گزارش خسارت ثبت کرد؛ موضوع نزد مدیر سیستم بررسی می‌شود.")
        return rental

    # ------------------------------------------------------------------
    # UC-15  cancel (phase 2)
    # ------------------------------------------------------------------
    def cancel_rental(self, user_id: int, rental_id: int, reason: str = "") -> Rental:
        with self._uow() as uow:
            rental = get_rental(uow, rental_id)
            require_party(rental, user_id)
            rental.require_status(S.SUBMITTED, S.AWAITING_PAYMENT, S.ACTIVE)
            if rental.status is S.ACTIVE:
                self._escrow.refund_all(uow, rental)  # full refund before handover
            rental.cancel_reason = reason
            rental.transition_to(S.CANCELLED)
            uow.rentals.update(rental)
        self.ctx.notifier.send(rental.other_party(user_id), NotificationKind.CANCELLED,
                               "اجاره توسط طرف مقابل لغو شد.")
        return rental

    def expire_overdue(self) -> List[int]:
        """Sweep (run from a scheduler): unanswered requests -> EXPIRED,
        unpaid approvals -> CANCELLED. Returns affected rental ids."""
        changed: List[Rental] = []
        with self._uow() as uow:
            for rental in uow.rentals.list_by_statuses([S.SUBMITTED, S.AWAITING_PAYMENT]):
                if self._apply_expiry(uow, rental):
                    changed.append(rental)
        for r in changed:
            self._notify_expiry(r)
        return [r.id for r in changed]

    # ------------------------------------------------------------------
    # queries
    # ------------------------------------------------------------------
    def get_rental_for(self, user_id: int, rental_id: int) -> Rental:
        with self._uow() as uow:
            rental = get_rental(uow, rental_id)
            user = get_user(uow, user_id)
            if not (user.is_admin or rental.involves(user_id)):
                raise PermissionDeniedError("اجازهٔ مشاهدهٔ این اجاره را ندارید.")
        return rental

    def get_rental_for_system(self, rental_id: int) -> Rental:
        """Internal lookup without an actor (scheduler jobs)."""
        with self._uow() as uow:
            return get_rental(uow, rental_id)

    def list_rentals(self, user_id: int) -> List[Rental]:
        with self._uow() as uow:
            get_user(uow, user_id)
            return uow.rentals.list_for_user(user_id)

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    def _validate_dates(self, start: date, end: date) -> None:
        if not isinstance(start, date) or not isinstance(end, date):
            raise ValidationError("تاریخ شروع و پایان نامعتبر است.")
        if end <= start:
            raise ValidationError("تاریخ پایان باید بعد از تاریخ شروع باشد.")
        today = self.ctx.clock.today()
        if start < today:
            raise ValidationError("تاریخ شروع نمی‌تواند در گذشته باشد.")
        s = self.ctx.settings
        if (end - start).days > s.max_rental_days:
            raise ValidationError(f"مدت اجاره نمی‌تواند بیشتر از {s.max_rental_days} روز باشد.")
        if (start - today).days > s.max_advance_days:
            raise ValidationError(
                f"رزرو حداکثر {s.max_advance_days} روز زودتر از شروع امکان‌پذیر است.")

    @staticmethod
    def _check_blackouts(uow, item_id: int, start: date, end: date) -> None:
        for b in uow.blackouts.list_for_item(item_id):
            if b.overlaps(start, end):
                raise DateConflictError(
                    "مالک در این بازه وسیله را قرض نمی‌دهد" + (f" ({b.reason})." if b.reason else "."))

    def _apply_lateness(self, uow, rental: Rental):
        """Late return: fee from the deposit + trust penalty (inside the caller's tx)."""
        s = self.ctx.settings
        days_late = rental.days_late_on(self.ctx.clock.today())
        rental.days_late = days_late
        if days_late <= 0:
            return None
        item = get_item(uow, rental.item_id)
        rental.late_fee = pricing.late_fee(item.daily_price, days_late,
                                           s.late_fee_multiplier_bps, rental.deposit_amount)
        points = pricing.late_penalty_points(days_late, s.late_penalty_points_per_day,
                                             s.late_penalty_max_points)
        return self._trust.apply_points(uow, rental.renter_id, points)

    def _issue_code(self, uow, rental: Rental) -> Optional[str]:
        if not self.ctx.settings.require_handover_code or self._codes is None:
            return None
        return self._codes.issue(uow, rental)

    def _check_code(self, rental_id: int, code: Optional[str]) -> None:
        if self._codes is None:
            raise HandoverCodeError("سرویس کد تحویل پیکربندی نشده است.")
        self._codes.verify(rental_id, code)

    @staticmethod
    def _require_agreed_safe_point(rental: Rental, safe_point_id: int) -> None:
        if rental.safe_point_id is None or safe_point_id != rental.safe_point_id:
            raise SafePointError("تحویل و بازگشت فقط در نقطه امن توافق‌شده ممکن است.")

    def _apply_expiry(self, uow, rental: Rental) -> bool:
        now, s = self.ctx.clock.now(), self.ctx.settings
        if rental.status is S.SUBMITTED and rental.created_at and now > rental.created_at + s.request_ttl:
            rental.cancel_reason = "مهلت پاسخ مالک به پایان رسید."
            rental.transition_to(S.EXPIRED)
        elif rental.status is S.AWAITING_PAYMENT and rental.approved_at \
                and now > rental.approved_at + s.payment_ttl:
            rental.cancel_reason = "مهلت پرداخت به پایان رسید."
            rental.transition_to(S.CANCELLED)
        else:
            return False
        uow.rentals.update(rental)
        return True

    def _auto_expire(self, rental_id: int) -> None:
        """Lazy expiry check so a stale request can never be approved/paid."""
        expired = None
        with self._uow() as uow:
            rental = uow.rentals.get(rental_id)
            if rental is not None and self._apply_expiry(uow, rental):
                expired = rental
        if expired is not None:
            self._notify_expiry(expired)

    def _notify_expiry(self, rental: Rental) -> None:
        kind = NotificationKind.EXPIRED if rental.status is S.EXPIRED else NotificationKind.CANCELLED
        for uid in (rental.renter_id, rental.owner_id):
            self.ctx.notifier.send(uid, kind, f"{rental.cancel_reason} درخواست بسته شد.")
