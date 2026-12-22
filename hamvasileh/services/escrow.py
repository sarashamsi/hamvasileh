"""Money movement: collect into escrow, settle (fee / deposit / damage), refund."""
from ..domain.enums import PaymentStatus, PaymentType
from ..domain.models import Payment, Rental
from ..domain import pricing
from ..integrations.interfaces import GatewayResult, PLATFORM_ACCOUNT, user_account
from ..repositories.base import UnitOfWork
from .context import BaseService


def escrow_ref_for(rental: Rental) -> str:
    return f"escrow-{rental.id}"


class EscrowService(BaseService):
    def fee_for(self, rent_amount: int) -> int:
        """Platform fee on the rent only (integer rials, rounded down)."""
        return pricing.platform_fee(rent_amount, self.ctx.settings.platform_fee_bps)

    def free_deposit(self, rental: Rental) -> int:
        """Part of the deposit not yet reserved for a late fee."""
        return max(0, rental.deposit_amount - rental.late_fee)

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
        if rental.insurance_premium:
            self._record(uow, rental, PaymentType.INSURANCE, rental.insurance_premium,
                         rental.renter_id, result.reference, status)
        return result

    def collect_extra(self, uow: UnitOfWork, rental: Rental, amount: int) -> GatewayResult:
        """Charge an extra amount (extension) into the SAME escrow."""
        if amount <= 0:
            return GatewayResult(True, reference="")
        ref = rental.escrow_ref or escrow_ref_for(rental)
        result = self.ctx.gateway.charge_to_escrow(user_account(rental.renter_id), amount, ref)
        status = PaymentStatus.PAID if result.success else PaymentStatus.FAILED
        self._record(uow, rental, PaymentType.EXTENSION, amount, rental.renter_id,
                     result.reference, status)
        if result.success:
            rental.escrow_ref = ref
        return result

    def settle(self, uow: UnitOfWork, rental: Rental, damage_amount: int = 0) -> None:
        """Final distribution of the escrow.

        owner    = rent - fee + damage + late fee
        renter   = deposit - damage - late fee
        platform = fee + insurance premium
        """
        split = pricing.settlement(rental.rent_amount, rental.deposit_amount,
                                   self.ctx.settings.platform_fee_bps, damage=damage_amount,
                                   late=rental.late_fee, premium=rental.insurance_premium)
        fee = self.fee_for(rental.rent_amount)
        owner_rent = rental.rent_amount - fee
        ref = ""
        if rental.escrow_ref:
            ref = self.ctx.gateway.settle_escrow(rental.escrow_ref, [
                (user_account(rental.owner_id), split.owner),
                (user_account(rental.renter_id), split.renter),
                (PLATFORM_ACCOUNT, split.platform),
            ]).reference
        self._record(uow, rental, PaymentType.PAYOUT, owner_rent, rental.owner_id, ref)
        self._record(uow, rental, PaymentType.PENALTY, damage_amount, rental.owner_id, ref)
        self._record(uow, rental, PaymentType.LATE_FEE, rental.late_fee, rental.owner_id, ref)
        self._record(uow, rental, PaymentType.REFUND, split.renter, rental.renter_id, ref)
        self._record(uow, rental, PaymentType.FEE, fee, None, ref)
        self._record(uow, rental, PaymentType.INSURANCE, rental.insurance_premium, None, ref)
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

    def settle_loss(self, uow: UnitOfWork, rental: Rental) -> None:
        """Item lost/stolen: whole deposit (and rent minus fee) to the owner,
        premium + fee to the platform, nothing back to the renter."""
        fee = self.fee_for(rental.rent_amount)
        owner_total = rental.rent_amount - fee + rental.deposit_amount
        ref = ""
        if rental.escrow_ref:
            ref = self.ctx.gateway.settle_escrow(rental.escrow_ref, [
                (user_account(rental.owner_id), owner_total),
                (PLATFORM_ACCOUNT, fee + rental.insurance_premium),
            ]).reference
        self._record(uow, rental, PaymentType.PAYOUT, rental.rent_amount - fee,
                     rental.owner_id, ref)
        self._record(uow, rental, PaymentType.PENALTY, rental.deposit_amount, rental.owner_id, ref)
        self._record(uow, rental, PaymentType.FEE, fee, None, ref)
        self._record(uow, rental, PaymentType.INSURANCE, rental.insurance_premium, None, ref)
        rental.platform_fee = fee
        rental.damage_amount = rental.deposit_amount
        rental.settled_at = self.ctx.clock.now()

    def transfer(self, uow: UnitOfWork, rental: Rental, ptype: PaymentType, source: str,
                 target: str, amount: int, user_id) -> GatewayResult:
        """Wallet-to-wallet movement recorded in the ledger (``user_id`` = beneficiary)."""
        result = self.ctx.gateway.transfer(source, target, amount,
                                           f"{escrow_ref_for(rental)}-{ptype.value}")
        status = PaymentStatus.PAID if result.success else PaymentStatus.FAILED
        self._record(uow, rental, ptype, amount, user_id, result.reference, status)
        return result

    def ledger(self, uow: UnitOfWork, rental: Rental):
        return uow.payments.list_for_rental(rental.id)
