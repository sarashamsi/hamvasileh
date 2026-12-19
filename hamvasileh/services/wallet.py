"""Personal financial history built from the payment ledger."""
from dataclasses import dataclass
from typing import Dict, List, Optional

from ..domain.enums import PaymentStatus, PaymentType
from ..domain.models import Payment
from ..integrations.interfaces import user_account
from .common import get_user
from .context import BaseService

_INCOME = (PaymentType.PAYOUT, PaymentType.PENALTY, PaymentType.LATE_FEE,
           PaymentType.COMPENSATION)
_SPENDING = (PaymentType.RENT, PaymentType.DEPOSIT, PaymentType.EXTENSION,
             PaymentType.INSURANCE)


@dataclass(frozen=True)
class WalletSummary:
    user_id: int
    balance: Optional[int]       # None when the gateway cannot report balances
    earned: int                  # as an owner
    paid: int                    # rent + deposit + extras into escrow
    refunded: int                # deposits / cancellations returned
    adjustments_in: int
    failed_payments: int

    @property
    def net_spent(self) -> int:
        return self.paid - self.refunded


class WalletService(BaseService):
    def history(self, user_id: int) -> List[Payment]:
        with self._uow() as uow:
            get_user(uow, user_id)
            rows = uow.payments.list_for_user(user_id)
        return sorted(rows, key=lambda p: p.id, reverse=True)

    def summary(self, user_id: int) -> WalletSummary:
        rows = self.history(user_id)
        paid_rows = [p for p in rows if p.status is PaymentStatus.PAID]

        def total(types) -> int:
            return sum(p.amount for p in paid_rows if p.type in types)

        return WalletSummary(
            user_id=user_id, balance=self.balance(user_id), earned=total(_INCOME),
            paid=total(_SPENDING), refunded=total((PaymentType.REFUND,)),
            adjustments_in=total((PaymentType.ADJUSTMENT,)),
            failed_payments=sum(1 for p in rows if p.status is PaymentStatus.FAILED))

    def balance(self, user_id: int) -> Optional[int]:
        getter = getattr(self.ctx.gateway, "balance", None)
        return getter(user_account(user_id)) if callable(getter) else None

    def by_type(self, user_id: int) -> Dict[str, int]:
        out: Dict[str, int] = {}
        for p in self.history(user_id):
            if p.status is PaymentStatus.PAID:
                out[p.type.value] = out.get(p.type.value, 0) + p.amount
        return out
