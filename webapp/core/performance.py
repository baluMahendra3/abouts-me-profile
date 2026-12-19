import math
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class LCPResult:
    measured: int
    within_target: int
    meets_target: bool | None


def summarize_slow_4g_lcp(durations_ms: Iterable[int | float | Decimal]) -> LCPResult:
    """Evaluate trusted, prefiltered synthetic measurements; do not collect visitor data."""
    measured = within_target = 0
    for duration in durations_ms:
        finite_number = (
            type(duration) is int
            or (type(duration) is float and math.isfinite(duration))
            or (isinstance(duration, Decimal) and duration.is_finite())
        )
        if not finite_number or duration < 0:
            raise ValueError("LCP measurements must be finite, non-negative milliseconds.")
        measured += 1
        if duration <= 3000:
            within_target += 1
    meets_target = None if measured == 0 else within_target * 4 >= measured * 3
    return LCPResult(measured, within_target, meets_target)
