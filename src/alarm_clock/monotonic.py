# SPDX-License-Identifier: GPL-3.0-or-later

import dataclasses
import datetime as dt
import time
from typing import Any, final, overload


@final
@dataclasses.dataclass(frozen=True, slots=True, order=True, kw_only=True)
class TimePoint:
    """Analogous to `datetime.datetime`, but using the clock from
`time.monotonic_ns` (and thus not aligned to any wall clock or system clock).
Still supports addition and subtraction with itself and `datetime.timedelta`
similar to `datetime.datetime`. `now()` static method gets value from
`time.monotonic_ns`. Has microsecond precision, just like `datetime.datetime`,
so as to not introduce rounding errors with math operations."""
    microseconds: int

    def __post_init__(self, /) -> None:
        if not isinstance(self.microseconds, int):  # type: ignore
            raise TypeError("timestamp_us must be an int")

    @staticmethod
    def now() -> TimePoint:
        return TimePoint(microseconds=(time.monotonic_ns() + 500) // 1000)

    def __add__(self, other: dt.timedelta, /) -> TimePoint:
        if not isinstance(other, dt.timedelta):  # type: ignore
            return NotImplemented
        other_us: int = other // dt.timedelta(microseconds=1)
        return TimePoint(microseconds=self.microseconds + other_us)

    __radd__ = __add__

    @overload
    def __sub__(self, other: dt.timedelta, /) -> TimePoint:
        ...

    @overload
    def __sub__(self, other: TimePoint, /) -> dt.timedelta:
        ...

    def __sub__(self, other: Any, /) -> Any:
        match other:
            case TimePoint():
                return dt.timedelta(
                    microseconds=self.microseconds - other.microseconds
                )
            case dt.timedelta():
                other_us: int = other // dt.timedelta(microseconds=1)
                return TimePoint(microseconds=self.microseconds - other_us)
            case _:
                return NotImplemented
