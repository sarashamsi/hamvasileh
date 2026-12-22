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
    OVERDUE = "overdue"
    RETURNED = "returned"
    UNDER_REVIEW = "under_review"
    SETTLED = "settled"
    COMPLETED = "completed"
    REJECTED = "rejected"
    EXPIRED = "expired"
    CANCELLED = "cancelled"
    LOST = "lost"

    @property
    def label_fa(self) -> str:
        return _STATUS_LABELS[self]

    @property
    def is_open(self) -> bool:
        """Still waiting for some action from a party (not terminal)."""
        return self not in (RentalStatus.COMPLETED, RentalStatus.REJECTED,
                            RentalStatus.EXPIRED, RentalStatus.CANCELLED, RentalStatus.LOST)

    @property
    def item_is_out(self) -> bool:
        """The physical item is currently with the renter."""
        return self in (RentalStatus.IN_RENTAL, RentalStatus.OVERDUE)


_STATUS_LABELS = {
    RentalStatus.SUBMITTED: "ارسال‌شده",
    RentalStatus.AWAITING_PAYMENT: "در انتظار پرداخت",
    RentalStatus.ACTIVE: "قرارداد فعال",
    RentalStatus.IN_RENTAL: "در حال اجاره",
    RentalStatus.OVERDUE: "دارای تأخیر",
    RentalStatus.RETURNED: "بازگردانده‌شده",
    RentalStatus.UNDER_REVIEW: "در بررسی خسارت",
    RentalStatus.SETTLED: "تسویه‌شده",
    RentalStatus.COMPLETED: "تکمیل‌شده",
    RentalStatus.REJECTED: "ردشده",
    RentalStatus.EXPIRED: "منقضی‌شده",
    RentalStatus.CANCELLED: "لغوشده",
    RentalStatus.LOST: "مفقود/سرقت‌شده",
}


class PaymentType(str, Enum):
    RENT = "rent"          # renter -> escrow
    DEPOSIT = "deposit"    # renter -> escrow
    REFUND = "refund"      # escrow -> renter (deposit back / cancellation)
    PENALTY = "penalty"    # escrow -> owner (arbiter-approved damage)
    PAYOUT = "payout"      # escrow -> owner (rent minus fee)
    FEE = "fee"            # escrow -> platform
    LATE_FEE = "late_fee"  # escrow -> owner (late return, taken from the deposit)
    EXTENSION = "extension"  # renter -> escrow (extra days)
    INSURANCE = "insurance"  # renter -> escrow -> platform (premium)
    COMPENSATION = "compensation"  # platform insurance pool -> owner
    ADJUSTMENT = "adjustment"  # wallet -> wallet (appeal reversal)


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
    OVERDUE = "overdue"
    LATE_FEE = "late_fee"
    APPEAL_FILED = "appeal_filed"
    APPEAL_RESOLVED = "appeal_resolved"
    REFERRAL_REWARD = "referral_reward"
    HANDOVER_CODE = "handover_code"
    LOSS_REPORTED = "loss_reported"
    LOSS_RESOLVED = "loss_resolved"
    MESSAGE = "message"
    EXTENSION_REQUESTED = "extension_requested"
    EXTENSION_DECIDED = "extension_decided"
    MODERATION = "moderation"
    REMINDER = "reminder"
    FAVORITE_AVAILABLE = "favorite_available"
    # -- phase 3 ----------------------------------------------------------
    QUESTION_ASKED = "question_asked"
    QUESTION_ANSWERED = "question_answered"
    WANTED_MATCH = "wanted_match"
    WANTED_OFFER = "wanted_offer"
    SAVED_SEARCH_MATCH = "saved_search_match"
    WAITLIST_OPEN = "waitlist_open"
    SUPPORT_REPLY = "support_reply"
    BADGE_EARNED = "badge_earned"


class AppealStatus(str, Enum):
    PENDING = "pending"
    UPHELD = "upheld"          # original decision stays
    OVERTURNED = "overturned"  # original decision reversed


class ExtensionStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"


class LossStatus(str, Enum):
    PENDING = "pending"
    RESOLVED = "resolved"


class ReportReason(str, Enum):
    SPAM = "spam"
    FRAUD = "fraud"
    ABUSE = "abuse"
    NO_SHOW = "no_show"
    FAKE_ITEM = "fake_item"
    OTHER = "other"

    @property
    def label_fa(self) -> str:
        return _REASON_LABELS[self]


