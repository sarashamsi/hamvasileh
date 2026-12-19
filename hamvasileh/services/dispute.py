"""Admin arbitration of damage claims (UC-12) -> final settlement."""
from ..domain.enums import ClaimStatus, NotificationKind
from ..domain.enums import RentalStatus as S
from ..exceptions import InvalidStateError, ValidationError
from ..domain.models import Rental
from ..utils import fmt_rial
from .common import get_admin, get_rental, require_positive_int
from .context import BaseService
from .escrow import EscrowService
from .trust import TrustService


class DisputeService(BaseService):
    def __init__(self, ctx, trust: TrustService, escrow: EscrowService) -> None:
        super().__init__(ctx)
        self._trust = trust
        self._escrow = escrow

    def admin_resolve(self, admin_id: int, rental_id: int, approved: bool,
                      approved_amount: int = 0, note: str = "") -> Rental:
        """Approve (amount <= claimed <= deposit) or reject a pending claim.

        Approved: amount goes escrow -> owner, rest of deposit -> renter, renter's
        trust takes the damage penalty. Rejected: whole deposit back, no trust change.
        """
        change = None
        with self._uow() as uow:
            get_admin(uow, admin_id)
            rental = get_rental(uow, rental_id)
            rental.require_status(S.UNDER_REVIEW)
            claim = uow.claims.get_by_rental(rental.id)
            if claim is None or claim.status is not ClaimStatus.PENDING:
                raise InvalidStateError("گزارش خسارت در انتظار بررسی وجود ندارد.")
            if approved:
                require_positive_int(approved_amount, "مبلغ خسارت تأییدشده")
                if approved_amount > claim.claimed_amount:
                    raise ValidationError(
                        f"مبلغ تأییدشده نمی‌تواند از مبلغ ادعاشده ({fmt_rial(claim.claimed_amount)}) بیشتر باشد.")
                claim.status = ClaimStatus.APPROVED
                claim.approved_amount = approved_amount
            else:
                claim.status = ClaimStatus.REJECTED
                claim.approved_amount = 0
            claim.admin_id, claim.resolution_note = admin_id, note
            uow.claims.update(claim)

            self._escrow.settle(uow, rental, damage_amount=claim.approved_amount)
            if approved:
                change = self._trust.apply_outcome(uow, rental.renter_id, rental.owner_id,
                                                   damage_confirmed=True)
            rental.transition_to(S.SETTLED)
            uow.rentals.update(rental)
        if approved:
            self.ctx.notifier.send(rental.owner_id, NotificationKind.DISPUTE_RESOLVED,
                                   f"خسارت به مبلغ {fmt_rial(claim.approved_amount)} تأیید و از ودیعه پرداخت شد.")
            self.ctx.notifier.send(rental.renter_id, NotificationKind.DISPUTE_RESOLVED,
                                   f"خسارت به مبلغ {fmt_rial(claim.approved_amount)} تأیید شد؛ "
                                   f"باقی‌ماندهٔ ودیعه بازگشت.")
        else:
            for uid in (rental.owner_id, rental.renter_id):
                self.ctx.notifier.send(uid, NotificationKind.DISPUTE_RESOLVED,
                                       "خسارت تأیید نشد؛ ودیعه به‌طور کامل آزاد شد.")
        self._trust.announce(change)
        return rental
