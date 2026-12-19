"""Pure trust-level logic (no I/O, no config import)."""
from dataclasses import dataclass
from typing import Optional, Sequence


@dataclass(frozen=True)
class TrustLevel:
    level: int
    name: str
    min_points: int
    min_good_rentals: int
    max_item_value: int  # rials


@dataclass(frozen=True)
class CareRule:
    points_delta: int
    good_rental: bool


def compute_level(points: int, good_rentals: int, levels: Sequence[TrustLevel]) -> TrustLevel:
    """Highest level whose points AND good-rental minimums are both satisfied.

    The level is always *derived*, never stored, so a drop in points lowers
    the level automatically.
    """
    best = levels[0]
    for lv in levels:
        if points >= lv.min_points and good_rentals >= lv.min_good_rentals:
            best = lv
    return best


def next_level(current: TrustLevel, levels: Sequence[TrustLevel]) -> Optional[TrustLevel]:
    for lv in levels:
        if lv.level == current.level + 1:
            return lv
    return None
