"""Time formatting for everything a reader sees (README: Measurement methodology).

Every reported time is in milliseconds: 4 decimals (e.g. 0.4170, 211.8100), but at least
2 significant digits, so values below 0.001 ms get more decimals (e.g. 0.00011, 0.00047).
Only an exact zero prints as 0.0000. Raw CSVs stay in ns; this module only formats.
"""

from __future__ import annotations

import math


def ms_value(v_ms: float) -> str:
    """A time already in ms -> number string (no unit)."""
    v = float(v_ms)
    if math.isnan(v):
        return "nan"
    if v == 0:
        return "0.0000"
    for digits in range(4, 13):
        out = f"{v:.{digits}f}"
        if len(out.lstrip("-").replace(".", "").lstrip("0")) >= 2:
            return out
    return f"{v:.2e}"


def ms(ns: float | str) -> str:
    """Nanoseconds -> ms number string (no unit)."""
    return ms_value(float(ns) / 1e6)


def ms_unit(ns: float | str) -> str:
    """Nanoseconds -> 'x.xxxx ms'."""
    return f"{ms(ns)} ms"


def ms_signed(v_ms: float) -> str:
    """A signed time already in ms -> '+x.xxxx' / '-x.xxxx' (no unit), e.g. a clock offset."""
    s = ms_value(v_ms)
    return s if s.startswith("-") or s == "nan" else "+" + s
