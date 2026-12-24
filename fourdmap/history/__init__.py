"""History Lock: append-only evidence rails, TimeSpec, admission, SQLite.

Author: Aziel Eliab only.
"""

from .engine import HistoryEngine
from .timespec import TimeSpecError, compare_intervals, parse_timespec

__all__ = ["HistoryEngine", "TimeSpecError", "compare_intervals", "parse_timespec"]
