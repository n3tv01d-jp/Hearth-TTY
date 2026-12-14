"""Daily / weekly / 30-day reports: GET /api/report, laid out as a HEARTH screen with KAGARI reading it out."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from datetime import date
from urllib.parse import urlencode

from rich.console import Group, RenderableType
from rich.table import Table
from rich.text import Text

from . import fmt
from .fmt import CRIT, OK, WARN

KINDS = {1: ("DAILY REPORT", "日報"), 7: ("WEEKLY REPORT", "週報"), 30: ("30-DAY REPORT", "月報")}


class ReportError(Exception):
    pass


def fetch(hub: str, node: str | None, days: int, timeout: float = 10.0) -> dict:
    q = urlencode({k: v for k, v in (("node", node), ("days", days)) if v})
    req = urllib.request.Request(f"{hub}/api/report?{q}", headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read(4 << 20))
    except urllib.error.HTTPError as e:
        if e.code == 503:
            raise ReportError("this hub keeps no history (its database is unavailable)") from None
        raise ReportError(f"the hub answered HTTP {e.code}") from None
    except (OSError, ValueError) as e:
        raise ReportError(f"couldn't reach the hub ({getattr(e, 'reason', None) or e})") from None
    if not isinstance(data, dict) or not isinstance(data.get("summary"), dict):
        raise ReportError("the hub sent something that isn't a report")
    return data


def _day(d: str, long: bool = False) -> str:
    try:
        dt = date.fromisoformat(d)
    except (TypeError, ValueError):
        return str(d)
    return dt.strftime("%A" if long else "%a %d")


def _when(ms: float | None, days: int) -> str:
    if not ms:
        return ""
    return time.strftime("%H:%M" if days == 1 else "%a %H:%M", time.localtime(ms / 1000))


def kagari_line(r: dict, days: int) -> dict:
    """What KAGARI says about the report (the dashboard's daily / weekly lines)."""
    s = r.get("summary") or {}
    inc = sum((r.get("incidents") or {}).values()) if isinstance(r.get("incidents"), dict) else s.get("incidents", 0)
    if not s.get("minutes"):
        return {"kao": "(・・?)", "en": "I haven't watched this machine long enough for a report yet. Check back later~",
                "jp": "データがまだありません。"}
    if days == 1:
        bits = [f"Daily report! CPU averaged {s.get('cpu_avg')}% and peaked at {s.get('cpu_peak') or 0:.0f}% at {_when(s.get('cpu_peak_t'), 1)}"]
        if s.get("hot_peak") is not None:
            bits.append(f"hottest was {s['hot_peak']:.0f}°C at {_when(s.get('hot_peak_t'), 1)}")
        bits.append(f"we moved ▼{fmt.bytes_(s.get('rx_bytes'))} ▲{fmt.bytes_(s.get('tx_bytes'))}")
        tail = f"{inc} incident{'s' if inc != 1 else ''} logged." if inc else "Zero incidents — perfect day!"
        return {"kao": "(｀・ω・´)📋", "en": f"{', '.join(bits)}. {tail}", "jp": "本日の報告です。"}
    span = "week" if days == 7 else f"{days} days"
    bits = [f"{'Weekly' if days == 7 else f'{days}-day'} report! CPU averaged {s.get('cpu_avg')}%"]
    if r.get("hottest_day") and r["hottest_day"].get("hot") is not None:
        bits.append(f"{_day(r['hottest_day']['day'], True)} was the hottest day at {r['hottest_day']['hot']:.0f}°C")
    top = (r.get("containers") or [None])[0]
    if top and top.get("cpu_h", 0) >= 0.1:
        bits.append(f"{top['name']} burned the most CPU ({top['cpu_h']:.1f} core-hours)")
    disk = (r.get("disks") or [None])[0]
    if disk and disk.get("delta", 0) > 100 * 1024**2:
        bits.append(f"{disk['mount']} grew by {fmt.bytes_(disk['delta'])}")
    tail = f"{inc} incident{'s' if inc != 1 else ''} this {span}." if inc else f"Not one incident all {span}!"
    return {"kao": "(｀・ω・´)📋", "en": f"{', '.join(bits)}. {tail}", "jp": "週間報告です。" if days == 7 else "月間報告です。"}


def render(r: dict, days: int, name: str, pal: dict, width: int = 100) -> RenderableType:
    p = pal
    s = r.get("summary") or {}
    title, jp = KINDS.get(days, (f"{days}-DAY REPORT", "報告"))
    head = Text(no_wrap=True, overflow="ellipsis")
    head.append(f"◢ {title} ", style=f"bold {p['a1']}")
    head.append(f"{jp} ◣  ", style=f"bold {p['a2']}")
    head.append(name.upper(), style=f"bold {p['text']}")
    since = r.get("since")
    if since:
        head.append(f" · since {time.strftime('%a %d %b %H:%M', time.localtime(since / 1000))}", style=p["dim"])
    cov = r.get("coverage")
    if cov is not None:
        head.append(f" · watched {cov * 100:.0f}% of the time", style=WARN if cov < 0.8 else p["dim"])

    k = kagari_line(r, days)
    say = Text()
    say.append(f"{k['kao']} ", style=f"bold {p['a2']}")
    say.append("KAGARI » ", style=f"bold {p['a1']}")
    say.append(k["en"], style=p["text"])
    say.append(f"  {k['jp']}", style=p["dim"])

    rows: list[RenderableType] = [head, Text(""), say, Text("")]
    if not s.get("minutes"):
        return Group(*rows)

    # ── headline numbers ──
    inc = r.get("incidents") or {}
    tiles = Table.grid(expand=True, padding=(0, 2))
    for _ in range(5):
        tiles.add_column(ratio=1)

    def tile(label: str, big: str, small: str = "", col: str | None = None) -> Text:
        t = Text()
        t.append(label + "\n", style=f"bold {p['dim']}")
        t.append(big, style=f"bold {col or p['a1']}")
        if small:
            t.append("\n" + small, style=p["dim"])
        return t

    peak = s.get("cpu_peak")
    tiles.add_row(
        tile("CPU AVG", f"{s.get('cpu_avg', 0)}%", f"peak {peak or 0:.0f}% {_when(s.get('cpu_peak_t'), days)}"),
        tile("HOTTEST", f"{s['hot_peak']:.0f}°C" if s.get("hot_peak") is not None else "—",
             _when(s.get("hot_peak_t"), days), p["a2"]),
        tile("TRAFFIC", f"▼{fmt.bytes_(s.get('rx_bytes'))}", f"▲{fmt.bytes_(s.get('tx_bytes'))}", p["a3"]),
        tile("INCIDENTS", str(inc.get("warn", 0) + inc.get("crit", 0)) if inc else str(s.get("incidents", 0)),
             f"{inc.get('warn', 0)} warn · {inc.get('crit', 0)} crit" if inc else "",
             CRIT if inc.get("crit") else WARN if inc.get("warn") else OK),
        tile("WATCHED", fmt.dur((s.get("minutes") or 0) * 60), f"{cov * 100:.1f}% coverage" if cov is not None else ""),
    )
    rows += [tiles, Text("")]

    def section(label: str, jp_: str) -> Text:
        t = Text()
        t.append(f"◢ {label} ", style=f"bold {p['a1']}")
        t.append(jp_, style=p["a2"])
        t.append(" " + "─" * max(0, width - len(label) - len(jp_) * 2 - 4), style=p["faint"])
        return t

    # ── day by day ──
    daily = r.get("daily") or []
    if daily and days > 1:
        hot_day = (r.get("hottest_day") or {}).get("day")
        busy_day = (r.get("busiest_day") or {}).get("day")
        tb = Table(box=None, padding=(0, 2), header_style=f"bold {p['dim']}", show_edge=False)
        tb.add_column("DAY", no_wrap=True)
        tb.add_column("CPU AVG", no_wrap=True)
        tb.add_column("PEAK", justify="right", no_wrap=True)
        tb.add_column("MEM", justify="right", no_wrap=True)
        tb.add_column("HOT", justify="right", no_wrap=True)
        tb.add_column("▼ RX", justify="right", no_wrap=True)
        tb.add_column("▲ TX", justify="right", no_wrap=True)
        tb.add_column("INC", justify="right", no_wrap=True)
        top_cpu = max([d.get("cpu_avg") or 0 for d in daily] + [1])
        for d in daily:
            name_t = Text(_day(d.get("day")), style=p["text"])
            if d.get("day") == busy_day:
                name_t.append(" ⚡", style=p["a1"])
            if d.get("day") == hot_day:
                name_t.append(" ♨", style=p["a2"])
            bar = fmt.bar((d.get("cpu_avg") or 0) / top_cpu * 100, 12, p["a1"], p["faint"])
            bar.append(f" {d.get('cpu_avg', 0):.1f}%", style=p["text"])
            n_inc = d.get("incidents") or 0
            tb.add_row(name_t, bar,
                       Text(f"{d.get('cpu_max') or 0:.0f}%", style=p["dim"]),
                       Text(f"{d.get('mem_avg') or 0:.0f}%", style=p["dim"]),
                       Text(f"{d['hot']:.0f}°" if d.get("hot") is not None else "—", style=p["a2"]),
                       Text(fmt.bytes_(d.get("rx")), style=p["a3"]),
                       Text(fmt.bytes_(d.get("tx")), style=p["a3"]),
                       Text(str(n_inc) if n_inc else "·", style=WARN if n_inc else p["faint"]))
        rows += [section("DAY BY DAY", "日別"), tb, Text("")]

    # ── containers ──
    cts = [c for c in r.get("containers") or [] if isinstance(c, dict)]
    if cts:
        tb = Table(box=None, padding=(0, 2), header_style=f"bold {p['dim']}", show_edge=False)
        tb.add_column("UNIT", no_wrap=True, overflow="ellipsis", max_width=36)
        tb.add_column("CPU", no_wrap=True)
        tb.add_column("MEM PEAK", justify="right", no_wrap=True)
        top = max([c.get("cpu_h") or 0 for c in cts] + [0.01])
        for c in cts:
            bar = fmt.bar((c.get("cpu_h") or 0) / top * 100, 20, p["a3"], p["faint"])
            bar.append(f" {c.get('cpu_h') or 0:.2f} core-h", style=p["text"])
            tb.add_row(Text(str(c.get("name")), style=p["text"]), bar, Text(fmt.bytes_(c.get("mem_max")), style=p["dim"]))
        rows += [section("HEAVIEST UNITS", "艦隊"), tb, Text("")]

    # ── disks, restarts, beacons ──
    extra: list[RenderableType] = []
    for dk in r.get("disks") or []:
        delta = dk.get("delta") or 0
        if abs(delta) < 1024**2:
            continue  # unchanged
        t = Text(no_wrap=True)
        t.append(f"{dk.get('mount'):<16} ", style=p["text"])
        grew = f"{'+' if delta >= 0 else '−'}{fmt.bytes_(abs(delta))}"
        t.append(f"{grew:<8}", style=WARN if delta > 10 * 1024**3 else p["a1"])
        t.append(f"  now {fmt.bytes_(dk.get('used'))}/{fmt.bytes_(dk.get('total'))}", style=p["dim"])
        extra.append(t)
    if extra:
        rows += [section("STORAGE GROWTH", "記憶域"), *extra, Text("")]

    rs = r.get("restarts") or []
    if rs:
        lines = []
        for x in rs:
            t = Text(no_wrap=True)
            t.append(f"↻ {x.get('name')} ", style=p["text"])
            t.append(f"×{x.get('n')}", style=WARN if (x.get("n") or 0) >= 3 else p["a1"])
            t.append(f"  last {_when(x.get('last'), days)}", style=p["dim"])
            lines.append(t)
        rows += [section("RESTARTS", "再起動"), *lines, Text("")]

    bs = [b for b in r.get("beacons") or [] if isinstance(b, dict)]
    if bs:
        lines = []
        for b in bs:
            up = b.get("uptime")
            t = Text(no_wrap=True)
            t.append(f"◆ {b.get('name'):<16} ", style=p["text"])
            if up is None:
                t.append("no data", style=p["faint"])
            else:
                t.append(f"{up * 100:.2f}% up", style=OK if up >= 0.999 else WARN if up >= 0.95 else CRIT)
            lines.append(t)
        rows += [section("BEACONS", "監視点"), *lines]
    return Group(*rows)
