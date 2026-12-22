"""All tunable business parameters in one place.

The report states these are defaults to be calibrated during the pilot, so they
live in an immutable ``Settings`` object that is injected into the services
(tests / pilot can pass a different instance without touching code).
"""
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Dict, Tuple

from .domain.trust import CareRule, TrustLevel

TRUST_LEVELS: Tuple[TrustLevel, ...] = (
    TrustLevel(1, "تازه‌وارد", 0, 0, 5_000_000),
    TrustLevel(2, "قابل اعتماد", 3, 1, 20_000_000),
    TrustLevel(3, "معتمد", 8, 3, 50_000_000),
    TrustLevel(4, "ممتاز", 15, 6, 100_000_000),
    TrustLevel(5, "سفیر", 25, 10, 250_000_000),
)

# Owner's care score (1..5) -> trust points delta and "good rental" flag.
CARE_POINTS: Dict[int, CareRule] = {
    5: CareRule(+30, True),
    4: CareRule(+20, True),
    3: CareRule(0, False),
    2: CareRule(-20, False),
    1: CareRule(-40, False),
}

DAMAGE_PENALTY_POINTS = -60  # arbiter-confirmed damage (good rentals are also halved)

PLATFORM_FEE_BPS = 1_000  # basis points: 1000 = 10 %

# --- phase 2 defaults ------------------------------------------------------
LATE_FEE_MULTIPLIER_BPS = 15_000   # 150 % of the daily price per late day
LATE_PENALTY_POINTS_PER_DAY = -5   # trust points per late day
LATE_PENALTY_MAX_POINTS = -30      # cap of the lateness penalty
INSURANCE_PREMIUM_BPS = 300        # 3 % of the item value
INSURANCE_MIN_PREMIUM = 20_000
INSURANCE_COVERAGE_BPS = 7_000     # pays 70 % of (value - deposit) on loss
REFERRAL_BONUS_POINTS = 10
MAX_REWARDED_REFERRALS = 5
WEEKLY_DISCOUNT_BPS = 1_000        # 10 % off for 7+ days
MONTHLY_DISCOUNT_BPS = 2_500       # 25 % off for 30+ days


@dataclass(frozen=True)
class Settings:
    platform_fee_bps: int = PLATFORM_FEE_BPS
    trust_levels: Tuple[TrustLevel, ...] = TRUST_LEVELS
    care_points: Dict[int, CareRule] = field(default_factory=lambda: dict(CARE_POINTS))
    damage_penalty_points: int = DAMAGE_PENALTY_POINTS
    # Anti-collusion: positive points from the same owner count only N times.
    max_positive_per_owner: int = 2
    request_ttl: timedelta = timedelta(hours=48)   # owner must answer within
    payment_ttl: timedelta = timedelta(hours=24)   # renter must pay within
    # -- phase 2 ---------------------------------------------------------
    max_rental_days: int = 60
    max_advance_days: int = 120                    # how far ahead a booking can start
    late_fee_multiplier_bps: int = LATE_FEE_MULTIPLIER_BPS
    late_penalty_points_per_day: int = LATE_PENALTY_POINTS_PER_DAY
    late_penalty_max_points: int = LATE_PENALTY_MAX_POINTS
    insurance_premium_bps: int = INSURANCE_PREMIUM_BPS
    insurance_min_premium: int = INSURANCE_MIN_PREMIUM
    insurance_coverage_bps: int = INSURANCE_COVERAGE_BPS
    appeal_window: timedelta = timedelta(days=3)
    referral_bonus_points: int = REFERRAL_BONUS_POINTS
    max_rewarded_referrals: int = MAX_REWARDED_REFERRALS
    require_handover_code: bool = False
    handover_code_length: int = 6
    handover_code_max_attempts: int = 5
    weekly_discount_bps: int = WEEKLY_DISCOUNT_BPS
    monthly_discount_bps: int = MONTHLY_DISCOUNT_BPS
    max_extensions: int = 2
    max_message_length: int = 1_000
    auto_suspend_reports: int = 3                  # open reports that auto-suspend
    reminder_before: timedelta = timedelta(days=1)
    # -- phase 3 ---------------------------------------------------------
    max_question_length: int = 500
    max_open_wanted_per_user: int = 5
    max_saved_searches: int = 10
    max_waitlist_per_user: int = 20
    max_ticket_message_length: int = 2_000
    view_dedupe_window: timedelta = timedelta(hours=1)
    recently_viewed_limit: int = 20
    price_round_to: int = 10_000                   # rials
    co2_grams_per_million_rial: int = 2_500        # rough "avoided purchase" estimate

    def __post_init__(self) -> None:
        if not 0 <= self.platform_fee_bps <= 10_000:
            raise ValueError("platform_fee_bps must be within 0..10000")
        levels = self.trust_levels
        if not levels or levels[0].min_points != 0 or levels[0].min_good_rentals != 0:
            raise ValueError("first trust level must start at 0 points / 0 good rentals")
        for a, b in zip(levels, levels[1:]):
            if not (b.level == a.level + 1 and b.min_points >= a.min_points
                    and b.min_good_rentals >= a.min_good_rentals
                    and b.max_item_value >= a.max_item_value):
                raise ValueError("trust levels must be consecutive and monotonic")
        if set(self.care_points) != {1, 2, 3, 4, 5}:
            raise ValueError("care_points must define scores 1..5")
        for name in ("late_fee_multiplier_bps", "insurance_premium_bps",
                     "insurance_coverage_bps", "weekly_discount_bps", "monthly_discount_bps"):
            if getattr(self, name) < 0:
                raise ValueError(f"{name} must not be negative")
        if self.insurance_coverage_bps > 10_000:
            raise ValueError("insurance_coverage_bps must be within 0..10000")
        if self.weekly_discount_bps > 10_000 or self.monthly_discount_bps > 10_000:
            raise ValueError("discounts must be within 0..10000")
        if self.max_rental_days < 1 or self.max_advance_days < 0:
            raise ValueError("rental window settings are invalid")
        if not 4 <= self.handover_code_length <= 10:
            raise ValueError("handover_code_length must be within 4..10")
        for name in ("max_question_length", "max_open_wanted_per_user", "max_saved_searches",
                     "max_waitlist_per_user", "max_ticket_message_length", "price_round_to"):
            if getattr(self, name) < 1:
                raise ValueError(f"{name} must be positive")
        if self.late_penalty_points_per_day > 0 or self.late_penalty_max_points > 0:
            raise ValueError("late penalties must be zero or negative")

    def with_overrides(self, **changes) -> "Settings":
        """Copy with some fields replaced (Settings is frozen)."""
        from dataclasses import replace
        return replace(self, **changes)

    def level_names(self) -> Dict[int, str]:
        return {lv.level: lv.name for lv in self.trust_levels}
