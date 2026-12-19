"""Enumerations. String values are stable so they can be stored in a DB column."""
from enum import Enum


class UserType(str, Enum):
    STUDENT = "student"
    # Extension point: EMPLOYEE, CITIZEN, ... (phase 3+)


class VerificationStatus(str, Enum):
    PENDING = "pending"
    VERIFIED = "verified"
    REJECTED = "rejected"


class ItemStatus(str, Enum):
    AVAILABLE = "available"
    UNLISTED = "unlisted"


class RentalStatus(str, Enum):
    SUBMITTED = "submitted"
    AWAITING_PAYMENT = "awaiting_payment"
    ACTIVE = "active"
    IN_RENTAL = "in_rental"
    RETURNED = "returned"
    UNDER_REVIEW = "under_review"
    SETTLED = "settled"
    COMPLETED = "completed"
    REJECTED = "rejected"
    EXPIRED = "expired"
    CANCELLED = "cancelled"

    @property
    def label_fa(self) -> str:
        return _STATUS_LABELS[self]


_STATUS_LABELS = {
    RentalStatus.SUBMITTED: "ارسال‌شده",
    RentalStatus.AWAITING_PAYMENT: "در انتظار پرداخت",
    RentalStatus.ACTIVE: "قرارداد فعال",
    RentalStatus.IN_RENTAL: "در حال اجاره",
    RentalStatus.RETURNED: "بازگردانده‌شده",
    RentalStatus.UNDER_REVIEW: "در بررسی خسارت",
    RentalStatus.SETTLED: "تسویه‌شده",
    RentalStatus.COMPLETED: "تکمیل‌شده",
    RentalStatus.REJECTED: "ردشده",
    RentalStatus.EXPIRED: "منقضی‌شده",
    RentalStatus.CANCELLED: "لغوشده",
}


class PaymentType(str, Enum):
    RENT = "rent"          # renter -> escrow
    DEPOSIT = "deposit"    # renter -> escrow
    REFUND = "refund"      # escrow -> renter (deposit back / cancellation)
    PENALTY = "penalty"    # escrow -> owner (arbiter-approved damage)
    PAYOUT = "payout"      # escrow -> owner (rent minus fee)
    FEE = "fee"            # escrow -> platform


class PaymentStatus(str, Enum):
    PAID = "paid"
    FAILED = "failed"


class ReportPhase(str, Enum):
    HANDOVER = "handover"
    RETURN = "return"


class ClaimStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class NotificationKind(str, Enum):
    IDENTITY = "identity"
    REQUEST_RECEIVED = "request_received"
    REQUEST_APPROVED = "request_approved"
    REQUEST_REJECTED = "request_rejected"
    PAYMENT_FAILED = "payment_failed"
    PAYMENT_RECEIVED = "payment_received"
    HANDOVER = "handover"
    RETURNED = "returned"
    DAMAGE_REPORTED = "damage_reported"
    SETTLED = "settled"
    DISPUTE_RESOLVED = "dispute_resolved"
    TRUST_UP = "trust_up"
    TRUST_DOWN = "trust_down"
    CANCELLED = "cancelled"
    EXPIRED = "expired"
    REVIEW = "review"
