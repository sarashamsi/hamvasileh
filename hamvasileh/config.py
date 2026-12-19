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
