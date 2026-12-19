"""Optional rental insurance and loss / theft handling (phase 2).

Premium: a percentage of the item value, paid together with rent + deposit and
kept by the platform as the insurance pool. On a confirmed loss the owner gets
the whole deposit; insured rentals additionally receive a share of the
uncovered value from the platform pool.
"""
from typing import List, Optional, Sequence

from ..domain import pricing
from ..domain.enums import LossStatus, NotificationKind, PaymentType
from ..domain.enums import RentalStatus as S
from ..domain.models import LossReport, Rental
from ..exceptions import InvalidStateError
from ..integrations.interfaces import PLATFORM_ACCOUNT, user_account
from ..utils import fmt_rial
from .common import get_admin, get_item, get_rental, require_party, require_renter, require_text
from .context import BaseService
from .escrow import EscrowService
from .trust import TrustService


class InsuranceService(BaseService):
    def __init__(self, ctx, trust: TrustService, escrow: EscrowService) -> None:
        super().__init__(ctx)
        self._trust = trust
        self._escrow = escrow

    # -- premium ----------------------------------------------------------
    def premium_for_value(self, value: int) -> int:
        s = self.ctx.settings
        return pricing.insurance_premium(value, s.insurance_premium_bps, s.insurance_min_premium)

    def coverage_for(self, value: int, deposit: int) -> int:
        return pricing.insurance_payout(value, deposit, self.ctx.settings.insurance_coverage_bps)

    def quote(self, rental_id: int, user_id: int) -> dict:
        with self._uow() as uow:
            rental = get_rental(uow, rental_id)
            require_party(rental, user_id)
            item = get_item(uow, rental.item_id)
        return {"premium": self.premium_for_value(item.value),
                "coverage": self.coverage_for(item.value, rental.deposit_amount),
                "item_value": item.value}

    def add_insurance(self, renter_id: int, rental_id: int) -> Rental:
        """Opt in before paying (statuses SUBMITTED / AWAITING_PAYMENT)."""
        with self._uow() as uow:
            rental = get_rental(uow, rental_id)
            require_renter(rental, renter_id, "خرید بیمه")
            rental.require_status(S.SUBMITTED, S.AWAITING_PAYMENT)
            item = get_item(uow, rental.item_id)
            rental.insurance_premium = self.premium_for_value(item.value)
            uow.rentals.update(rental)
        return rental

    def remove_insurance(self, renter_id: int, rental_id: int) -> Rental:
        with self._uow() as uow:
            rental = get_rental(uow, rental_id)
            require_renter(rental, renter_id, "حذف بیمه")
            rental.require_status(S.SUBMITTED, S.AWAITING_PAYMENT)
            rental.insurance_premium = 0
            uow.rentals.update(rental)
        return rental

    # -- loss / theft -------------------------------------------------------
    def report_loss(self, user_id: int, rental_id: int, description: str,
                    evidence: Sequence[str] = (), police_report_no: str = "") -> LossReport:
        description = require_text(description, "شرح ماجرا", 2_000)
        with self._uow() as uow:
            rental = get_rental(uow, rental_id)
            require_party(rental, user_id)
            rental.require_status(S.IN_RENTAL, S.OVERDUE)
            if uow.losses.get_by_rental(rental.id) is not None:
                raise InvalidStateError("برای این اجاره قبلاً گزارش مفقودی ثبت شده است.")
            report = LossReport(rental_id=rental.id, reported_by=user_id,
                                description=description, evidence=list(evidence),
                                police_report_no=police_report_no.strip(),
                                created_at=self._now())
            uow.losses.add(report)
        self._notify(rental.other_party(user_id), NotificationKind.LOSS_REPORTED,
                     "گزارش مفقودی/سرقت برای این اجاره ثبت شد و نزد مدیر بررسی می‌شود.")
        return report

    def resolve_loss(self, admin_id: int, rental_id: int, confirmed: bool,
                     note: str = "") -> LossReport:
        change = None
        compensation = 0
        with self._uow() as uow:
            get_admin(uow, admin_id)
            rental = get_rental(uow, rental_id)
            report = uow.losses.get_by_rental(rental_id)
            if report is None or report.status is not LossStatus.PENDING:
                raise InvalidStateError("گزارش مفقودی در انتظار بررسی وجود ندارد.")
            if confirmed:
                rental.require_status(S.IN_RENTAL, S.OVERDUE)
                self._escrow.settle_loss(uow, rental)
                if rental.is_insured:
                    compensation = self._pay_compensation(uow, rental)
                change = self._trust.apply_outcome(uow, rental.renter_id, rental.owner_id,
                                                   damage_confirmed=True)
                rental.transition_to(S.LOST)
                uow.rentals.update(rental)
            report.status, report.compensation = LossStatus.RESOLVED, compensation
            report.admin_id, report.resolution_note = admin_id, note
            report.resolved_at = self._now()
            uow.losses.update(report)
        if confirmed:
            extra = f" و {fmt_rial(compensation)} از محل بیمه" if compensation else ""
            self._notify(rental.owner_id, NotificationKind.LOSS_RESOLVED,
                         f"مفقودی تأیید شد؛ ودیعه{extra} به شما پرداخت شد.")
            self._notify(rental.renter_id, NotificationKind.LOSS_RESOLVED,
                         "مفقودی تأیید شد؛ ودیعه به مالک پرداخت شد.")
        else:
            self._notify_many((rental.owner_id, rental.renter_id), NotificationKind.LOSS_RESOLVED,
                              "گزارش مفقودی تأیید نشد؛ اجاره طبق روال ادامه می‌یابد.")
        self._trust.announce(change)
        return report

    def pending_losses(self, admin_id: int) -> List[LossReport]:
        with self._uow() as uow:
            get_admin(uow, admin_id)
            return uow.losses.list_pending()

    def loss_report_for(self, user_id: int, rental_id: int) -> Optional[LossReport]:
        with self._uow() as uow:
            rental = get_rental(uow, rental_id)
            require_party(rental, user_id)
            return uow.losses.get_by_rental(rental_id)

    def _pay_compensation(self, uow, rental: Rental) -> int:
        item = get_item(uow, rental.item_id)
        amount = self.coverage_for(item.value, rental.deposit_amount)
        if amount <= 0:
            return 0
        result = self._escrow.transfer(uow, rental, PaymentType.COMPENSATION, PLATFORM_ACCOUNT,
                                       user_account(rental.owner_id), amount, rental.owner_id)
        return amount if result.success else 0
