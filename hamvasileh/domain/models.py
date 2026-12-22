"""Plain dataclasses = persistence-agnostic domain entities.

Each maps 1:1 to an ERD table (report section 7-4); ``Rental`` merges
RentalRequest + Contract (1:1 in the ERD) and can be split by the DB layer.
Money is always an integer number of rials.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Sequence

from ..exceptions import InvalidStateError
from .enums import (AppealStatus, AuditAction, ClaimStatus, CouponKind, ExtensionStatus,
                    ItemCondition, ItemStatus, LossStatus, NotificationKind, PaymentStatus,
                    PaymentType, RentalStatus, ReportPhase, ReportReason, TicketCategory,
                    TicketStatus, UserReportStatus, UserType, VerificationStatus,
                    WantedStatus)
from .state_machine import assert_transition
from .trust import TrustLevel, compute_level


@dataclass
class University:
    name: str
    email_domain: str = ""
    city: str = ""
    id: Optional[int] = None


@dataclass
class SafePoint:
    university_id: int
    name: str
    id: Optional[int] = None


@dataclass
class Category:
    name: str
    parent_id: Optional[int] = None
    attributes_schema: Dict[str, Any] = field(default_factory=dict)
    id: Optional[int] = None


@dataclass
class User:
    name: str
    mobile: str
    student_no: Optional[str] = None
    university_id: Optional[int] = None
    user_type: UserType = UserType.STUDENT
    verification_status: VerificationStatus = VerificationStatus.PENDING
    trust_points: int = 0
    good_rentals: int = 0
    # owner_id -> how many positive trust updates from that owner were counted
    positive_from_owners: Dict[int, int] = field(default_factory=dict)
    is_admin: bool = False
    is_suspended: bool = False
    suspension_reason: str = ""
    referred_by: Optional[int] = None
    created_at: Optional[datetime] = None
    id: Optional[int] = None

    @property
    def is_verified(self) -> bool:
        return self.verification_status is VerificationStatus.VERIFIED

    @property
    def can_transact(self) -> bool:
        return self.is_verified and not self.is_suspended

    def trust_level(self, levels: Sequence[TrustLevel]) -> TrustLevel:
        return compute_level(self.trust_points, self.good_rentals, levels)


@dataclass
class Item:
    owner_id: int
    title: str
    daily_price: int          # rials / day (0 = free lending)
    deposit_amount: int       # escrowed deposit, must be <= value
    value: int                # estimated value, compared with the trust cap
    category_id: Optional[int] = None
    description: str = ""
    images: List[str] = field(default_factory=list)       # ItemImage rows in the DB
    attributes: Dict[str, Any] = field(default_factory=dict)  # per-category JSON
    status: ItemStatus = ItemStatus.AVAILABLE
    condition: ItemCondition = ItemCondition.GOOD
    location_note: str = ""                                # e.g. "dorm 3, room 12"
    created_at: Optional[datetime] = None
    id: Optional[int] = None

    @property
    def is_free(self) -> bool:
        return self.daily_price == 0

    @property
    def is_listed(self) -> bool:
        return self.status is ItemStatus.AVAILABLE

    def price_for(self, days: int) -> int:
        return max(0, days) * self.daily_price


@dataclass
class Rental:
    item_id: int
    renter_id: int
    owner_id: int
    start_date: date
    end_date: date
    rent_amount: int
    deposit_amount: int
    status: RentalStatus = RentalStatus.SUBMITTED
    message: str = ""
    safe_point_id: Optional[int] = None
    escrow_ref: Optional[str] = None
    platform_fee: int = 0
    damage_amount: int = 0
    care_score: Optional[int] = None
    late_fee: int = 0
    days_late: int = 0
    insurance_premium: int = 0
    discount_amount: int = 0
    coupon_code: str = ""
    original_end_date: Optional[date] = None
    extension_count: int = 0
    cancel_reason: str = ""
    created_at: Optional[datetime] = None
    approved_at: Optional[datetime] = None
    paid_at: Optional[datetime] = None
    handed_over_at: Optional[datetime] = None
    returned_at: Optional[datetime] = None
    settled_at: Optional[datetime] = None
    id: Optional[int] = None

    @property
    def days(self) -> int:
        return (self.end_date - self.start_date).days

    @property
    def total_due(self) -> int:
        return self.rent_amount + self.deposit_amount + self.insurance_premium

    @property
    def is_insured(self) -> bool:
        return self.insurance_premium > 0

    @property
    def gross_rent(self) -> int:
        """Rent before any coupon discount."""
        return self.rent_amount + self.discount_amount

    def days_late_on(self, day: date) -> int:
        return max(0, (day - self.end_date).days)

    def involves(self, user_id: int) -> bool:
        return user_id in (self.renter_id, self.owner_id)

    def other_party(self, user_id: int) -> int:
        return self.owner_id if user_id == self.renter_id else self.renter_id

    def transition_to(self, new_status: RentalStatus) -> None:
        assert_transition(self.status, new_status)
        self.status = new_status

    def require_status(self, *allowed: RentalStatus) -> None:
        if self.status not in allowed:
            raise InvalidStateError(
                f"این عملیات در وضعیت «{self.status.label_fa}» مجاز نیست."
            )


@dataclass
class Payment:
    rental_id: int
    type: PaymentType
    amount: int
    status: PaymentStatus = PaymentStatus.PAID
    user_id: Optional[int] = None      # counterparty; None = platform account
    gateway_ref: str = ""
    created_at: Optional[datetime] = None
    id: Optional[int] = None


@dataclass
class ConditionReport:
    rental_id: int
    created_by: int
    phase: ReportPhase
    photos: List[str] = field(default_factory=list)
    notes: str = ""
    created_at: Optional[datetime] = None
    id: Optional[int] = None


@dataclass
class DamageClaim:
    rental_id: int
    reported_by: int
    claimed_amount: int
    evidence: List[str] = field(default_factory=list)
    notes: str = ""
    status: ClaimStatus = ClaimStatus.PENDING
    approved_amount: int = 0
    admin_id: Optional[int] = None
    resolution_note: str = ""
    created_at: Optional[datetime] = None
    id: Optional[int] = None


@dataclass
class Review:
    rental_id: int
    reviewer_id: int
    reviewee_id: int
    rating: int
    comment: str = ""
    created_at: Optional[datetime] = None
    id: Optional[int] = None


# ---------------------------------------------------------------------------
# phase-2 entities
# ---------------------------------------------------------------------------
@dataclass
class Appeal:
    """Second-instance review of an arbiter decision on a damage claim."""
    rental_id: int
    claim_id: int
    filed_by: int
    reason: str
    status: AppealStatus = AppealStatus.PENDING
    reviewer_id: Optional[int] = None
    adjusted_amount: int = 0
    resolution_note: str = ""
    created_at: Optional[datetime] = None
    resolved_at: Optional[datetime] = None
    id: Optional[int] = None


@dataclass
class Referral:
    referrer_id: int
    referred_id: int
    rewarded: bool = False
    created_at: Optional[datetime] = None
    rewarded_at: Optional[datetime] = None
    id: Optional[int] = None


@dataclass
class HandoverCode:
    """One-time code shown to the renter; the owner types it at the safe point."""
    rental_id: int
    code: str
    attempts: int = 0
    used: bool = False
    created_at: Optional[datetime] = None
    used_at: Optional[datetime] = None
    id: Optional[int] = None


@dataclass
class LossReport:
    rental_id: int
    reported_by: int
    description: str
    evidence: List[str] = field(default_factory=list)
    police_report_no: str = ""
    status: LossStatus = LossStatus.PENDING
    compensation: int = 0
    admin_id: Optional[int] = None
    resolution_note: str = ""
    created_at: Optional[datetime] = None
    resolved_at: Optional[datetime] = None
    id: Optional[int] = None


@dataclass
class Favorite:
    user_id: int
    item_id: int
    created_at: Optional[datetime] = None
    id: Optional[int] = None


@dataclass
class Message:
    rental_id: int
    sender_id: int
    recipient_id: int
    body: str
    read: bool = False
    created_at: Optional[datetime] = None
    id: Optional[int] = None


@dataclass
class InboxEntry:
    user_id: int
    kind: NotificationKind
    message: str
    read: bool = False
    created_at: Optional[datetime] = None
    id: Optional[int] = None


@dataclass
class Blackout:
    """Period in which the owner does not lend the item (exams, travel, ...)."""
    item_id: int
    start_date: date
    end_date: date
    reason: str = ""
    id: Optional[int] = None

    def overlaps(self, start: date, end: date) -> bool:
        return self.start_date < end and start < self.end_date


@dataclass
class UserReport:
    reporter_id: int
    reported_id: int
    reason: ReportReason
    details: str = ""
    rental_id: Optional[int] = None
    status: UserReportStatus = UserReportStatus.OPEN
    admin_id: Optional[int] = None
    admin_note: str = ""
    created_at: Optional[datetime] = None
    id: Optional[int] = None


@dataclass
class Block:
    blocker_id: int
    blocked_id: int
    created_at: Optional[datetime] = None
    id: Optional[int] = None


@dataclass
class AuditEntry:
    actor_id: Optional[int]
    action: AuditAction
    entity: str
    entity_id: Optional[int]
    details: str = ""
    created_at: Optional[datetime] = None
    id: Optional[int] = None


@dataclass
class Coupon:
    code: str
    kind: CouponKind
    value: int
    max_uses: int = 0                  # 0 = unlimited
    per_user_limit: int = 1
    min_rent: int = 0
    max_discount: int = 0              # 0 = no cap (only meaningful for PERCENT)
    valid_from: Optional[datetime] = None
    valid_until: Optional[datetime] = None
    active: bool = True
    used_count: int = 0
    created_by: Optional[int] = None
    id: Optional[int] = None

    def is_valid_at(self, moment: datetime) -> bool:
        if not self.active:
            return False
        if self.valid_from and moment < self.valid_from:
            return False
        if self.valid_until and moment > self.valid_until:
            return False
        return self.max_uses == 0 or self.used_count < self.max_uses


@dataclass
class CouponRedemption:
    coupon_id: int
    user_id: int
    rental_id: int
    discount: int
    created_at: Optional[datetime] = None
    id: Optional[int] = None


@dataclass
class ExtensionRequest:
    rental_id: int
    requested_by: int
    new_end_date: date
    extra_rent: int
    status: ExtensionStatus = ExtensionStatus.PENDING
    note: str = ""
    created_at: Optional[datetime] = None
    decided_at: Optional[datetime] = None
    id: Optional[int] = None



# ---------------------------------------------------------------------------
# phase-3 entities
# ---------------------------------------------------------------------------
@dataclass
class Question:
    """Public question on a listing, answered by the owner (Q&A)."""
    item_id: int
    asker_id: int
    body: str
    answer: str = ""
    hidden: bool = False
    created_at: Optional[datetime] = None
    answered_at: Optional[datetime] = None
    id: Optional[int] = None

    @property
    def is_answered(self) -> bool:
        return bool(self.answer)


@dataclass
class WantedAd:
    """"Looking for ..." post: a student asks the campus for an item."""
    user_id: int
    university_id: Optional[int]
    title: str
    description: str = ""
    max_daily_price: Optional[int] = None
    needed_from: Optional[date] = None
    needed_to: Optional[date] = None
    status: WantedStatus = WantedStatus.OPEN
    offers: List[int] = field(default_factory=list)   # item ids offered by owners
    created_at: Optional[datetime] = None
    closed_at: Optional[datetime] = None
    id: Optional[int] = None

    @property
    def is_open(self) -> bool:
        return self.status is WantedStatus.OPEN


@dataclass
class SavedSearch:
    """Stored search; the user is alerted when a new matching item is listed."""
    user_id: int
    name: str
    query: str = ""
    category_id: Optional[int] = None
    max_price: Optional[int] = None
    free_only: bool = False
    alerts: bool = True
    match_count: int = 0
    created_at: Optional[datetime] = None
    last_alert_at: Optional[datetime] = None
    id: Optional[int] = None


@dataclass
class WaitlistEntry:
    """User waits for an item that is booked in the wanted period."""
    item_id: int
    user_id: int
    start_date: date
    end_date: date
    notified: bool = False
    created_at: Optional[datetime] = None
    notified_at: Optional[datetime] = None
    id: Optional[int] = None

    def overlaps(self, start: date, end: date) -> bool:
        return self.start_date < end and start < self.end_date


@dataclass
class SupportTicket:
    user_id: int
    subject: str
    category: TicketCategory = TicketCategory.OTHER
    status: TicketStatus = TicketStatus.OPEN
    rental_id: Optional[int] = None
    assigned_to: Optional[int] = None
    priority: int = 2          # 1 = high, 2 = normal, 3 = low
    satisfaction: Optional[int] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    closed_at: Optional[datetime] = None
    id: Optional[int] = None

    @property
    def is_closed(self) -> bool:
        return self.status is TicketStatus.CLOSED


@dataclass
class TicketMessage:
    ticket_id: int
    author_id: int
    body: str
    from_staff: bool = False
    created_at: Optional[datetime] = None
    id: Optional[int] = None


@dataclass
class ItemView:
    item_id: int
    user_id: int
    created_at: Optional[datetime] = None
    id: Optional[int] = None


@dataclass
class NotificationPreference:
    """Per-user muted notification kinds (stored as enum values)."""
    user_id: int
    muted: List[str] = field(default_factory=list)
    quiet_digest: bool = False
    id: Optional[int] = None

    def is_muted(self, kind: NotificationKind) -> bool:
        return kind.value in self.muted


@dataclass
class UserBadge:
    user_id: int
    code: str
    awarded_at: Optional[datetime] = None
    id: Optional[int] = None
