"""Shared lookup/guard helpers (operate inside an open unit of work)."""
from typing import Optional

from ..domain.models import Item, Rental, SafePoint, User
from ..exceptions import NotFoundError, NotVerifiedError, PermissionDeniedError, ValidationError
from ..repositories.base import UnitOfWork


def get_user(uow: UnitOfWork, user_id: int) -> User:
    user = uow.users.get(user_id)
    if user is None:
        raise NotFoundError("کاربر پیدا نشد.")
    return user


def get_verified_user(uow: UnitOfWork, user_id: int) -> User:
    user = get_user(uow, user_id)
    if not user.is_verified:
        raise NotVerifiedError("هویت دانشگاهی شما هنوز تأیید نشده است.")
    return user


def get_admin(uow: UnitOfWork, user_id: int) -> User:
    user = get_user(uow, user_id)
    if not user.is_admin:
        raise PermissionDeniedError("این عملیات فقط برای مدیر سیستم مجاز است.")
    return user


def get_item(uow: UnitOfWork, item_id: int) -> Item:
    item = uow.items.get(item_id)
    if item is None:
        raise NotFoundError("وسیله پیدا نشد.")
    return item


def get_rental(uow: UnitOfWork, rental_id: int) -> Rental:
    rental = uow.rentals.get(rental_id)
    if rental is None:
        raise NotFoundError("درخواست/قرارداد اجاره پیدا نشد.")
    return rental


def get_safe_point(uow: UnitOfWork, safe_point_id: int) -> SafePoint:
    sp = uow.safe_points.get(safe_point_id)
    if sp is None:
        raise NotFoundError("نقطه امن پیدا نشد.")
    return sp


def require_party(rental: Rental, user_id: int) -> None:
    if not rental.involves(user_id):
        raise PermissionDeniedError("شما طرف این اجاره نیستید.")


def require_positive_int(value: Optional[int], label: str, allow_zero: bool = False) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{label} باید عدد صحیح باشد.")
    if value < 0 or (value == 0 and not allow_zero):
        raise ValidationError(f"{label} نامعتبر است.")
    return value
