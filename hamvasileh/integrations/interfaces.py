"""Ports for external systems (university SSO, payment gateway, SMS/push)."""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional, Sequence, Tuple

from ..domain.enums import NotificationKind
from ..domain.models import University

PLATFORM_ACCOUNT = "platform"


def user_account(user_id: int) -> str:
    """Gateway account id of a user's wallet."""
    return f"user:{user_id}"


class UniversityVerifier(ABC):
    @abstractmethod
    def verify_student(self, university: University, student_no: str, mobile: str) -> bool:
        """True if (student_no, mobile) belongs to a student of ``university``.
        Real implementation: university SSO / institutional e-mail + SMS OTP."""


@dataclass(frozen=True)
class GatewayResult:
    success: bool
    reference: str = ""
    error: Optional[str] = None


class PaymentGateway(ABC):
    """Escrow-capable gateway. ``escrow_ref`` doubles as an idempotency key."""

    @abstractmethod
    def charge_to_escrow(self, account: str, amount: int, escrow_ref: str) -> GatewayResult:
        """Move ``amount`` from the payer's wallet into the escrow. Never raises
        for business failures (e.g. insufficient funds): returns success=False."""

    @abstractmethod
    def settle_escrow(self, escrow_ref: str, payouts: Sequence[Tuple[str, int]]) -> GatewayResult:
        """Distribute the whole escrow; payouts must sum exactly to its balance."""


class Notifier(ABC):
    @abstractmethod
    def send(self, user_id: int, kind: NotificationKind, message: str) -> None: ...
