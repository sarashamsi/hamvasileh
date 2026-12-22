"""Rental lifecycle (report section 7-3). Single source of truth for transitions."""
from typing import Dict, FrozenSet, List

from ..exceptions import InvalidStateError
from .enums import RentalStatus as S

TRANSITIONS: Dict[S, FrozenSet[S]] = {
    S.SUBMITTED: frozenset({S.AWAITING_PAYMENT, S.REJECTED, S.EXPIRED, S.CANCELLED}),
    S.AWAITING_PAYMENT: frozenset({S.ACTIVE, S.CANCELLED}),
    S.ACTIVE: frozenset({S.IN_RENTAL, S.CANCELLED}),
    S.IN_RENTAL: frozenset({S.RETURNED, S.OVERDUE, S.LOST}),
    S.OVERDUE: frozenset({S.RETURNED, S.LOST}),
    S.RETURNED: frozenset({S.SETTLED, S.UNDER_REVIEW}),
    S.UNDER_REVIEW: frozenset({S.SETTLED}),
    S.SETTLED: frozenset({S.COMPLETED}),
    S.COMPLETED: frozenset(),
    S.REJECTED: frozenset(),
    S.EXPIRED: frozenset(),
    S.CANCELLED: frozenset(),
    S.LOST: frozenset(),
}

TERMINAL = frozenset(s for s, nxt in TRANSITIONS.items() if not nxt)


def can_transition(current: S, new: S) -> bool:
    return new in TRANSITIONS[current]


def assert_transition(current: S, new: S) -> None:
    if not can_transition(current, new):
        raise InvalidStateError(
            f"انتقال از «{current.label_fa}» به «{new.label_fa}» مجاز نیست."
        )


def next_statuses(current: S) -> FrozenSet[S]:
    """All statuses reachable in one step from ``current``."""
    return TRANSITIONS[current]


def is_terminal(status: S) -> bool:
    return status in TERMINAL


def reachable_from(current: S) -> FrozenSet[S]:
    """Every status reachable (in any number of steps) from ``current``."""
    seen = set()
    stack = [current]
    while stack:
        node = stack.pop()
        for nxt in TRANSITIONS[node]:
            if nxt not in seen:
                seen.add(nxt)
                stack.append(nxt)
    return frozenset(seen)


def path_exists(start: S, goal: S) -> bool:
    return start == goal or goal in reachable_from(start)


def shortest_path(start: S, goal: S) -> List[S]:
    """Breadth-first shortest sequence of statuses from ``start`` to ``goal``
    (inclusive). Empty list when unreachable. Useful for docs / admin tooling."""
    if start == goal:
        return [start]
    parents: Dict[S, S] = {}
    queue = [start]
    while queue:
        node = queue.pop(0)
        for nxt in sorted(TRANSITIONS[node], key=lambda s: s.value):
            if nxt in parents or nxt == start:
                continue
            parents[nxt] = node
            if nxt == goal:
                path = [goal]
                while path[-1] != start:
                    path.append(parents[path[-1]])
                return list(reversed(path))
            queue.append(nxt)
    return []


def describe_transitions() -> List[str]:
    """Human-readable (Persian) list of allowed transitions."""
    lines = []
    for src in S:
        targets = TRANSITIONS[src]
        if not targets:
            lines.append(f"{src.label_fa}: پایانی")
            continue
        names = "، ".join(t.label_fa for t in sorted(targets, key=lambda s: s.value))
        lines.append(f"{src.label_fa} ← {names}")
    return lines

