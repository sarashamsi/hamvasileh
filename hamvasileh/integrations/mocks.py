"""Deterministic in-process fakes used by tests and the demo."""
from dataclasses import dataclass
from typing import Dict, List, Sequence, Set, Tuple

from ..domain.enums import NotificationKind
from ..domain.models import University
from ..exceptions import PlatformError
from .interfaces import (CodeGenerator, GatewayResult, Notifier, PaymentGateway,
                         UniversityVerifier)


class MockUniversityVerifier(UniversityVerifier):
    def __init__(self) -> None:
        self._registry: Set[Tuple[int, str, str]] = set()

    def register_student(self, university_id: int, student_no: str, mobile: str) -> None:
        """Pretend the university's records contain this student."""
        self._registry.add((university_id, student_no, mobile))

    def verify_student(self, university: University, student_no: str, mobile: str) -> bool:
        return (university.id, student_no, mobile) in self._registry


class MockPaymentGateway(PaymentGateway):
    def __init__(self) -> None:
        self.wallets: Dict[str, int] = {}
        self.escrows: Dict[str, int] = {}
        self._tx = 0

    def top_up(self, account: str, amount: int) -> None:
        self.wallets[account] = self.wallets.get(account, 0) + amount

    def balance(self, account: str) -> int:
        return self.wallets.get(account, 0)

    def escrow_balance(self, escrow_ref: str) -> int:
        return self.escrows.get(escrow_ref, 0)

    def _next_ref(self) -> str:
        self._tx += 1
        return f"TX-{self._tx:06d}"

    def charge_to_escrow(self, account: str, amount: int, escrow_ref: str) -> GatewayResult:
        if amount <= 0:
            return GatewayResult(False, error="مبلغ نامعتبر است.")
        if self.balance(account) < amount:
            return GatewayResult(False, error="موجودی کیف پول کافی نیست.")
        self.wallets[account] -= amount
        self.escrows[escrow_ref] = self.escrows.get(escrow_ref, 0) + amount
        return GatewayResult(True, reference=self._next_ref())

    def settle_escrow(self, escrow_ref: str, payouts: Sequence[Tuple[str, int]]) -> GatewayResult:
        held = self.escrows.get(escrow_ref)
        if held is None:
            raise PlatformError("اسکرو پیدا نشد.")
        if any(a < 0 for _, a in payouts) or sum(a for _, a in payouts) != held:
            raise PlatformError("مجموع تسویه با موجودی اسکرو برابر نیست.")
        for account, amount in payouts:
            if amount:
                self.wallets[account] = self.wallets.get(account, 0) + amount
        del self.escrows[escrow_ref]
        return GatewayResult(True, reference=self._next_ref())

    def transfer(self, source: str, target: str, amount: int, reference: str) -> GatewayResult:
        if amount <= 0:
            return GatewayResult(False, error="مبلغ نامعتبر است.")
        if self.balance(source) < amount:
            return GatewayResult(False, error="موجودی حساب مبدأ کافی نیست.")
        self.wallets[source] -= amount
        self.wallets[target] = self.wallets.get(target, 0) + amount
        return GatewayResult(True, reference=self._next_ref())

    def total_money(self) -> int:
        """Conservation check for tests: wallets + escrows never change in sum."""
        return sum(self.wallets.values()) + sum(self.escrows.values())


@dataclass(frozen=True)
class Notification:
    user_id: int
    kind: NotificationKind
    message: str


class MockNotifier(Notifier):
    def __init__(self) -> None:
        self.sent: List[Notification] = []

    def send(self, user_id: int, kind: NotificationKind, message: str) -> None:
        self.sent.append(Notification(user_id, kind, message))

    def of_kind(self, user_id: int, kind: NotificationKind) -> List[Notification]:
        return [n for n in self.sent if n.user_id == user_id and n.kind is kind]

    def last(self, user_id: int) -> Notification:
        mine = [n for n in self.sent if n.user_id == user_id]
        if not mine:
            raise LookupError("no notification for this user")
        return mine[-1]

    def clear(self) -> None:
        self.sent.clear()


class SequentialCodeGenerator(CodeGenerator):
    """Predictable codes for tests: 100001, 100002, ..."""

    def __init__(self, start: int = 100_000) -> None:
        self._n = start

    def numeric(self, length: int) -> str:
        self._n += 1
        return str(self._n)[-length:].zfill(length)

