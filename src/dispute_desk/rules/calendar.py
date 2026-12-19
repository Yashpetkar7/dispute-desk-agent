"""UAE business-day calendar (Saturday/Sunday weekend plus public holidays)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from ..config import REFERENCE_DIR
from ..contracts import ensure, require

_DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def to_date(value: date | str) -> date:
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


@dataclass(frozen=True)
class BusinessCalendar:
    weekend: frozenset[int] = frozenset({5, 6})  # Saturday, Sunday
    holidays: frozenset[date] = field(default_factory=frozenset)
    approximate: frozenset[date] = field(default_factory=frozenset)

    @classmethod
    def from_file(cls, path: Path | None = None) -> "BusinessCalendar":
        data = json.loads((path or REFERENCE_DIR / "uae_holidays.json").read_text(encoding="utf-8"))
        weekend = frozenset(_DAY_NAMES.index(d) for d in data.get("weekend", ["Saturday", "Sunday"]))
        hols = [h for h in data["holidays"]]
        return cls(
            weekend=weekend,
            holidays=frozenset(date.fromisoformat(h["date"]) for h in hols),
            approximate=frozenset(date.fromisoformat(h["date"]) for h in hols if h.get("approximate")),
        )

    def is_business_day(self, d: date | str) -> bool:
        d = to_date(d)
        return d.weekday() not in self.weekend and d not in self.holidays

    def add_business_days(self, start: date | str, n: int) -> date:
        """The date that ends `n` complete business days after `start`.

        The day the clock starts (`start`) is never counted, matching wording
        like "within 2 complete business days" of receipt.

        requires: n >= 0; the week has at least one working day
        ensures:  for n > 0 the result is a business day after `start`, with exactly n business
                  days from `start` to it; for n == 0 the result is `start`
        """
        require(n >= 0, "n must be >= 0")
        require(len(self.weekend) < 7, "a calendar needs at least one working day a week")
        s = d = to_date(start)
        counted = 0
        while counted < n:
            d += timedelta(days=1)
            if self.is_business_day(d):
                counted += 1
        if n > 0:
            ensure(d > s and self.is_business_day(d), f"{d} is not a business day after {s}")
            ensure(self.business_days_between(s, d) == n, f"{s} + {n} business days counted wrongly")
        else:
            ensure(d == s, "adding 0 business days must not move the date")
        return d

    def business_days_between(self, start: date | str, end: date | str) -> int:
        """Business days after `start` up to and including `end` (0 if end <= start)."""
        s, e = to_date(start), to_date(end)
        if e <= s:
            return 0
        count, d = 0, s
        while d < e:
            d += timedelta(days=1)
            if self.is_business_day(d):
                count += 1
        ensure(0 <= count <= (e - s).days, "business days can't exceed calendar days")
        return count

    def covers(self, d: date | str) -> bool:
        """True if the holiday table has dates for that year. Outside it, only weekends are known."""
        return to_date(d).year in {h.year for h in self.holidays}

    def touches_approximate_holiday(self, start: date | str, end: date | str) -> bool:
        s, e = to_date(start), to_date(end)
        return any(s < h <= e for h in self.approximate)


@lru_cache(maxsize=1)
def default_calendar() -> BusinessCalendar:
    return BusinessCalendar.from_file()
