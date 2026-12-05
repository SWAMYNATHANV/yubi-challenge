"""Month arithmetic and business-day calendars."""
import calendar as _cal
from dataclasses import dataclass
from datetime import date, timedelta


def is_month_end(d: date) -> bool:
    return d.day == _cal.monthrange(d.year, d.month)[1]


def add_months(anchor: date, months: int, end_of_month: bool = False) -> date:
    """Shift from a fixed anchor (never iteratively, so the day-of-month cannot drift)."""
    year, month0 = divmod(anchor.year * 12 + anchor.month - 1 + months, 12)
    last = _cal.monthrange(year, month0 + 1)[1]
    day = last if end_of_month and is_month_end(anchor) else min(anchor.day, last)
    return date(year, month0 + 1, day)


BUSINESS_DAY_CONVENTIONS = ("UNADJUSTED", "FOLLOWING", "MODIFIED_FOLLOWING",
                            "PRECEDING", "MODIFIED_PRECEDING")


@dataclass(frozen=True)
class Calendar:
    """Weekend rule plus holidays supplied as data in the term sheet."""
    holidays: frozenset = frozenset()
    weekend: frozenset = frozenset({5, 6})

    def is_business_day(self, d: date) -> bool:
        return d.weekday() not in self.weekend and d not in self.holidays

    def _roll(self, d: date, step: int) -> date:
        while not self.is_business_day(d):
            d += timedelta(days=step)
        return d

    def adjust(self, d: date, convention: str) -> date:
        if convention == "UNADJUSTED":
            return d
        step = 1 if convention.endswith("FOLLOWING") else -1
        rolled = self._roll(d, step)
        if convention.startswith("MODIFIED") and rolled.month != d.month:
            rolled = self._roll(d, -step)
        return rolled