_REASON_LABELS = {
    ReportReason.SPAM: "هرزنامه",
    ReportReason.FRAUD: "کلاهبرداری",
    ReportReason.ABUSE: "رفتار توهین‌آمیز",
    ReportReason.NO_SHOW: "عدم حضور در محل تحویل",
    ReportReason.FAKE_ITEM: "آگهی جعلی",
    ReportReason.OTHER: "سایر",
}


class UserReportStatus(str, Enum):
    OPEN = "open"
    DISMISSED = "dismissed"
    ACTIONED = "actioned"


class CouponKind(str, Enum):
    PERCENT = "percent"   # value = percent of rent (1..100)
    FIXED = "fixed"       # value = rials off the rent


class AuditAction(str, Enum):
    CREATE = "create"
    UPDATE = "update"
    DECIDE = "decide"
    PAY = "pay"
    HANDOVER = "handover"
    RETURN = "return"
    INSPECT = "inspect"
    RESOLVE = "resolve"
    CANCEL = "cancel"
    RATE = "rate"
    SUSPEND = "suspend"
    APPEAL = "appeal"
    LOSS = "loss"
    EXTEND = "extend"
    OTHER = "other"


class SortOrder(str, Enum):
    NEWEST = "newest"
    PRICE_ASC = "price_asc"
    PRICE_DESC = "price_desc"
    VALUE_ASC = "value_asc"
    VALUE_DESC = "value_desc"
    OWNER_LEVEL = "owner_level"
    TITLE = "title"


# ---------------------------------------------------------------------------
# phase 3
# ---------------------------------------------------------------------------
class WantedStatus(str, Enum):
    OPEN = "open"            # still looking
    FULFILLED = "fulfilled"  # found an item
    CLOSED = "closed"        # withdrawn / expired


class TicketStatus(str, Enum):
    OPEN = "open"
    ANSWERED = "answered"    # support replied, waiting for the user
    PENDING = "pending"      # user replied, waiting for support
    CLOSED = "closed"

    @property
    def label_fa(self) -> str:
        return _TICKET_STATUS_LABELS[self]


_TICKET_STATUS_LABELS = {
    TicketStatus.OPEN: "باز",
    TicketStatus.ANSWERED: "پاسخ داده شد",
    TicketStatus.PENDING: "در انتظار پشتیبانی",
    TicketStatus.CLOSED: "بسته",
}


class TicketCategory(str, Enum):
    ACCOUNT = "account"
    PAYMENT = "payment"
    RENTAL = "rental"
    BUG = "bug"
    SUGGESTION = "suggestion"
    OTHER = "other"

    @property
    def label_fa(self) -> str:
        return _TICKET_CATEGORY_LABELS[self]


_TICKET_CATEGORY_LABELS = {
    TicketCategory.ACCOUNT: "حساب کاربری",
    TicketCategory.PAYMENT: "پرداخت و کیف پول",
    TicketCategory.RENTAL: "اجاره",
    TicketCategory.BUG: "گزارش خطا",
    TicketCategory.SUGGESTION: "پیشنهاد",
    TicketCategory.OTHER: "سایر",
}


class ItemCondition(str, Enum):
    """Self-declared condition of a second-hand item."""
    NEW = "new"
    LIKE_NEW = "like_new"
    GOOD = "good"
    FAIR = "fair"
    WORN = "worn"

    @property
    def label_fa(self) -> str:
        return _CONDITION_LABELS[self]

    @property
    def grade(self) -> int:
        """5 (new) .. 1 (worn); used by the price advisor."""
        return _CONDITION_GRADES[self]


_CONDITION_LABELS = {
    ItemCondition.NEW: "نو",
    ItemCondition.LIKE_NEW: "در حد نو",
    ItemCondition.GOOD: "سالم",
    ItemCondition.FAIR: "کارکرده",
    ItemCondition.WORN: "فرسوده ولی قابل استفاده",
}

_CONDITION_GRADES = {
    ItemCondition.NEW: 5,
    ItemCondition.LIKE_NEW: 4,
    ItemCondition.GOOD: 3,
    ItemCondition.FAIR: 2,
    ItemCondition.WORN: 1,
}
