"""Second-instance review of a damage decision (phase 2).

The losing party may appeal within ``appeal_window`` after settlement. A
DIFFERENT admin reviews it. Overturning moves money wallet-to-wallet (the
escrow is already closed) and reverses the trust effect.
"""
from typing import List

from ..domain.enums import AppealStatus, ClaimStatus, NotificationKind, PaymentType
from ..domain.enums import RentalStatus as S
from ..domain.models import Appeal, Rental
from ..exceptions import AppealError, PaymentFailedError, PermissionDeniedError, ValidationError
from ..integrations.interfaces import user_account
from ..utils import fmt_rial
from .common import get_admin, get_rental, require_party, require_positive_int, require_text
from .context import BaseService
from .escrow import EscrowService
from .trust import TrustService


class AppealService(BaseService):
    def __init__(self, ctx, trust: TrustService, escrow: EscrowService) -> None:
        super().__init__(ctx)
        self._trust = trust
        self._escrow = escrow

    def file_appeal(self, user_id: int, rental_id: int, reason: str) -> Appeal:
        reason = require_text(reason, "دلیل اعتراض", 1_000)
        with self._uow() as uow:
            rental = get_rental(uow, rental_id)
            require_party(rental, user_id)
            rental.require_status(S.SETTLED)
            claim = uow.claims.get_by_rental(rental.id)
            if claim is None or claim.status is ClaimStatus.PENDING:
                raise AppealError("رأی داوری برای این اجاره وجود ندارد.")
            if uow.appeals.list_for_rental(rental.id):
                raise AppealError("برای این اجاره قبلاً اعتراض ثبت شده است.")
            if not self._is_losing_party(rental, claim, user_id):
                raise AppealError("فقط طرفی که رأی به ضررش صادر شده می‌تواند اعتراض کند.")
            if rental.settled_at and self._now() > rental.settled_at + self.ctx.settings.appeal_window:
                raise AppealError("مهلت ثبت اعتراض به پایان رسیده است.")
            appeal = Appeal(rental_id=rental.id, claim_id=claim.id, filed_by=user_id,
                            reason=reason, created_at=self._now())
            uow.appeals.add(appeal)
            original_admin = claim.admin_id
        self._notify(rental.other_party(user_id), NotificationKind.APPEAL_FILED,
                     "طرف مقابل به رأی داوری اعتراض کرد؛ پرونده دوباره بررسی می‌شود.")
        if original_admin:
            self._notify(original_admin, NotificationKind.APPEAL_FILED,
                         f"برای رأی شما در اجارهٔ #{rental.id} اعتراض ثبت شد.")
        return appeal

    def resolve_appeal(self, admin_id: int, appeal_id: int, overturn: bool,
                       adjusted_amount: int = 0, note: str = "") -> Appeal:
        change = None
        with self._uow() as uow:
            get_admin(uow, admin_id)
            appeal = uow.appeals.get(appeal_id)
            if appeal is None or appeal.status is not AppealStatus.PENDING:
                raise AppealError("اعتراض در انتظار بررسی پیدا نشد.")
            claim = uow.claims.get(appeal.claim_id)
            if claim.admin_id == admin_id:
                raise PermissionDeniedError("اعتراض باید توسط مدیری غیر از داور اولیه بررسی شود.")
            rental = get_rental(uow, appeal.rental_id)
            if overturn:
                change = self._overturn(uow, rental, claim, adjusted_amount)
                appeal.status = AppealStatus.OVERTURNED
            else:
                appeal.status = AppealStatus.UPHELD
            appeal.reviewer_id, appeal.resolution_note = admin_id, note
            appeal.adjusted_amount = adjusted_amount if overturn else 0
            appeal.resolved_at = self._now()
            uow.appeals.update(appeal)
        msg = ("اعتراض پذیرفته شد و رأی اولیه اصلاح گردید." if overturn
               else "اعتراض بررسی شد و رأی اولیه تأیید گردید.")
        self._notify_many((rental.renter_id, rental.owner_id), NotificationKind.APPEAL_RESOLVED, msg)
        self._trust.announce(change)
        return appeal

    def list_pending(self, admin_id: int) -> List[Appeal]:
        with self._uow() as uow:
            get_admin(uow, admin_id)
            return uow.appeals.list_pending()

    def appeals_for(self, user_id: int, rental_id: int) -> List[Appeal]:
        with self._uow() as uow:
            rental = get_rental(uow, rental_id)
            require_party(rental, user_id)
            return uow.appeals.list_for_rental(rental_id)

    # -- helpers ----------------------------------------------------------
    @staticmethod
    def _is_losing_party(rental: Rental, claim, user_id: int) -> bool:
        if claim.status is ClaimStatus.APPROVED:
            return user_id == rental.renter_id
        return user_id == rental.owner_id   # claim rejected -> owner lost

    def _overturn(self, uow, rental: Rental, claim, adjusted_amount: int):
        """Approved -> money back to the renter + trust restored.
        Rejected -> renter pays ``adjusted_amount`` (<= claimed) to the owner."""
        if claim.status is ClaimStatus.APPROVED:
            refund = claim.approved_amount
            result = self._escrow.transfer(uow, rental, PaymentType.ADJUSTMENT,
                                           user_account(rental.owner_id),
                                           user_account(rental.renter_id), refund,
                                           rental.renter_id)
            if not result.success:
                raise PaymentFailedError(result.error or "بازگشت مبلغ ناموفق بود.")
            claim.status, claim.approved_amount = ClaimStatus.REJECTED, 0
            rental.damage_amount = 0
            change = self._trust.restore_after_damage(uow, rental.renter_id, 0)
        else:
            require_positive_int(adjusted_amount, "مبلغ خسارت اصلاح‌شده")
            if adjusted_amount > claim.claimed_amount:
                raise ValidationError(
                    f"مبلغ نمی‌تواند از مبلغ ادعاشده ({fmt_rial(claim.claimed_amount)}) بیشتر باشد.")
            result = self._escrow.transfer(uow, rental, PaymentType.ADJUSTMENT,
                                           user_account(rental.renter_id),
                                           user_account(rental.owner_id), adjusted_amount,
                                           rental.owner_id)
            if not result.success:
                raise PaymentFailedError(result.error or "انتقال مبلغ خسارت ناموفق بود.")
            claim.status, claim.approved_amount = ClaimStatus.APPROVED, adjusted_amount
            rental.damage_amount = adjusted_amount
            change = self._trust.apply_outcome(uow, rental.renter_id, rental.owner_id,
                                               damage_confirmed=True)
        uow.claims.update(claim)
        uow.rentals.update(rental)
        return change
