"""Small shared helpers: money / digit formatting, Jalali dates, text, paging."""
import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Generic, Iterable, List, Optional, Sequence, Tuple, TypeVar

T = TypeVar("T")

_FA_DIGITS = "۰۱۲۳۴۵۶۷۸۹"
_AR_DIGITS = "٠١٢٣٤٥٦٧٨٩"
_TO_FA = str.maketrans("0123456789", _FA_DIGITS)
_TO_EN = str.maketrans(_FA_DIGITS + _AR_DIGITS, "0123456789" * 2)

JALALI_MONTHS = ("فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
                 "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند")
WEEKDAYS_FA = ("دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه", "شنبه", "یکشنبه")


# -- money ------------------------------------------------------------------
def fmt_rial(amount: int) -> str:
    return f"{amount:,} ریال"


def fmt_toman(amount: int) -> str:
    """Rials -> toman text (1 toman = 10 rials), rounded down."""
    return f"{amount // 10:,} تومان"


def fmt_rial_fa(amount: int) -> str:
    """Same as :func:`fmt_rial` with Persian digits and separator."""
    return to_persian_digits(f"{amount:,}").replace(",", "٬") + " ریال"


def parse_amount(text: str) -> int:
    """Parse user input such as ``"۱٬۲۰۰٬۰۰۰"``, ``"1,200,000"`` or ``"2m"``."""
    if text is None:
        raise ValueError("empty amount")
    cleaned = to_english_digits(str(text)).strip().lower()
    cleaned = re.sub(r"[,\s٬_]|ریال|rial", "", cleaned)
    multiplier = 1
    if cleaned.endswith("k"):
        multiplier, cleaned = 1_000, cleaned[:-1]
    elif cleaned.endswith("m"):
        multiplier, cleaned = 1_000_000, cleaned[:-1]
    if not cleaned or not re.fullmatch(r"\d+(\.\d+)?", cleaned):
        raise ValueError(f"invalid amount: {text!r}")
    return int(float(cleaned) * multiplier)


def percent(part: int, whole: int, digits: int = 1) -> float:
    if whole <= 0:
        return 0.0
    return round(100.0 * part / whole, digits)


# -- digits / text ------------------------------------------------------------
def to_persian_digits(text: str) -> str:
    return str(text).translate(_TO_FA)


def to_english_digits(text: str) -> str:
    return str(text).translate(_TO_EN)


def normalize_fa(text: str) -> str:
    """Unify Arabic/Persian letter variants and whitespace for searching."""
    if not text:
        return ""
    text = text.replace("ي", "ی").replace("ك", "ک").replace("‌", " ")
    text = to_english_digits(text)
    return re.sub(r"\s+", " ", text).strip().casefold()


def normalize_mobile(mobile: str) -> str:
    """``+98 912-111 1111`` / ``۰۹۱۲۱۱۱۱۱۱۱`` -> ``09121111111``."""
    digits = re.sub(r"\D", "", to_english_digits(mobile or ""))
    if digits.startswith("0098"):
        digits = "0" + digits[4:]
    elif digits.startswith("98") and len(digits) == 12:
        digits = "0" + digits[2:]
    elif digits.startswith("9") and len(digits) == 10:
        digits = "0" + digits
    return digits


def mask_mobile(mobile: str) -> str:
    """``09121234567`` -> ``0912***4567`` (for public display)."""
    if not mobile or len(mobile) < 8:
        return "***"
    return mobile[:4] + "*" * (len(mobile) - 8) + mobile[-4:]


def truncate(text: str, limit: int, suffix: str = "…") -> str:
    if limit <= 0:
        return ""
    if len(text) <= limit:
        return text
    return text[: max(0, limit - len(suffix))] + suffix


def slugify(text: str) -> str:
    text = normalize_fa(text)
    text = re.sub(r"[^\w\s-]", "", text)
    return re.sub(r"[\s_-]+", "-", text).strip("-")


def pluralize_fa(count: int, noun: str) -> str:
    """Persian nouns stay singular after numbers: ``3 روز``."""
    return f"{to_persian_digits(count)} {noun}"


