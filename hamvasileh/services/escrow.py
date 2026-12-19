"""Money movement: collect into escrow, settle (fee / deposit / damage), refund."""
from ..domain.enums import PaymentStatus, PaymentType
from ..domain.models import Payment, Rental
from ..integrations.interfaces import GatewayResult, PLATFORM_ACCOUNT, user_account
from ..repositories.base import UnitOfWork
from .context import BaseService


def escrow_ref_for(rental: Rental) -> str:
    return f"escrow-{rental.id}"


class EscrowService(BaseService):
    def fee_for(self, rent_amount: int) -> int:
        """Platform fee on the rent only (integer rials, rounded down)."""
        return rent_amount * self.ctx.settings.platform_fee_bps // 10_000

    def _record(self, uow: UnitOfWork, rental: Rental, ptype: PaymentType, amount: int,
                user_id, ref: str, status: PaymentStatus = PaymentStatus.PAID) -> None:
        if amount <= 0 and status is PaymentStatus.PAID:
            return  # no ledger rows for zero amounts
        uow.payments.add(Payment(rental_id=rental.id, type=ptype, amount=amount, status=status,
                                 user_id=user_id, gateway_ref=ref,
                                 created_at=self.ctx.clock.now()))

    def collect(self, uow: UnitOfWork, rental: Rental) -> GatewayResult:
        """Charge rent + deposit from the renter into the rental's escrow (one atomic charge)."""
        if rental.total_due == 0:  # free lending without deposit: nothing to hold
            return GatewayResult(True, reference="")
        result = self.ctx.gateway.charge_to_escrow(
            user_account(rental.renter_id), rental.total_due, escrow_ref_for(rental))
        status = PaymentStatus.PAID if result.success else PaymentStatus.FAILED
        self._record(uow, rental, PaymentType.RENT, rental.rent_amount, rental.renter_id,
                     result.reference, status)
        self._record(uow, rental, PaymentType.DEPOSIT, rental.deposit_amount, rental.renter_id,
                     result.reference, status)
        return result

    def settle(self, uow: UnitOfWork, rental: Rental, damage_amount: int = 0) -> None:
        """Final distribution of the escrow.

        owner    = rent - fee + damage
        renter   = deposit - damage
        platform = fee
        """
        fee = self.fee_for(rental.rent_amount)
        owner_rent = rental.rent_amount - fee
        refund = rental.deposit_amount - damage_amount
        ref = ""
        if rental.escrow_ref:
            ref = self.ctx.gateway.settle_escrow(rental.escrow_ref, [
                (user_account(rental.owner_id), owner_rent + damage_amount),
                (user_account(rental.renter_id), refund),
                (PLATFORM_ACCOUNT, fee),
            ]).reference
        self._record(uow, rental, PaymentType.PAYOUT, owner_rent, rental.owner_id, ref)
        self._record(uow, rental, PaymentType.PENALTY, damage_amount, rental.owner_id, ref)
        self._record(uow, rental, PaymentType.REFUND, refund, rental.renter_id, ref)
        self._record(uow, rental, PaymentType.FEE, fee, None, ref)
        rental.platform_fee = fee
        rental.damage_amount = damage_amount
        rental.settled_at = self.ctx.clock.now()

    def refund_all(self, uow: UnitOfWork, rental: Rental) -> None:
        """Cancellation before handover: everything goes back to the renter."""
        if not rental.escrow_ref:
            return
        ref = self.ctx.gateway.settle_escrow(
            rental.escrow_ref, [(user_account(rental.renter_id), rental.total_due)]).reference
        self._record(uow, rental, PaymentType.REFUND, rental.total_due, rental.renter_id, ref)
