"""Referral program: a verified user invites a classmate with a code; when the
invited user's first rental completes, the inviter earns trust points."""
from typing import List, Optional

from ..domain.enums import NotificationKind
from ..domain.enums import RentalStatus as S
from ..domain.models import Referral, User
from ..exceptions import NotFoundError, ValidationError
from .common import get_user
from .context import BaseService
from .identity import IdentityService
from .trust import TrustService

_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"   # no 0/O/1/I confusion
_PREFIX = "HV"


def encode_code(user_id: int) -> str:
    """Deterministic, reversible referral code: ``HV`` + base-32 of (id * 7919)."""
    n = user_id * 7919
    out = ""
    while n:
        n, r = divmod(n, len(_ALPHABET))
        out = _ALPHABET[r] + out
    return _PREFIX + (out or _ALPHABET[0])


def decode_code(code: str) -> Optional[int]:
    code = (code or "").strip().upper()
    if not code.startswith(_PREFIX) or len(code) <= len(_PREFIX):
        return None
    n = 0
    for ch in code[len(_PREFIX):]:
        if ch not in _ALPHABET:
            return None
        n = n * len(_ALPHABET) + _ALPHABET.index(ch)
    if n % 7919:
        return None
    return n // 7919


class ReferralService(BaseService):
    def __init__(self, ctx, identity: IdentityService, trust: TrustService) -> None:
        super().__init__(ctx)
        self._identity = identity
        self._trust = trust

    def code_for(self, user_id: int) -> str:
        with self._uow() as uow:
            get_user(uow, user_id)
        return encode_code(user_id)

    def register_with_code(self, name: str, mobile: str, student_no: str, university_id: int,
                           referral_code: str) -> User:
        referrer_id = decode_code(referral_code)
        with self._uow() as uow:
            referrer = uow.users.get(referrer_id) if referrer_id else None
            if referrer is None or not referrer.is_verified:
                raise NotFoundError("کد معرف نامعتبر است.")
        user = self._identity.register(name, mobile, student_no, university_id)
        with self._uow() as uow:
            fresh = get_user(uow, user.id)
            fresh.referred_by = referrer.id
            uow.users.update(fresh)
            uow.referrals.add(Referral(referrer_id=referrer.id, referred_id=user.id,
                                       created_at=self._now()))
        user.referred_by = referrer.id
        return user

    def reward_if_eligible(self, referred_id: int) -> bool:
        """Call after a rental completes. Rewards the inviter at most once per
        invitee and at most ``max_rewarded_referrals`` times in total."""
        s = self.ctx.settings
        change = None
        with self._uow() as uow:
            ref = uow.referrals.get_by_referred(referred_id)
            if ref is None or ref.rewarded:
                return False
            if not any(r.status is S.COMPLETED for r in uow.rentals.list_for_user(referred_id)):
                return False
            already = sum(1 for r in uow.referrals.list_by_referrer(ref.referrer_id) if r.rewarded)
            if already >= s.max_rewarded_referrals:
                return False
            change = self._trust.apply_points(uow, ref.referrer_id, s.referral_bonus_points)
            ref.rewarded, ref.rewarded_at = True, self._now()
            uow.referrals.update(ref)
            referrer_id = ref.referrer_id
        self._notify(referrer_id, NotificationKind.REFERRAL_REWARD,
                     f"دوست معرفی‌شدهٔ شما اولین اجاره‌اش را کامل کرد؛ "
                     f"{s.referral_bonus_points} امتیاز اعتماد گرفتید.")
        self._trust.announce(change)
        return True

    def my_referrals(self, user_id: int) -> List[Referral]:
        with self._uow() as uow:
            get_user(uow, user_id)
            return uow.referrals.list_by_referrer(user_id)

    def stats(self, user_id: int) -> dict:
        refs = self.my_referrals(user_id)
        return {"invited": len(refs), "rewarded": sum(1 for r in refs if r.rewarded),
                "code": encode_code(user_id)}

    @staticmethod
    def validate_code_format(code: str) -> None:
        if decode_code(code) is None:
            raise ValidationError("قالب کد معرف نادرست است.")
