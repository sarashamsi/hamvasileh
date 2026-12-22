"""iCalendar (.ics) export of a user's rentals so pickups and returns show up
in Google Calendar / Outlook / phone calendars."""
from datetime import date, datetime, timedelta
from typing import List

from ..domain.models import Rental
from .common import get_rental, get_user, require_party
from .context import BaseService

_ACTIVE = ("awaiting_payment", "active", "in_rental", "overdue")


def ics_escape(text: str) -> str:
    return (text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\n", "\\n"))


def ics_date(d: date) -> str:
    return d.strftime("%Y%m%d")


def ics_stamp(moment: datetime) -> str:
    return moment.strftime("%Y%m%dT%H%M%SZ")


def fold(line: str, limit: int = 75) -> List[str]:
    """RFC 5545 line folding (continuation lines start with a space)."""
    out, chunk = [], line
    while len(chunk.encode("utf-8")) > limit:
        cut = limit
        while len(chunk[:cut].encode("utf-8")) > limit:
            cut -= 1
        out.append(chunk[:cut])
        chunk = " " + chunk[cut:]
    out.append(chunk)
    return out


class CalendarExportService(BaseService):
    def rental_events(self, user_id: int, rental: Rental, title: str, place: str) -> List[str]:
        role = "تحویل گرفتن" if rental.renter_id == user_id else "تحویل دادن"
        back = "بازگرداندن" if rental.renter_id == user_id else "پس گرفتن"
        stamp = ics_stamp(self._now())
        events = []
        for kind, day, verb in (("start", rental.start_date, role),
                                ("end", rental.end_date, back)):
            events += [
                "BEGIN:VEVENT",
                f"UID:hamvasileh-rental-{rental.id}-{kind}@hamvasileh",
                f"DTSTAMP:{stamp}",
                f"DTSTART;VALUE=DATE:{ics_date(day)}",
                f"DTEND;VALUE=DATE:{ics_date(day + timedelta(days=1))}",
                f"SUMMARY:{ics_escape(f'{verb} «{title}»')}",
                f"LOCATION:{ics_escape(place)}",
                f"DESCRIPTION:{ics_escape(f'اجارهٔ شمارهٔ {rental.id} در هم‌وسیله')}",
                "END:VEVENT",
            ]
        return events

    def rental_ics(self, user_id: int, rental_id: int) -> str:
        with self._uow() as uow:
            rental = get_rental(uow, rental_id)
            require_party(rental, user_id)
            rows = [self._describe(uow, rental)]
        return self._calendar(user_id, rows)

    def my_calendar(self, user_id: int) -> str:
        """All upcoming / ongoing rentals of the user in one calendar."""
        with self._uow() as uow:
            get_user(uow, user_id)
            rows = [self._describe(uow, r) for r in uow.rentals.list_for_user(user_id)
                    if r.status.value in _ACTIVE]
        return self._calendar(user_id, rows)

    # -- helpers -------------------------------------------------------------
    @staticmethod
    def _describe(uow, rental: Rental):
        item = uow.items.get(rental.item_id)
        sp = uow.safe_points.get(rental.safe_point_id) if rental.safe_point_id else None
        return rental, (item.title if item else f"وسیله {rental.item_id}"), (sp.name if sp else "")

    def _calendar(self, user_id: int, rows) -> str:
        lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Hamvasileh//Rentals//FA",
                 "CALSCALE:GREGORIAN", "X-WR-CALNAME:هم‌وسیله"]
        for rental, title, place in rows:
            lines += self.rental_events(user_id, rental, title, place)
        lines.append("END:VCALENDAR")
        return "\r\n".join(part for line in lines for part in fold(line)) + "\r\n"
