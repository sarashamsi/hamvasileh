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
from .enums import (ClaimStatus, ItemStatus, PaymentStatus, PaymentType, RentalStatus,
                    ReportPhase, UserType, VerificationStatus)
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
    created_at: Optional[datetime] = None
    id: Optional[int] = None

    @property
    def is_verified(self) -> bool:
        return self.verification_status is VerificationStatus.VERIFIED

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
    created_at: Optional[datetime] = None
    id: Optional[int] = None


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
        return self.rent_amount + self.deposit_amount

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