# -- Jalali calendar ----------------------------------------------------------
def gregorian_to_jalali(gy: int, gm: int, gd: int) -> Tuple[int, int, int]:
    """Convert a Gregorian date to Jalali (algorithm by K. Borkowski / jdf)."""
    g_d_m = (0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)
    gy2 = gy + 1 if gm > 2 else gy
    days = (355666 + (365 * gy) + ((gy2 + 3) // 4) - ((gy2 + 99) // 100)
            + ((gy2 + 399) // 400) + gd + g_d_m[gm - 1])
    jy = -1595 + (33 * (days // 12053))
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm = 1 + (days // 31)
        jd = 1 + (days % 31)
    else:
        jm = 7 + ((days - 186) // 30)
        jd = 1 + ((days - 186) % 30)
    return jy, jm, jd


def jalali_to_gregorian(jy: int, jm: int, jd: int) -> Tuple[int, int, int]:
    jy += 1595
    days = -355668 + (365 * jy) + ((jy // 33) * 8) + (((jy % 33) + 3) // 4) + jd
    days += (jm - 1) * 31 if jm < 7 else ((jm - 7) * 30) + 186
    gy = 400 * (days // 146097)
    days %= 146097
    if days > 36524:
        days -= 1
        gy += 100 * (days // 36524)
        days %= 36524
        if days >= 365:
            days += 1
    gy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        gy += (days - 1) // 365
        days = (days - 1) % 365
    gd = days + 1
    leap = (gy % 4 == 0 and gy % 100 != 0) or (gy % 400 == 0)
    month_days = (0, 31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
    gm = 0
    for gm in range(1, 13):
        if gd <= month_days[gm]:
            break
        gd -= month_days[gm]
    return gy, gm, gd


def to_jalali(d: date) -> Tuple[int, int, int]:
    return gregorian_to_jalali(d.year, d.month, d.day)


def from_jalali(jy: int, jm: int, jd: int) -> date:
    return date(*jalali_to_gregorian(jy, jm, jd))


def fmt_jalali(d: Optional[date], persian_digits: bool = True, long: bool = False) -> str:
    """``2026-11-14`` -> ``۱۴۰۵/۰۸/۲۳`` (or ``۲۳ آبان ۱۴۰۵`` with ``long``)."""
    if d is None:
        return "-"
    if isinstance(d, datetime):
        d = d.date()
    jy, jm, jd = to_jalali(d)
    text = f"{jd} {JALALI_MONTHS[jm - 1]} {jy}" if long else f"{jy:04d}/{jm:02d}/{jd:02d}"
    return to_persian_digits(text) if persian_digits else text


def parse_jalali(text: str) -> date:
    """Parse ``1405/08/23`` or ``۱۴۰۵-۰۸-۲۳`` into a Gregorian ``date``."""
    parts = re.split(r"[/\-.]", to_english_digits(text.strip()))
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        raise ValueError(f"invalid Jalali date: {text!r}")
    jy, jm, jd = (int(p) for p in parts)
    if not (1 <= jm <= 12 and 1 <= jd <= 31) or (jm > 6 and jd > 30):
        raise ValueError(f"invalid Jalali date: {text!r}")
    return from_jalali(jy, jm, jd)


def weekday_fa(d: date) -> str:
    return WEEKDAYS_FA[d.weekday()]


def days_between(start: date, end: date) -> int:
    return (end - start).days


# -- collections --------------------------------------------------------------
@dataclass(frozen=True)
class Page(Generic[T]):
    items: List[T]
    page: int
    per_page: int
    total: int

    @property
    def pages(self) -> int:
        return max(1, -(-self.total // self.per_page)) if self.per_page else 1

    @property
    def has_next(self) -> bool:
        return self.page < self.pages

    @property
    def has_prev(self) -> bool:
        return self.page > 1


def paginate(items: Sequence[T], page: int = 1, per_page: int = 20) -> Page:
    page = max(1, int(page))
    per_page = max(1, min(int(per_page), 200))
    start = (page - 1) * per_page
    return Page(list(items[start:start + per_page]), page, per_page, len(items))


def chunked(items: Iterable[T], size: int) -> List[List[T]]:
    if size <= 0:
        raise ValueError("size must be positive")
    out: List[List[T]] = []
    for it in items:
        if not out or len(out[-1]) >= size:
            out.append([])
        out[-1].append(it)
    return out


def unique_by(items: Iterable[T], key) -> List[T]:
    seen = set()
    out = []
    for it in items:
        k = key(it)
        if k not in seen:
            seen.add(k)
            out.append(it)
    return out
