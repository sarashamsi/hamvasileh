"""Shared lookup/guard helpers (operate inside an open unit of work)."""
from typing import Optional

from ..domain.models import Category, Item, Rental, SafePoint, University, User
from ..exceptions import (BlockedError, NotFoundError, NotVerifiedError, PermissionDeniedError,
                          SuspendedError, ValidationError)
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
    if user.is_suspended:
        raise SuspendedError("حساب کاربری شما توسط مدیر سیستم تعلیق شده است.")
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


def get_university(uow: UnitOfWork, university_id: int) -> University:
    uni = uow.universities.get(university_id)
    if uni is None:
        raise NotFoundError("دانشگاه پیدا نشد.")
    return uni


def get_category(uow: UnitOfWork, category_id: int) -> Category:
    cat = uow.categories.get(category_id)
    if cat is None:
        raise NotFoundError("دسته‌بندی پیدا نشد.")
    return cat


def get_owned_item(uow: UnitOfWork, owner_id: int, item_id: int) -> Item:
    item = get_item(uow, item_id)
    if item.owner_id != owner_id:
        raise PermissionDeniedError("فقط مالک می‌تواند این وسیله را مدیریت کند.")
    return item


def require_owner(rental: Rental, user_id: int, action: str = "این عملیات") -> None:
    if rental.owner_id != user_id:
        raise PermissionDeniedError(f"{action} فقط برای مالک وسیله مجاز است.")


def require_renter(rental: Rental, user_id: int, action: str = "این عملیات") -> None:
    if rental.renter_id != user_id:
        raise PermissionDeniedError(f"{action} فقط برای مستأجر مجاز است.")


def require_party_or_admin(uow: UnitOfWork, rental: Rental, user_id: int) -> User:
    user = get_user(uow, user_id)
    if not (user.is_admin or rental.involves(user_id)):
        raise PermissionDeniedError("اجازهٔ دسترسی به این اجاره را ندارید.")
    return user


def require_not_blocked(uow: UnitOfWork, a: int, b: int) -> None:
    if uow.blocks.is_blocked_either_way(a, b):
        raise BlockedError("امکان تعامل با این کاربر وجود ندارد.")


def require_text(value: Optional[str], label: str, max_length: int = 0) -> str:
    if value is None or not str(value).strip():
        raise ValidationError(f"{label} الزامی است.")
    text = str(value).strip()
    if max_length and len(text) > max_length:
        raise ValidationError(f"{label} نباید بیشتر از {max_length} نویسه باشد.")
    return text


def require_in_range(value: int, low: int, high: int, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ValidationError(f"{label} باید عددی بین {low} و {high} باشد.")
    return value



def require_same_university(a: User, b: User) -> None:
    if a.university_id is None or a.university_id != b.university_id:
        raise PermissionDeniedError("این امکان فقط میان کاربران یک دانشگاه فعال است.")


def require_date_range(start, end, label: str = "بازه") -> None:
    from datetime import date as _date
    if not isinstance(start, _date) or not isinstance(end, _date):
        raise ValidationError(f"{label} نامعتبر است.")
    if end <= start:
        raise ValidationError("تاریخ پایان باید بعد از تاریخ شروع باشد.")
