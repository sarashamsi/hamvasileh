"""Registration, university identity verification, login (UC-01..03)."""
import re
from typing import Optional

from ..domain.enums import NotificationKind, UserType, VerificationStatus
from ..domain.models import University, User
from ..exceptions import DuplicateError, NotFoundError, NotVerifiedError, ValidationError
from .common import get_admin, get_user
from .context import BaseService

_MOBILE_RE = re.compile(r"^09\d{9}$")


class IdentityService(BaseService):
    # -- bootstrap / administration -------------------------------------
    def bootstrap_admin(self, name: str, mobile: str) -> User:
        """Create an admin account (call from a CLI / migration, not from the API)."""
        self._validate_mobile(mobile)
        with self._uow() as uow:
            if uow.users.get_by_mobile(mobile):
                raise DuplicateError("این شماره موبایل قبلاً ثبت شده است.")
            admin = User(name=name.strip(), mobile=mobile, is_admin=True,
                         verification_status=VerificationStatus.VERIFIED,
                         created_at=self.ctx.clock.now())
            uow.users.add(admin)
        return admin

    def register_university(self, admin_id: int, name: str, email_domain: str = "",
                            city: str = "") -> University:
        if not name.strip():
            raise ValidationError("نام دانشگاه الزامی است.")
        with self._uow() as uow:
            get_admin(uow, admin_id)
            uni = University(name=name.strip(), email_domain=email_domain, city=city)
            uow.universities.add(uni)
        return uni

    # -- sign-up ---------------------------------------------------------
    def register(self, name: str, mobile: str, student_no: str, university_id: int) -> User:
        """Create an UNVERIFIED student account."""
        if not name or not name.strip():
            raise ValidationError("نام الزامی است.")
        if not student_no or not student_no.strip():
            raise ValidationError("شماره دانشجویی الزامی است.")
        self._validate_mobile(mobile)
        with self._uow() as uow:
            if uow.universities.get(university_id) is None:
                raise NotFoundError("دانشگاه پیدا نشد.")
            if uow.users.get_by_mobile(mobile):
                raise DuplicateError("این شماره موبایل قبلاً ثبت شده است.")
            if uow.users.get_by_student_no(student_no.strip()):
                raise DuplicateError("این شماره دانشجویی قبلاً ثبت شده است.")
            user = User(name=name.strip(), mobile=mobile, student_no=student_no.strip(),
                        university_id=university_id, user_type=UserType.STUDENT,
                        created_at=self.ctx.clock.now())
            uow.users.add(user)
        return user

    def verify_identity(self, user_id: int) -> bool:
        """Ask the university (mock/SSO). Sets VERIFIED or REJECTED; may be retried."""
        with self._uow() as uow:
            user = get_user(uow, user_id)
            if user.is_verified:
                return True
            uni = uow.universities.get(user.university_id) if user.university_id else None
            ok = bool(uni) and self.ctx.verifier.verify_student(uni, user.student_no or "", user.mobile)
            user.verification_status = VerificationStatus.VERIFIED if ok else VerificationStatus.REJECTED
            uow.users.update(user)
        if ok:
            self.ctx.notifier.send(user_id, NotificationKind.IDENTITY,
                                   "هویت دانشگاهی شما تأیید شد؛ خوش آمدید!")
        else:
            self.ctx.notifier.send(user_id, NotificationKind.IDENTITY,
                                   "احراز هویت دانشگاهی ناموفق بود. اطلاعات ثبت‌نام را بررسی کنید.")
        return ok

    def sign_up_flow(self, name: str, mobile: str, student_no: str, university_id: int) -> User:
        """Activity diagram: register -> verify; failure sends the user back to sign-up."""
        user = self.register(name, mobile, student_no, university_id)
        if not self.verify_identity(user.id):
            raise NotVerifiedError("احراز هویت دانشگاهی ناموفق بود.")
        with self._uow() as uow:
            return get_user(uow, user.id)

    def login(self, mobile: str) -> User:
        """Mock login by mobile. Real version: SMS OTP / password + session token."""
        with self._uow() as uow:
            user = uow.users.get_by_mobile(mobile)
        if user is None:
            raise NotFoundError("کاربری با این شماره ثبت‌نام نکرده است.")
        return user

    def get_user(self, user_id: int) -> User:
        with self._uow() as uow:
            return get_user(uow, user_id)

    @staticmethod
    def _validate_mobile(mobile: Optional[str]) -> None:
        if not mobile or not _MOBILE_RE.match(mobile):
            raise ValidationError("شماره موبایل باید ۱۱ رقم و با ۰۹ شروع شود.")
