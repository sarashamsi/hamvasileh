"""Rental lifecycle (report section 7-3). Single source of truth for transitions."""
from typing import Dict, FrozenSet

from ..exceptions import InvalidStateError
from .enums import RentalStatus as S

TRANSITIONS: Dict[S, FrozenSet[S]] = {
    S.SUBMITTED: frozenset({S.AWAITING_PAYMENT, S.REJECTED, S.EXPIRED, S.CANCELLED}),
    S.AWAITING_PAYMENT: frozenset({S.ACTIVE, S.CANCELLED}),
    S.ACTIVE: frozenset({S.IN_RENTAL, S.CANCELLED}),
    S.IN_RENTAL: frozenset({S.RETURNED}),          # phase 2: OVERDUE
    S.RETURNED: frozenset({S.SETTLED, S.UNDER_REVIEW}),
    S.UNDER_REVIEW: frozenset({S.SETTLED}),
    S.SETTLED: frozenset({S.COMPLETED}),
    S.COMPLETED: frozenset(),
    S.REJECTED: frozenset(),
    S.EXPIRED: frozenset(),
    S.CANCELLED: frozenset(),
}

TERMINAL = frozenset(s for s, nxt in TRANSITIONS.items() if not nxt)


def can_transition(current: S, new: S) -> bool:
    return new in TRANSITIONS[current]


def assert_transition(current: S, new: S) -> None:
    if not can_transition(current, new):
        raise InvalidStateError(
            f"انتقال از «{current.label_fa}» به «{new.label_fa}» مجاز نیست."
        )
