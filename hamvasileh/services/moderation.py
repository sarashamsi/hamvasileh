"""User reports, suspensions and personal blocks."""
from typing import List

from ..domain.enums import NotificationKind, ReportReason, UserReportStatus
from ..domain.models import Block, User, UserReport
from ..exceptions import DuplicateError, InvalidStateError, NotFoundError, ValidationError
from .common import get_admin, get_rental, get_user, get_verified_user, require_party
from .context import BaseService


class ModerationService(BaseService):
    # -- reports ------------------------------------------------------------
    def report_user(self, reporter_id: int, reported_id: int, reason: ReportReason,
                    details: str = "", rental_id: int = None) -> UserReport:
        if reporter_id == reported_id:
            raise ValidationError("نمی‌توانید خودتان را گزارش کنید.")
        if not isinstance(reason, ReportReason):
            raise ValidationError("دلیل گزارش نامعتبر است.")
        suspended = False
        with self._uow() as uow:
            get_verified_user(uow, reporter_id)
            reported = get_user(uow, reported_id)
            if rental_id is not None:
                rental = get_rental(uow, rental_id)
                require_party(rental, reporter_id)
                if not rental.involves(reported_id):
                    raise ValidationError("کاربر گزارش‌شده طرف این اجاره نیست.")
            open_against = [r for r in uow.user_reports.list_against(reported_id)
                            if r.status is UserReportStatus.OPEN]
            if any(r.reporter_id == reporter_id for r in open_against):
                raise DuplicateError("شما قبلاً این کاربر را گزارش کرده‌اید.")
            report = UserReport(reporter_id=reporter_id, reported_id=reported_id, reason=reason,
                                details=details.strip(), rental_id=rental_id,
                                created_at=self._now())
            uow.user_reports.add(report)
            reporters = {r.reporter_id for r in open_against} | {reporter_id}
            if (len(reporters) >= self.ctx.settings.auto_suspend_reports
                    and not reported.is_suspended and not reported.is_admin):
                reported.is_suspended = True
                reported.suspension_reason = "تعلیق خودکار به دلیل گزارش‌های متعدد"
                uow.users.update(reported)
                suspended = True
        if suspended:
            self._notify(reported_id, NotificationKind.MODERATION,
                         "حساب شما به دلیل گزارش‌های متعدد موقتاً تعلیق شد تا مدیر بررسی کند.")
        return report

    def open_reports(self, admin_id: int) -> List[UserReport]:
        with self._uow() as uow:
            get_admin(uow, admin_id)
            return uow.user_reports.list_open()

    def close_report(self, admin_id: int, report_id: int, actioned: bool,
                     note: str = "") -> UserReport:
        with self._uow() as uow:
            get_admin(uow, admin_id)
            report = uow.user_reports.get(report_id)
            if report is None:
                raise NotFoundError("گزارش پیدا نشد.")
            if report.status is not UserReportStatus.OPEN:
                raise InvalidStateError("این گزارش قبلاً بررسی شده است.")
            report.status = UserReportStatus.ACTIONED if actioned else UserReportStatus.DISMISSED
            report.admin_id, report.admin_note = admin_id, note
            uow.user_reports.update(report)
        return report

    # -- suspension ---------------------------------------------------------
    def suspend(self, admin_id: int, user_id: int, reason: str) -> User:
        with self._uow() as uow:
            get_admin(uow, admin_id)
            user = get_user(uow, user_id)
            if user.is_admin:
                raise ValidationError("حساب مدیر قابل تعلیق نیست.")
            user.is_suspended, user.suspension_reason = True, reason.strip()
            uow.users.update(user)
        self._notify(user_id, NotificationKind.MODERATION,
                     f"حساب شما تعلیق شد. دلیل: {reason.strip() or 'نقض قوانین'}")
        return user

    def unsuspend(self, admin_id: int, user_id: int) -> User:
        with self._uow() as uow:
            get_admin(uow, admin_id)
            user = get_user(uow, user_id)
            user.is_suspended, user.suspension_reason = False, ""
            uow.users.update(user)
        self._notify(user_id, NotificationKind.MODERATION, "تعلیق حساب شما برداشته شد.")
        return user

    def suspended_users(self, admin_id: int) -> List[User]:
        with self._uow() as uow:
            get_admin(uow, admin_id)
            return [u for u in uow.users.list_all() if u.is_suspended]

    # -- personal blocks ----------------------------------------------------
    def block(self, blocker_id: int, blocked_id: int) -> Block:
        if blocker_id == blocked_id:
            raise ValidationError("نمی‌توانید خودتان را مسدود کنید.")
        with self._uow() as uow:
            get_user(uow, blocker_id)
            get_user(uow, blocked_id)
            if uow.blocks.find(blocker_id, blocked_id):
                raise DuplicateError("این کاربر قبلاً مسدود شده است.")
            b = Block(blocker_id=blocker_id, blocked_id=blocked_id, created_at=self._now())
            uow.blocks.add(b)
        return b

    def unblock(self, blocker_id: int, blocked_id: int) -> None:
        with self._uow() as uow:
            b = uow.blocks.find(blocker_id, blocked_id)
            if b is None:
                raise NotFoundError("این کاربر مسدود نشده است.")
            uow.blocks.delete(b.id)

    def blocked_ids(self, user_id: int) -> List[int]:
        with self._uow() as uow:
            return [b.blocked_id for b in uow.blocks.list_by_blocker(user_id)]
