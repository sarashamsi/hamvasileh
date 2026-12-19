"""Public profiles shown before a request / decision (no private data exposed)."""
from dataclasses import dataclass
from typing import Optional

from ..domain.models import User
from ..exceptions import PermissionDeniedError
from .common import get_rental, get_user, get_verified_user
from .context import BaseService
from .review import rating_stats
from .trust import TrustService


@dataclass(frozen=True)
class Profile:
    user_id: int
    name: str
    university: str
    level: int
    level_name: str
    trust_points: int
    good_rentals: int
    rating_avg: Optional[float]
    rating_count: int


class ProfileService(BaseService):
    def __init__(self, ctx, trust: TrustService) -> None:
        super().__init__(ctx)
        self._trust = trust

    def _build(self, uow, user: User) -> Profile:
        lv = self._trust.level_of(user)
        uni = uow.universities.get(user.university_id) if user.university_id else None
        avg, count = rating_stats(uow, user.id)
        return Profile(user.id, user.name, uni.name if uni else "", lv.level, lv.name,
                       user.trust_points, user.good_rentals, avg, count)

    def public_profile(self, viewer_id: int, user_id: int) -> Profile:
        with self._uow() as uow:
            get_verified_user(uow, viewer_id)
            return self._build(uow, get_user(uow, user_id))

    def renter_profile_for_owner(self, owner_id: int, rental_id: int) -> Profile:
        """Activity diagram: owner reviews the applicant's profile and history."""
        with self._uow() as uow:
            rental = get_rental(uow, rental_id)
            if rental.owner_id != owner_id:
                raise PermissionDeniedError("فقط مالک وسیله می‌تواند پروفایل متقاضی را ببیند.")
            return self._build(uow, get_user(uow, rental.renter_id))
