"""One-time handover codes: proves both parties were physically present.

After payment the renter receives a numeric code; at the safe point the owner
types it in. Wrong attempts are counted and the code locks after N tries.
"""
from typing import Optional

from ..domain.enums import RentalStatus as S
from ..domain.models import HandoverCode, Rental
from ..exceptions import HandoverCodeError, NotFoundError
from ..utils import to_english_digits
from .common import get_rental, require_renter
from .context import BaseService


class HandoverCodeService(BaseService):
    def issue(self, uow, rental: Rental) -> str:
        """Create (or replace) the code of ``rental`` inside the caller's tx."""
        code = self.ctx.codes.numeric(self.ctx.settings.handover_code_length)
        existing = uow.handover_codes.get_by_rental(rental.id)
        if existing is None:
            uow.handover_codes.add(HandoverCode(rental_id=rental.id, code=code,
                                                created_at=self._now()))
        else:
            existing.code, existing.attempts, existing.used = code, 0, False
            existing.created_at = self._now()
            uow.handover_codes.update(existing)
        return code

    def verify(self, rental_id: int, code: Optional[str]) -> None:
        """Check a code in its own transaction so failed attempts persist."""
        failed = False
        with self._uow() as uow:
            row = uow.handover_codes.get_by_rental(rental_id)
            if row is None:
                raise HandoverCodeError("برای این اجاره کد تحویل صادر نشده است.")
            if row.used:
                raise HandoverCodeError("این کد قبلاً استفاده شده است.")
            if row.attempts >= self.ctx.settings.handover_code_max_attempts:
                raise HandoverCodeError("کد به دلیل تلاش‌های ناموفق قفل شد؛ کد جدید درخواست کنید.")
            if not code or to_english_digits(code.strip()) != row.code:
                row.attempts += 1
                uow.handover_codes.update(row)
                failed = True
        if failed:
            raise HandoverCodeError("کد تحویل نادرست است.")

    def mark_used(self, uow, rental: Rental) -> None:
        row = uow.handover_codes.get_by_rental(rental.id)
        if row is None:
            raise HandoverCodeError("برای این اجاره کد تحویل صادر نشده است.")
        row.used, row.used_at = True, self._now()
        uow.handover_codes.update(row)

    def reveal(self, renter_id: int, rental_id: int) -> str:
        """The renter can see their own code in the app at any time."""
        with self._uow() as uow:
            rental = get_rental(uow, rental_id)
            require_renter(rental, renter_id, "مشاهدهٔ کد تحویل")
            row = uow.handover_codes.get_by_rental(rental_id)
            if row is None:
                raise NotFoundError("کد تحویلی برای این اجاره وجود ندارد.")
            return row.code

    def regenerate(self, renter_id: int, rental_id: int) -> str:
        with self._uow() as uow:
            rental = get_rental(uow, rental_id)
            require_renter(rental, renter_id, "درخواست کد جدید")
            rental.require_status(S.ACTIVE)
            return self.issue(uow, rental)

    def attempts_left(self, rental_id: int) -> int:
        with self._uow() as uow:
            row = uow.handover_codes.get_by_rental(rental_id)
        if row is None:
            return 0
        return max(0, self.ctx.settings.handover_code_max_attempts - row.attempts)
