"""Two-sided public ratings (UC-14) and rating statistics."""
from typing import Optional, Tuple

from ..domain.enums import NotificationKind
from ..domain.enums import RentalStatus as S
from ..domain.models import Rental, Review
from ..exceptions import ValidationError
from ..repositories.base import UnitOfWork
from .common import get_rental, require_party
from .context import BaseService


def rating_stats(uow: UnitOfWork, user_id: int) -> Tuple[Optional[float], int]:
    reviews = uow.reviews.list_for_reviewee(user_id)
    if not reviews:
        return None, 0
    return round(sum(r.rating for r in reviews) / len(reviews), 2), len(reviews)


class ReviewService(BaseService):
    def rate(self, user_id: int, rental_id: int, rating: int, comment: str = "") -> Rental:
        """Each party rates the other once, only after settlement. When both
        have rated, the rental becomes COMPLETED."""
        if isinstance(rating, bool) or not isinstance(rating, int) or not 1 <= rating <= 5:
            raise ValidationError("امتیاز باید عددی از ۱ تا ۵ باشد.")
        with self._uow() as uow:
            rental = get_rental(uow, rental_id)
            require_party(rental, user_id)
            existing = uow.reviews.list_for_rental(rental.id)
            if any(r.reviewer_id == user_id for r in existing):
                raise ValidationError("شما قبلاً برای این اجاره امتیاز ثبت کرده‌اید.")
            rental.require_status(S.SETTLED)
            uow.reviews.add(Review(rental_id=rental.id, reviewer_id=user_id,
                                   reviewee_id=rental.other_party(user_id), rating=rating,
                                   comment=comment, created_at=self.ctx.clock.now()))
            if len(existing) + 1 >= 2:
                rental.transition_to(S.COMPLETED)
                uow.rentals.update(rental)
        self.ctx.notifier.send(rental.other_party(user_id), NotificationKind.REVIEW,
                               "طرف مقابل برای این اجاره امتیاز و نظر ثبت کرد.")
        return rental
