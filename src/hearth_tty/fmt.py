"""Number formatting and tiny text graphics (bars, sparklines)."""

from __future__ import annotations

import time
from collections.abc import Iterable

from rich.text import Text

SPARK = "▁▂▃▄▅▆▇█"

# Status colours never change with the theme (same rule as HEARTH).
OK, WARN, CRIT = "#5dff9e", "#ffb63e", "#ff3b5c"
LEVEL = {"ok": OK, "info": None, "warn": WARN, "crit": CRIT}


def bytes_(n: float | None) -> str:
    if n is None:
        return "—"
    n = float(n)
    for unit in ("B", "K", "M", "G", "T", "P"):
        if abs(n) < 1024 or unit == "P":
            return f"{n:.0f}{unit}" if unit == "B" or n >= 100 else f"{n:.1f}{unit}"
        n /= 1024
    return f"{n:.1f}P"


def bits(bps_bytes: float | None) -> str:
    """Bytes per second → a bit rate."""
    if bps_bytes is None:
        return "—"
    b = float(bps_bytes) * 8
    for unit in ("b", "Kb", "Mb", "Gb", "Tb"):
        if b < 1000 or unit == "Tb":
            return f"{b:.0f} {unit}/s" if unit == "b" or b >= 100 else f"{b:.1f} {unit}/s"
        b /= 1000
    return f"{b:.1f} Tb/s"


def dur(s: float | None) -> str:
    if s is None:
        return "—"
    s = int(s)
    if s < 60:
        return f"{max(0, s)}s"
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m, _ = divmod(s, 60)
    if d:
        return f"{d}d {h}h"
    if h:
        return f"{h}h {m}m"
    return f"{m}m"


def hms(ms: float | None) -> str:
    return time.strftime("%H:%M:%S", time.localtime((ms or 0) / 1000))


def when(ms: float | None) -> str:
    """Today: 09:10:40. Earlier: Sat 09:10 (the log reaches back days once it's filtered)."""
    t = time.localtime((ms or 0) / 1000)
    if time.strftime("%Y%m%d", t) == time.strftime("%Y%m%d"):
        return time.strftime("%H:%M:%S", t)
    return time.strftime("%a %H:%M", t)


def level(pct: float | None, warn: float = 80, crit: float = 95) -> str:
    if pct is None:
        return "ok"
    return "crit" if pct >= crit else "warn" if pct >= warn else "ok"


def bar(pct: float | None, width: int, color: str, empty: str) -> Text:
    """A horizontal gauge: ━━━━━─────"""
    width = max(1, width)
    p = 0.0 if pct is None else max(0.0, min(100.0, float(pct)))
    full = round(p / 100 * width)
    t = Text()
    t.append("━" * full, style=color)
    t.append("─" * (width - full), style=empty)
    return t


def spark(values: Iterable[float | None], width: int, top: float | None = None) -> str:
    """The last `width` values as block characters, scaled to `top` (or the max)."""
    vals = [v for v in values][-width:] if width > 0 else []
    nums = [v for v in vals if v is not None]
    hi = top if top else (max(nums) if nums else 0)
    out = []
    for v in vals:
        if v is None or hi <= 0:
            out.append(" ")
        else:
            i = int(max(0.0, min(1.0, v / hi)) * (len(SPARK) - 1) + 0.5)
            out.append(SPARK[i])
    return "".join(out).rjust(width)
