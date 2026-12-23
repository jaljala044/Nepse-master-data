"""Shared supported-history boundary (P163).

Continuous supported market history begins 2015-01-01. Records dated
2011-01-01..2014-12-31 are QUARANTINED_LEGACY / EXCLUDED_PRE_2015 and
must not enter active canonical datasets, validation gates, indicator/
feature generation, backtests, scanner initialization, admission or
release checks. Missing pre-2015 history is an explicit exclusion —
never silently treated as valid data.

Dataset builders import ``record_in_window`` / ``iter_supported`` so
regenerated partitions cannot reintroduce excluded records. The
quarantine tool itself lives in ``tools/p163_legacy_data_quarantine.py``;
this module is the stable import surface for pipeline code.
"""
from datetime import date

WINDOW_START = date(2011, 1, 1)
WINDOW_END = date(2014, 12, 31)
SUPPORTED_HISTORY_START = date(2015, 1, 1)
WINDOW_LABEL = "QUARANTINED_LEGACY_PRE_2015"
EXCLUDED_LABEL = "EXCLUDED_PRE_2015"


def in_window(d: date) -> bool:
    return WINDOW_START <= d <= WINDOW_END


def record_in_window(value: str) -> bool:
    """True when an ISO-ish date string falls inside the window.

    Accepts YYYY-MM-DD (and YYYY/M/D). Non-ISO values return False —
    callers with fiscal-year or week columns should use the richer
    classifier in p163_legacy_data_quarantine instead.
    """
    v = (value or "").strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d"):
        try:
            from datetime import datetime
            return in_window(datetime.strptime(v, fmt).date())
        except ValueError:
            continue
    return False
