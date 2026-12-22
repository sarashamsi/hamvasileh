"""Campus leaderboards: top lenders, best-rated members, most trusted."""
from collections import Counter
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

from ..domain.enums import RentalStatus as S
from ..domain.models import User
from .common import get_user
from .context import BaseService
from .review import rating_stats

_DONE = (S.SETTLED, S.COMPLETED)


@dataclass(frozen=True)
class LeaderboardRow:
    rank: int
    user_id: int
    name: str
    score: float


@dataclass(frozen=True)
class UniversityRow:
    rank: int
    university_id: int
    name: str
    completed_rentals: int
    members: int


class LeaderboardService(BaseService):
    def top_lenders(self, viewer_id: int, limit: int = 10) -> List[LeaderboardRow]:
        with self._uow() as uow:
            members = self._members(uow, viewer_id)
            counts = Counter(r.owner_id for r in uow.rentals.list_by_statuses(_DONE)
                             if r.owner_id in members)
        return self._rank(members, lambda uid: counts.get(uid, 0), limit)

    def top_renters(self, viewer_id: int, limit: int = 10) -> List[LeaderboardRow]:
        with self._uow() as uow:
            members = self._members(uow, viewer_id)
            counts = Counter(r.renter_id for r in uow.rentals.list_by_statuses(_DONE)
                             if r.renter_id in members)
        return self._rank(members, lambda uid: counts.get(uid, 0), limit)

    def top_rated(self, viewer_id: int, min_reviews: int = 3,
                  limit: int = 10) -> List[LeaderboardRow]:
        with self._uow() as uow:
            members = self._members(uow, viewer_id)
            avgs: Dict[int, float] = {}
            for uid in members:
                avg, count = rating_stats(uow, uid)
                if avg is not None and count >= min_reviews:
                    avgs[uid] = avg
        eligible = {uid: u for uid, u in members.items() if uid in avgs}
        return self._rank(eligible, lambda uid: avgs[uid], limit)

    def most_trusted(self, viewer_id: int, limit: int = 10) -> List[LeaderboardRow]:
        with self._uow() as uow:
            members = self._members(uow, viewer_id)
        return self._rank(members, lambda uid: members[uid].trust_points, limit)

    def my_rank(self, user_id: int) -> Optional[int]:
        """Position of the user among campus lenders (None if not lending)."""
        for row in self.top_lenders(user_id, limit=10_000):
            if row.user_id == user_id:
                return row.rank
        return None

    def universities(self) -> List[UniversityRow]:
        with self._uow() as uow:
            unis = uow.universities.list_all()
            users = uow.users.list_all()
            done = uow.rentals.list_by_statuses(_DONE)
            uni_of = {u.id: u.university_id for u in users}
        per_uni = Counter(uni_of.get(r.owner_id) for r in done)
        members = Counter(u.university_id for u in users if not u.is_admin)
        rows = sorted(unis, key=lambda u: (-per_uni.get(u.id, 0), u.id))
        return [UniversityRow(i, u.id, u.name, per_uni.get(u.id, 0), members.get(u.id, 0))
                for i, u in enumerate(rows, start=1)]

    # -- helpers ----------------------------------------------------------------
    @staticmethod
    def _members(uow, viewer_id: int) -> Dict[int, User]:
        viewer = get_user(uow, viewer_id)
        return {u.id: u for u in uow.users.list_all()
                if not u.is_admin and not u.is_suspended
                and (viewer.is_admin or u.university_id == viewer.university_id)}

    @staticmethod
    def _rank(members: Dict[int, User], score: Callable[[int], float],
              limit: int) -> List[LeaderboardRow]:
        scored = [(score(uid), uid) for uid in members]
        scored = [s for s in scored if s[0] > 0]
        scored.sort(key=lambda s: (-s[0], s[1]))
        rows, rank, prev = [], 0, None
        for i, (value, uid) in enumerate(scored[:max(1, limit)], start=1):
            if value != prev:           # ties share a rank ("competition ranking")
                rank, prev = i, value
            rows.append(LeaderboardRow(rank, uid, members[uid].name, value))
        return rows
