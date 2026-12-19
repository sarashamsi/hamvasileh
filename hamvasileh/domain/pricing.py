"""Pure money calculations (no I/O, no config import).

All amounts are integer rials; every function rounds DOWN so the platform never
charges a renter more than the displayed price. Rates are in basis points
(1 bps = 0.01 %).
"""
from dataclasses import dataclass
from typing import Optional

BPS = 10_000


def apply_bps(amount: int, bps: int) -> int:
    """``amount * bps / 10000`` rounded down; negative inputs are treated as 0."""
    if amount <= 0 or bps <= 0:
        return 0
    return amount * bps // BPS


def platform_fee(rent: int, fee_bps: int) -> int:
    return apply_bps(rent, fee_bps)


def duration_discount_bps(days: int, weekly_bps: int, monthly_bps: int) -> int:
    """Long-rental discount tier: 30+ days -> monthly, 7+ days -> weekly."""
    if days >= 30:
        return monthly_bps
    if days >= 7:
        return weekly_bps
    return 0


def rent_for(daily_price: int, days: int, weekly_bps: int = 0, monthly_bps: int = 0) -> int:
    """Total rent for ``days`` days after the duration discount."""
    gross = max(0, daily_price) * max(0, days)
    discount = apply_bps(gross, duration_discount_bps(days, weekly_bps, monthly_bps))
    return gross - discount


def late_fee(daily_price: int, days_late: int, multiplier_bps: int, cap: int) -> int:
    """Late fee = days_late * daily_price * multiplier, never above ``cap``
    (the part of the deposit that is still free)."""
    if days_late <= 0 or cap <= 0:
        return 0
    raw = apply_bps(daily_price * days_late, multiplier_bps)
    return min(raw, cap)


def late_penalty_points(days_late: int, per_day: int, max_points: int) -> int:
    """Trust-point penalty for a late return (both arguments are <= 0)."""
    if days_late <= 0:
        return 0
    return max(days_late * per_day, max_points)


def insurance_premium(item_value: int, premium_bps: int, min_premium: int) -> int:
    if item_value <= 0:
        return 0
    return max(apply_bps(item_value, premium_bps), min_premium)


def insurance_payout(item_value: int, deposit: int, coverage_bps: int) -> int:
    """What the insurance pool adds on top of the forfeited deposit on loss."""
    uncovered = max(0, item_value - deposit)
    return apply_bps(uncovered, coverage_bps)


@dataclass(frozen=True)
class CouponTerms:
    kind: str            # "percent" | "fixed"
    value: int
    min_rent: int = 0
    max_discount: int = 0


def coupon_discount(rent: int, terms: CouponTerms) -> int:
    """Discount a coupon gives on ``rent``; 0 when not applicable.
    The discount never exceeds the rent itself."""
    if rent <= 0 or rent < terms.min_rent:
        return 0
    if terms.kind == "percent":
        pct = max(0, min(100, terms.value))
        discount = rent * pct // 100
        if terms.max_discount:
            discount = min(discount, terms.max_discount)
    else:
        discount = max(0, terms.value)
    return min(discount, rent)


@dataclass(frozen=True)
class Settlement:
    """Breakdown of an escrow distribution."""
    owner: int
    renter: int
    platform: int

    @property
    def total(self) -> int:
        return self.owner + self.renter + self.platform


def settlement(rent: int, deposit: int, fee_bps: int, damage: int = 0, late: int = 0,
               premium: int = 0) -> Settlement:
    """owner = rent - fee + damage + late ; renter = deposit - damage - late ;
    platform = fee + premium. Raises when deductions exceed the deposit."""
    if damage < 0 or late < 0:
        raise ValueError("deductions must not be negative")
    if damage + late > deposit:
        raise ValueError("deductions exceed the deposit")
    fee = platform_fee(rent, fee_bps)
    return Settlement(owner=rent - fee + damage + late, renter=deposit - damage - late,
                      platform=fee + premium)


@dataclass(frozen=True)
class Quote:
    """Price preview shown before sending a request."""
    days: int
    gross_rent: int
    duration_discount: int
    coupon_discount: int
    rent: int
    deposit: int
    insurance: int
    fee_included: int

    @property
    def total(self) -> int:
        return self.rent + self.deposit + self.insurance


def build_quote(daily_price: int, days: int, deposit: int, fee_bps: int, weekly_bps: int = 0,
                monthly_bps: int = 0, coupon: Optional[CouponTerms] = None,
                insurance: int = 0) -> Quote:
    gross = max(0, daily_price) * max(0, days)
    after_duration = rent_for(daily_price, days, weekly_bps, monthly_bps)
    c_discount = coupon_discount(after_duration, coupon) if coupon else 0
    rent = after_duration - c_discount
    return Quote(days=days, gross_rent=gross, duration_discount=gross - after_duration,
                 coupon_discount=c_discount, rent=rent, deposit=deposit, insurance=insurance,
                 fee_included=platform_fee(rent, fee_bps))
