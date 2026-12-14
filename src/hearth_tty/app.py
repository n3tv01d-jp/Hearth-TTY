"""HEARTH // TTY 端末: the Textual app."""

from __future__ import annotations

import time
from collections import deque
from math import ceil
from typing import ClassVar

from rich.color import Color as RichColor
from rich.color import blend_rgb
from rich.console import Group
from rich.markup import escape
from rich.segment import Segment, Segments
from rich.style import Style
from rich.table import Table
from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, HorizontalScroll, Vertical, VerticalScroll
from textual.events import Click, MouseScrollDown, MouseScrollUp, Resize
from textual.screen import ModalScreen
from textual.scrollbar import ScrollBarRender
from textual.widgets import Footer, Input, RichLog, Static

from . import __version__, fmt, kagari, report
from .fmt import CRIT, LEVEL, OK, WARN
from .link import Link
from .look import Pack, fetch_pack, textual_theme

HIST = 240
LEVELS = ("all", "warn", "crit")  # the log's level filter: everything, warnings and up, critical only
RANK = {"warn": 1, "crit": 2}
STOPPED = ("exited", "created")  # what "Hide stopped" hides
IDLE_EVERY = 12.0
NARROW = 110
CHROME = 1 + 4 + 1  # top bar, KAGARI, footer (the fleet strip is measured: it grows a scrollbar when it overflows)


class Panel(Static):
    """One numbered HEARTH panel: ◢ 01 CORE 炉心 ◣"""

    def __init__(self, num: str, name: str, jp: str, **kw) -> None:
        super().__init__(**kw)
        self.border_title = f"◢ {num} {name} {jp} ◣"

    @property
    def inner(self) -> int:
        w = self.content_size.width
        return w if w > 8 else 36


class NodeCard(Static):
    def __init__(self, nid: str, **kw) -> None:
        super().__init__(**kw)
        self.nid = nid

    def on_click(self, event: Click) -> None:
        self.app.select_node(self.nid)


class ThinBar(ScrollBarRender):
    """A horizontal scrollbar drawn as a line instead of a solid block: ━━━ thumb on a faint ─── track."""

    @classmethod
    def render_bar(cls, size: int = 25, virtual_size: float = 50, window_size: float = 20, position: float = 0,
                   thickness: int = 1, vertical: bool = True, back_color: RichColor | None = None,
                   bar_color: RichColor | None = None) -> Segments:
        back = back_color or RichColor.from_rgb(0, 0, 0)
        bar = bar_color or RichColor.from_rgb(255, 255, 255)
        if vertical:  # only the fleet strip's horizontal bar is restyled
            return super().render_bar(size, virtual_size, window_size, position, thickness, vertical, back, bar)
        size = int(size)
        track = Style(color=RichColor.from_triplet(blend_rgb(back.get_truecolor(), bar.get_truecolor(), 0.3)), bgcolor=back)
        if not (window_size and size and virtual_size > window_size):
            return Segments([Segment("─" * size, track)])
        thumb = max(2, ceil(window_size / (virtual_size / size)))
        start = max(0, min(size - thumb, round((size - thumb) * position / (virtual_size - window_size))))
        return Segments([
            Segment("─" * start, track + Style(meta={"@mouse.down": "scroll_up"})),
            Segment("━" * thumb, Style(color=bar, bgcolor=back, bold=True, meta={"@mouse.down": "grab"})),
            Segment("─" * (size - start - thumb), track + Style(meta={"@mouse.down": "scroll_down"})),
        ])


class FleetStrip(HorizontalScroll):
    """The machine cards. The mouse wheel scrolls it sideways; a scrollbar shows when the cards don't fit.
    It never takes focus, so ← → keep switching machines after you click or scroll it."""

    can_focus = False

    def on_mount(self) -> None:
        self.horizontal_scrollbar.renderer = ThinBar

    def _on_mouse_scroll_down(self, event: MouseScrollDown) -> None:
        if self.allow_horizontal_scroll:
            self.scroll_relative(x=8, animate=False)
            event.stop()

    def _on_mouse_scroll_up(self, event: MouseScrollUp) -> None:
        if self.allow_horizontal_scroll:
            self.scroll_relative(x=-8, animate=False)
            event.stop()


class ReportScreen(ModalScreen):
    """Full-screen daily / weekly / 30-day report for one machine."""

    BINDINGS: ClassVar = [
        Binding("escape,q,r", "close", "Close"),
        Binding("d", "days(1)", "Daily"),
        Binding("w", "days(7)", "Weekly"),
        Binding("m", "days(30)", "30 days"),
    ]

    def __init__(self, node: str | None, name: str, days: int = 1) -> None:
        super().__init__()
        self.node, self.node_name, self.days = node, name, days
        self.data: dict | None = None

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="report"):
            yield Static(id="rbody")
        yield Footer()

    def on_mount(self) -> None:
        self.load()

    def action_close(self) -> None:
        self.dismiss()

    def action_days(self, days: int) -> None:
        if days != self.days or self.data is None:
            self.days = days
            self.load()

    def load(self) -> None:
        self.data = None
        title, jp = report.KINDS[self.days]
        self.query_one("#rbody", Static).update(
            Text(f"◢ {title} {jp} ◣  loading {self.node_name}…", style=f"bold {self.app.pal['a1']}"))
        self.fetch(self.days)

    @work(thread=True, exclusive=True, group="report")
    def fetch(self, days: int) -> None:
        try:
            data = report.fetch(self.app.hub, self.node, days)
        except report.ReportError as e:
            self.app.call_from_thread(self.show_error, str(e))
            return
        self.app.call_from_thread(self.show, days, data)

    def show(self, days: int, data: dict) -> None:
        if days != self.days:
            return  # an older request finished after the user switched
        self.data = data
        self.refresh_body()

    def show_error(self, msg: str) -> None:
        t = Text()
        t.append("(・・;) KAGARI » ", style=f"bold {self.app.pal['a2']}")
        t.append(f"I couldn't get the report: {msg}", style=CRIT)
        self.query_one("#rbody", Static).update(t)

    def refresh_body(self) -> None:
        if self.data is not None:
            body = self.query_one("#rbody", Static)
            width = body.content_size.width or self.app.size.width - 4
            body.update(report.render(self.data, self.days, self.node_name, self.app.pal, width))

    def on_resize(self) -> None:
        self.call_after_refresh(self.refresh_body)


class LogFilter(Input):
    """The log's search box: filters as you type, Enter keeps the filter, Esc clears it."""

    BINDINGS: ClassVar = [Binding("escape", "clear_filter", "Clear filter")]
    can_focus = False  # only while open (see HearthTTY.action_search)

    def action_clear_filter(self) -> None:
        self.value = ""
        self.app.close_filter()


class HearthTTY(App):
    CSS_PATH = "hearth.tcss"
    TITLE = "HEARTH // TTY"
    ENABLE_COMMAND_PALETTE = False
    AUTO_FOCUS = None  # nothing takes the keys on start: they belong to the app
    BINDINGS: ClassVar = [
        Binding("q", "quit", "Quit"),
        Binding("left,[", "node(-1)", "Prev node", key_display="←"),
        Binding("right,]", "node(1)", "Next node", key_display="→"),
        Binding("t", "theme_next", "Theme"),
        Binding("f", "theme_follow", "Fleet theme"),
        # one key, two labels: the footer shows whichever applies (see check_action)
        Binding("s", "hide_stopped", "Hide stopped"),
        Binding("s", "show_stopped", "Show stopped"),
        Binding("r", "report", "Reports"),
        Binding("slash", "search", "Filter log", key_display="/"),
        Binding("e", "level", "Log level"),
        Binding("n", "here", "This machine"),
        *[Binding(str(i), f"pick({i - 1})", show=False) for i in range(1, 10)],
    ]

    def __init__(self, hub: str, hub_src: str = "--hub", node: str | None = None, theme: str | None = None) -> None:
        super().__init__()
        self.hub, self.hub_src = hub, hub_src
        self.pack = Pack()
        self.pal = self.pack.get("hearth")
        self.theme_lock = theme  # a theme picked here instead of the fleet's
        self.node: str | None = node
        self.data: dict | None = None
        self.fleet: list[dict] = []
        self.events: dict[int, dict] = {}
        self.linked, self.why = False, None
        self.show_stopped = True
        self.log_text = ""
        self.log_level = "all"
        self.log_here = False
        self.hist_cpu: deque = deque(maxlen=HIST)
        self.hist_mem: deque = deque(maxlen=HIST)
        self.hist_hot: deque = deque(maxlen=HIST)
        self.hist_net: dict[str, tuple[deque, deque]] = {}
        self.idle_i, self.idle_at = 0, 0.0
        self.scrolled_to: str | None = None  # the card last brought into view
        self.link = Link(hub, self.on_hub, self.on_link)

    # ── layout ──
    def compose(self) -> ComposeResult:
        yield Static(id="top")
        yield FleetStrip(id="fleet")
        with VerticalScroll(id="main", can_focus=False):
            with Horizontal(classes="row", id="r1"):
                yield Panel("01", "CORE", "炉心", id="core")
                yield Panel("02", "NETWORK", "通信", id="net")
                yield Panel("03", "THERMAL", "熱源", id="therm")
            with Horizontal(classes="row", id="r2"):
                yield Panel("04", "CONTAINERS", "艦隊", id="ctr")
                yield Panel("05", "STORAGE", "記憶域", id="store")
            with Horizontal(classes="row", id="r3"), Vertical(id="logbox"):
                log = RichLog(id="log", wrap=False, markup=False, max_lines=500, auto_scroll=True)
                log.can_focus = False  # display only: keys stay with the app
                log.border_title = "◢ 09 SYSTEM LOG 記録 ◣"
                yield log
                yield LogFilter(placeholder="filter the log: text in the message, source or machine · Enter keeps it · Esc clears",
                                id="logq")
        yield Static(id="kagari")
        yield Footer()

    def on_mount(self) -> None:
        for p in self.pack.palettes:
            self.register_theme(textual_theme(p))
        self.apply_theme()
        self.run_link()
        self.load_pack()
        self.set_interval(1.0, self.tick_clock)
        self.render_all()

    def on_resize(self, event: Resize) -> None:
        self.screen.set_class(event.size.width < NARROW, "narrow")
        self.layout_rows()
        self.call_after_refresh(self.render_all)

    def layout_rows(self) -> None:
        """Share the height left over by the top bar, fleet strip, KAGARI and footer between the three rows."""
        w, h = self.size
        rows = list(self.query(".row"))
        if w < NARROW:
            for r in rows:
                r.styles.height = "auto"
            return
        fleet = self.query_one("#fleet", FleetStrip).outer_size.height or 4
        row = max(9, (h - CHROME - fleet) // 3)
        for r in rows:
            if r.styles.height is None or r.styles.height.value != row:
                r.styles.height = row

    # ── hub link ──
    @work(exclusive=True, group="link")
    async def run_link(self) -> None:
        await self.link.run()

    @work(thread=True, exclusive=True, group="pack")
    def load_pack(self) -> None:
        try:
            pack = fetch_pack(self.hub)
        except Exception:  # noqa: BLE001 (keep what we have; forget the rev so the next message retries)
            self.call_from_thread(setattr, self.pack, "rev", None)
            return
        self.call_from_thread(self.set_pack, pack)

    def set_pack(self, pack: Pack) -> None:
        self.pack = pack
        for p in pack.palettes:
            self.register_theme(textual_theme(p))
        self.apply_theme()

    def apply_theme(self) -> None:
        tid = self.theme_lock if self.theme_lock and self.pack.get(self.theme_lock) else self.pack.theme
        self.pal = self.pack.get(tid) or self.pack.palettes[0]
        self.theme = f"hearth-{self.pal['id']}"
        self.render_all()

    def on_link(self, ok: bool, why: str | None) -> None:
        self.linked, self.why = ok, why
        self.render_top()
        self.render_kagari()

    async def on_hub(self, m: dict) -> None:
        th = m.get("theme")
        if isinstance(th, dict) and th.get("rev") and th.get("rev") != self.pack.rev:
            self.pack.rev = th["rev"]  # don't refetch on every tick while the request is in flight
            self.load_pack()
        kind = m.get("type")
        if kind == "hello":
            self.node = m.get("node")
            self.fleet = m.get("fleet") or []
            self.load_history(m.get("history") or {})
            self.ingest_events(m.get("events") or [])
            self.data = m.get("data") if isinstance(m.get("data"), dict) else None
            self.rebuild_fleet()
            self.render_all()
        elif kind == "tick" and m.get("node") == self.node and isinstance(m.get("data"), dict):
            self.data = m["data"]
            self.record(self.data)
            self.render_all()
        elif kind == "fleet":
            self.fleet = m.get("nodes") or []
            self.ingest_events(m.get("events") or [])
            self.rebuild_fleet()
            self.render_kagari()

    def load_history(self, h: dict) -> None:
        self.hist_cpu = deque(h.get("cpu") or [], maxlen=HIST)
        self.hist_mem = deque(h.get("mem") or [], maxlen=HIST)
        self.hist_hot = deque(h.get("hot") or [], maxlen=HIST)
        self.hist_net = {k: (deque(v.get("rx") or [], maxlen=HIST), deque(v.get("tx") or [], maxlen=HIST))
                         for k, v in (h.get("net") or {}).items() if isinstance(v, dict)}

    def record(self, d: dict) -> None:
        self.hist_cpu.append((d.get("cpu") or {}).get("total"))
        self.hist_mem.append((d.get("mem") or {}).get("pct"))
        self.hist_hot.append((d.get("hot") or {}).get("c"))
        for i in (d.get("net") or {}).get("ifaces") or []:
            rx, tx = self.hist_net.setdefault(i["name"], (deque(maxlen=HIST), deque(maxlen=HIST)))
            rx.append(i.get("rx"))
            tx.append(i.get("tx"))

    def ingest_events(self, evs: list[dict]) -> None:
        new = sorted((e for e in evs if isinstance(e, dict) and isinstance(e.get("id"), int) and e["id"] not in self.events),
                     key=lambda e: e["id"])
        if not new:
            return
        log = self.query_one("#log", RichLog)
        for e in new:
            self.events[e["id"]] = e
            if self.log_match(e):
                log.write(self.log_line(e))
        for k in sorted(self.events)[:-500]:
            del self.events[k]
        self.log_status()

    # ── system log filter ──
    def log_match(self, e: dict) -> bool:
        if self.log_level != "all" and RANK.get(e.get("lvl"), 0) < RANK[self.log_level]:
            return False
        if self.log_here and e.get("node") != self.node:
            return False
        if self.log_text:
            hay = f"{e.get('msg', '')} {e.get('src', '')} {e.get('node', '')} {e.get('lvl', '')}".lower()
            return all(word in hay for word in self.log_text.lower().split())
        return True

    def log_line(self, e: dict) -> Text:
        lvl = e.get("lvl", "info")
        t = Text()
        t.append(f"{fmt.when(e.get('t')):>9} ", style=self.pal["dim"])
        t.append(f"{lvl.upper():<4} ", style=f"bold {LEVEL.get(lvl) or self.pal['a1']}")
        t.append(f"{str(e.get('src', '?'))[:8]:<8} ", style=self.pal["a3"])
        if len(self.fleet) > 1:
            t.append(f"{str(e.get('node', ''))[:10]:<10} ", style=self.pal["a1"])
        msg = str(e.get("msg", ""))
        t.append(msg, style=self.pal["text"])
        for word in self.log_text.split():  # show where the search matched
            t.highlight_words([word], style=f"bold reverse {self.pal['a2']}", case_sensitive=False)
        return t

    def refilter(self) -> None:
        log = self.query_one("#log", RichLog)
        log.clear()
        for k in sorted(self.events):
            if self.log_match(self.events[k]):
                log.write(self.log_line(self.events[k]))
        self.log_status()

    def log_status(self) -> None:
        bits = []
        if self.log_text:
            bits.append(f"“{self.log_text}”")
        if self.log_level != "all":
            bits.append("crit only" if self.log_level == "crit" else "warn + crit")
        if self.log_here:
            bits.append(f"{self.node} only")
        total = len(self.events)
        if bits:
            shown = sum(1 for e in self.events.values() if self.log_match(e))
            sub = f"{' · '.join(bits)} · {shown}/{total}"
        else:
            sub = f"{total} event{'' if total == 1 else 's'}"
        self.query_one("#log", RichLog).border_subtitle = escape(sub)

    def action_search(self) -> None:
        box = self.query_one("#logq", LogFilter)
        box.add_class("-open")
        box.can_focus = True
        box.focus()

    def close_filter(self) -> None:
        box = self.query_one("#logq", LogFilter)
        if not box.value:
            box.remove_class("-open")
        box.can_focus = False
        self.set_focus(None)

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "logq":
            self.log_text = event.value.strip()[:100]
            self.refilter()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "logq":
            self.close_filter()

    def action_level(self) -> None:
        self.log_level = LEVELS[(LEVELS.index(self.log_level) + 1) % len(LEVELS)]
        self.refilter()

    def action_here(self) -> None:
        self.log_here = not self.log_here
        self.refilter()

    def action_report(self) -> None:
        name = str(((self.data or {}).get("host") or {}).get("name") or self.node or "?")
        self.push_screen(ReportScreen(self.node, name))

    # ── actions ──
    def select_node(self, nid: str) -> None:
        if nid == self.node:
            return
        self.node = nid
        self.data = None
        if self.log_here:
            self.call_after_refresh(self.refilter)
        self.load_history({})
        self.rebuild_fleet()
        self.render_all()
        self.run_worker(self.link.select(nid), group="select")

    def action_node(self, delta: int) -> None:
        ids = [n["id"] for n in self.fleet]
        if len(ids) > 1:
            i = ids.index(self.node) if self.node in ids else 0
            self.select_node(ids[(i + delta) % len(ids)])

    def action_pick(self, i: int) -> None:
        if i < len(self.fleet):
            self.select_node(self.fleet[i]["id"])

    def action_theme_next(self) -> None:
        ids = [p["id"] for p in self.pack.palettes]
        i = ids.index(self.pal["id"]) if self.pal["id"] in ids else -1
        self.theme_lock = ids[(i + 1) % len(ids)]
        self.apply_theme()
        self.notify(f"{self.pal['name']} {self.pal['jp']} · this terminal only (f follows the fleet again)",
                    title="THEME", timeout=3, markup=False)

    def action_theme_follow(self) -> None:
        self.theme_lock = None
        self.apply_theme()
        self.notify(f"Following the fleet theme: {self.pal['name']} {self.pal['jp']}", title="THEME", timeout=3, markup=False)

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if isinstance(self.screen, ReportScreen) and action != "quit":
            return False  # the report has its own keys; don't switch machines behind it
        if action == "hide_stopped":
            return self.show_stopped
        if action == "show_stopped":
            return not self.show_stopped
        return True

    def action_hide_stopped(self) -> None:
        self.show_stopped = False
        self.refresh_bindings()
        self.render_all()

    def action_show_stopped(self) -> None:
        self.show_stopped = True
        self.log_text = ""
        self.log_level = "all"
        self.log_here = False
        self.refresh_bindings()
        self.render_all()

    def tick_clock(self) -> None:
        self.render_top()
        if time.monotonic() - self.idle_at >= IDLE_EVERY:
            self.idle_at = time.monotonic()
            self.idle_i += 1
            self.render_kagari()

    # ── rendering ──
    def render_all(self) -> None:
        if not self.is_mounted:
            return
        self.render_top()
        self.render_fleet()
        self.render_core()
        self.render_net()
        self.render_therm()
        self.render_ctr()
        self.render_store()
        self.render_kagari()

    def render_top(self) -> None:
        p = self.pal
        left = Text()
        left.append(" ⬡ HEARTH ", style=f"bold {p['a1']}")
        left.append("// TTY ", style=f"bold {p['a2']}")
        left.append("端末", style=p["dim"])
        d = self.data or {}
        h = d.get("host") or {}
        if h:
            left.append("  │  ", style=p["faint"])
            left.append(str(h.get("name", "?")).upper(), style=f"bold {p['text']}")
            for bit in (h.get("os"), h.get("arch"), f"up {fmt.dur(h.get('uptime'))}"):
                if bit:
                    left.append(" · ", style=p["faint"])
                    left.append(str(bit), style=p["dim"])
        right = Text()
        right.append("● LINK " if self.linked else "○ NO LINK ", style=f"bold {OK if self.linked else CRIT}")
        right.append(self.hub.split("://", 1)[-1], style=p["dim"])
        right.append("  ")
        right.append(time.strftime("%H:%M:%S"), style=f"bold {p['a1']}")
        right.append(" 炉 ", style=p["a2"])
        g = Table.grid(expand=True)
        g.add_column(ratio=1, no_wrap=True, overflow="ellipsis")
        g.add_column(justify="right", no_wrap=True)
        g.add_row(left, right)
        self.query_one("#top", Static).update(g)

    def rebuild_fleet(self) -> None:
        box = self.query_one("#fleet", FleetStrip)
        have = [c.nid for c in box.query(NodeCard)]
        want = [n["id"] for n in self.fleet]
        if have != want:
            box.remove_children()
            box.mount_all(NodeCard(nid, classes="card") for nid in want)
            self.scrolled_to = None
            self.call_after_refresh(self.render_fleet)
            self.call_after_refresh(self.layout_rows)  # the strip may have gained or lost its scrollbar
        else:
            self.render_fleet()

    def render_fleet(self) -> None:
        p = self.pal
        by = {n["id"]: n for n in self.fleet}
        for i, card in enumerate(self.query(NodeCard)):
            n = by.get(card.nid)
            if not n:
                continue
            card.set_class(card.nid == self.node, "-active")
            if card.nid == self.node and self.scrolled_to != self.node:
                self.scrolled_to = self.node
                # after the next refresh, so freshly mounted cards have their place in the strip
                self.call_after_refresh(self.query_one("#fleet", FleetStrip).scroll_to_widget, card, animate=False)
            card.set_class(not n.get("online"), "-lost")
            t = Text(no_wrap=True, overflow="ellipsis")
            on = n.get("online")
            t.append("● " if on else "✖ ", style=OK if on else CRIT)
            t.append(str(n.get("name") or n["id"]).upper(), style=f"bold {p['a1'] if card.nid == self.node else p['text']}")
            if i < 9:
                t.append(f" [{i + 1}]", style=p["faint"])
            t.append("\n")
            if not on:
                t.append(f"LOST {fmt.dur(n.get('age'))}", style=CRIT)
            else:
                cpu, mem, hot = n.get("cpu"), n.get("mem"), n.get("hot")
                t.append("CPU ", style=p["dim"])
                t.append(f"{cpu or 0:>3.0f}% ", style=LEVEL[fmt.level(cpu, 80, 95)] if (cpu or 0) >= 80 else p["text"])
                t.append("MEM ", style=p["dim"])
                t.append(f"{mem or 0:>3.0f}% ", style=LEVEL[fmt.level(mem, 85, 95)] if (mem or 0) >= 85 else p["text"])
                if hot is not None:
                    t.append(f"{hot:.0f}° ", style=p["a2"])
                if n.get("total"):
                    t.append(f"⬡{n.get('running', 0)}/{n['total']}", style=p["a3"])
                if n.get("alerts"):
                    t.append(f" ⚠{n['alerts']}", style=WARN)
            card.update(t)

    def _waiting(self, panel: Panel) -> None:
        panel.update(Text("NO LINK" if not self.linked else "awaiting telemetry…", style=self.pal["faint"]))

    def render_core(self) -> None:
        panel = self.query_one("#core", Panel)
        d = self.data
        if not d:
            return self._waiting(panel)
        p, w = self.pal, panel.inner
        cpu, mem = d.get("cpu") or {}, d.get("mem") or {}
        total = cpu.get("total") or 0
        rows = []

        def gauge(label: str, pct: float, warn: float, crit: float, tail: str = "") -> Text:
            lv = fmt.level(pct, warn, crit)
            t = Text(no_wrap=True)
            t.append(f"{label:<4} ", style=f"bold {p['dim']}")
            t.append(f"{pct:5.1f}% ", style=f"bold {LEVEL[lv] if lv != 'ok' else p['text']}")
            t.append_text(fmt.bar(pct, max(4, w - 12 - len(tail)), LEVEL[lv] if lv != "ok" else p["a1"], p["faint"]))
            if tail:
                t.append(tail, style=p["dim"])
            return t

        rows.append(gauge("CPU", total, 80, 95))
        rows.append(Text(fmt.spark(self.hist_cpu, w, 100), style=p["a1"], no_wrap=True))
        cores = cpu.get("cores") or []
        if cores:
            t = Text("CORE ", style=f"bold {p['dim']}", no_wrap=True, overflow="ellipsis")
            for c in cores[: max(1, w - 5)]:
                lv = fmt.level(c, 80, 95)
                t.append(fmt.spark([c], 1, 100), style=LEVEL[lv] if lv != "ok" else p["a3"])
            rows.append(t)
        rows.append(gauge("MEM", mem.get("pct") or 0, 85, 95, f" {fmt.bytes_(mem.get('used'))}/{fmt.bytes_(mem.get('total'))}"))
        if mem.get("swap_total"):
            rows.append(gauge("SWAP", mem.get("swap_pct") or 0, 50, 85))
        t = Text(no_wrap=True, overflow="ellipsis")
        t.append("LOAD ", style=f"bold {p['dim']}")
        t.append(" ".join(f"{x:.2f}" for x in cpu.get("load") or []), style=p["text"])
        if cpu.get("mhz"):
            t.append(f" · {cpu['mhz'] / 1000:.2f} GHz", style=p["dim"])
        hot = d.get("hot")
        if hot:
            t.append(f" · {hot['c']:.0f}°C", style=LEVEL.get(hot.get("lvl")) or p["a2"])
        rows.append(t)
        model = (d.get("host") or {}).get("cpu")
        if model:
            rows.append(Text(str(model), style=p["faint"], no_wrap=True, overflow="ellipsis"))
        panel.update(Group(*rows))

    def render_net(self) -> None:
        panel = self.query_one("#net", Panel)
        d = self.data
        if not d:
            return self._waiting(panel)
        p, w = self.pal, panel.inner
        net = d.get("net") or {}
        ifaces = net.get("ifaces") or []
        prim = next((i for i in ifaces if i.get("name") == net.get("primary")), ifaces[0] if ifaces else None)
        rows = []
        if prim:
            t = Text(no_wrap=True, overflow="ellipsis")
            t.append("◆ ", style=p["a2"])
            t.append(prim["name"], style=f"bold {p['a1']}")
            if prim.get("ip"):
                t.append(f"  {prim['ip']}", style=p["text"])
            if prim.get("speed"):
                t.append(f" · {prim['speed']} Mb/s", style=p["dim"])
            rows.append(t)
            rx_h, tx_h = self.hist_net.get(prim["name"], ((), ()))
            top = max([x for x in (*rx_h, *tx_h) if x] or [1])
            for arrow, key, hist, col in (("▼ RX", "rx", rx_h, p["a1"]), ("▲ TX", "tx", tx_h, p["a2"])):
                t = Text(no_wrap=True)
                t.append(f"{arrow} ", style=f"bold {col}")
                t.append(f"{fmt.bits(prim.get(key)):>11} ", style=p["text"])
                t.append(fmt.spark(hist, max(1, w - 17), top), style=col)
                rows.append(t)
            t = Text(no_wrap=True, overflow="ellipsis")
            t.append("Σ ", style=p["dim"])
            t.append(f"▼{fmt.bytes_(prim.get('total_rx'))} ▲{fmt.bytes_(prim.get('total_tx'))}", style=p["text"])
            conns = net.get("conns") or {}
            if conns:
                t.append(f" · TCP {conns.get('established', 0)} est · UDP {conns.get('udp', 0)}", style=p["dim"])
            if prim.get("err") or prim.get("drop"):
                t.append(f" · err {prim.get('err', 0)} drop {prim.get('drop', 0)}", style=WARN)
            rows.append(t)
        for i in ifaces:
            if i is prim:
                continue
            t = Text(no_wrap=True, overflow="ellipsis")
            t.append("● " if i.get("up") else "○ ", style=OK if i.get("up") else p["faint"])
            t.append(f"{i['name']:<12}", style=p["text"] if i.get("up") else p["faint"])
            t.append(f" ▼{fmt.bits(i.get('rx')):>10} ▲{fmt.bits(i.get('tx')):>10}", style=p["dim"])
            if i.get("kind") and i.get("kind") != "ether":
                t.append(f" {i['kind']}", style=p["faint"])
            rows.append(t)
        panel.update(Group(*rows) if rows else Text("no interfaces", style=p["faint"]))

    def render_therm(self) -> None:
        panel = self.query_one("#therm", Panel)
        d = self.data
        if not d:
            return self._waiting(panel)
        p, w = self.pal, panel.inner
        temps = sorted(d.get("temps") or [], key=lambda t: (t.get("chip", ""), t.get("label", "")))
        rows = []
        label_w = min(18, max([len(f"{t['chip']} {t['label']}") for t in temps] or [8]))
        chip = None
        for tm in temps:
            t = Text(no_wrap=True, overflow="ellipsis")
            name = tm["label"] if tm["chip"] == chip else f"{tm['chip']} {tm['label']}"
            chip = tm["chip"]
            lv = tm.get("lvl", "ok")
            t.append(f"{name[:label_w]:<{label_w}} ", style=p["dim"] if name == tm["label"] else p["text"])
            t.append_text(fmt.bar(tm["c"] / max(1, tm.get("crit") or 95) * 100, max(3, w - label_w - 8),
                                  LEVEL[lv] if lv != "ok" else p["a2"], p["faint"]))
            t.append(f"{tm['c']:5.1f}°", style=f"bold {LEVEL[lv] if lv != 'ok' else p['text']}")
            rows.append(t)
        for f in d.get("fans") or []:
            rows.append(Text(f"✇ {f['chip']} {f['label']}  {f['rpm']} rpm", style=p["a3"], no_wrap=True, overflow="ellipsis"))
        panel.update(Group(*rows) if rows else Text("no sensors visible", style=p["faint"]))

    def render_ctr(self) -> None:
        panel = self.query_one("#ctr", Panel)
        d = self.data
        if not d:
            return self._waiting(panel)
        p = self.pal
        dk = d.get("docker") or {}
        panel.border_subtitle = f"{dk.get('running', 0)}/{dk.get('total', 0)} running" + ("" if self.show_stopped else " · stopped hidden")
        if not dk.get("online"):
            panel.update(Text(f"✖ Docker engine unreachable{': ' + str(dk['error']) if dk.get('error') else ''}",
                              style=CRIT))
            return

        items = self.ctr_items(dk)
        if not items:
            panel.update(Text("no containers", style=p["faint"]))
            return
        tb = Table(box=None, expand=True, padding=(0, 1), show_edge=False, header_style=f"bold {p['dim']}")
        tb.add_column("", width=1, no_wrap=True)
        tb.add_column("UNIT", ratio=3, no_wrap=True, overflow="ellipsis")
        tb.add_column("STATE", ratio=2, no_wrap=True, overflow="ellipsis")
        tb.add_column("CPU", justify="right", no_wrap=True, width=6)
        tb.add_column("MEM", justify="right", no_wrap=True, width=7)
        tb.add_column("STACK", ratio=2, no_wrap=True, overflow="ellipsis")
        for c in items:
            st, health = c.get("state", "?"), c.get("health")
            bad = health == "unhealthy" or st in ("restarting", "dead")
            col = CRIT if bad else OK if st == "running" else p["faint"]
            state = Text(st.upper(), style=col)
            if health and health != "healthy":
                state.append(f" {health}", style=WARN if health == "starting" else CRIT)
            elif health == "healthy":
                state.append(" ✓", style=OK)
            running = st == "running"
            tb.add_row(Text("●", style=col),
                       Text(str(c.get("name", "?")), style=p["text"] if running else p["dim"]),
                       state,
                       Text(f"{c['cpu']:.1f}%" if running and c.get("cpu") is not None else "—", style=p["a1"]),
                       Text(fmt.bytes_(c.get("mem")) if running and c.get("mem") else "—", style=p["a3"]),
                       Text(str(c.get("project") or ""), style=p["dim"]))
        panel.update(tb)

    def ctr_items(self, dk: dict) -> list[dict]:
        """The containers to list: broken ones first, then running by CPU, then the rest."""

        def rank(c: dict) -> tuple:
            bad = c.get("health") == "unhealthy" or c.get("state") in ("restarting", "dead")
            return (not bad, c.get("state") != "running", -(c.get("cpu") or 0), c.get("name", ""))

        items = sorted(dk.get("containers") or [], key=rank)
        if not self.show_stopped:
            # only containers that were stopped on purpose; restarting / dead / paused ones stay visible
            items = [c for c in items if c.get("state") not in STOPPED]
        return items

    def render_store(self) -> None:
        panel = self.query_one("#store", Panel)
        d = self.data
        if not d:
            return self._waiting(panel)
        p, w = self.pal, panel.inner
        rows = []
        for k in d.get("disks") or []:
            pct = k.get("pct") or 0
            lv = fmt.level(pct, 85, 95)
            col = LEVEL[lv] if lv != "ok" else p["a1"]
            t = Text(no_wrap=True, overflow="ellipsis")
            t.append(f"{k.get('mount', '?')}", style=f"bold {p['text']}")
            t.append(f"  {k.get('dev', '')} {k.get('fs', '')}", style=p["faint"])
            rows.append(t)
            t = Text(no_wrap=True)
            t.append(f"{pct:5.1f}% ", style=f"bold {col}")
            tail = f" {fmt.bytes_(k.get('used'))}/{fmt.bytes_(k.get('total'))}"
            t.append_text(fmt.bar(pct, max(4, w - 7 - len(tail)), col, p["faint"]))
            t.append(tail, style=p["dim"])
            rows.append(t)
            eta = (k.get("forecast") or {}).get("eta_days")
            if eta is not None and eta < 365:
                rows.append(Text(f"   ⏳ full in ~{max(1, round(eta))}d", style=WARN if eta < 14 else p["dim"]))
        smart = d.get("smart") or {}
        for drv in smart.get("drives") or []:
            lv = drv.get("lvl", "unknown")
            t = Text(no_wrap=True, overflow="ellipsis")
            t.append("◆ ", style=LEVEL.get(lv) or p["faint"])
            t.append(str(drv.get("model") or drv.get("dev")), style=p["text"])
            t.append(f" S.M.A.R.T. {lv.upper()}", style=LEVEL.get(lv) or p["dim"])
            if drv.get("issue"):
                t.append(f" · {drv['issue']}", style=WARN)
            rows.append(t)
        if smart and not smart.get("available") and smart.get("reason"):
            rows.append(Text(f"S.M.A.R.T.: {smart['reason']}", style=p["faint"], no_wrap=True, overflow="ellipsis"))
        panel.update(Group(*rows) if rows else Text("no filesystems", style=p["faint"]))

    def render_kagari(self) -> None:
        if not self.is_mounted:
            return
        p = self.pal
        if not self.linked:
            line = dict(kagari.NO_LINK)
            if self.why:
                line["en"] += f" ({self.why})"
        elif not self.data:
            line = kagari.WAITING
        else:
            line = kagari.alert(self.data, self.node or "", self.fleet, list(self.events.values()), time.time() * 1000)
            if not line:
                idle = kagari.idle_lines(self.data, self.fleet, self.pack)
                line = idle[self.idle_i % len(idle)]
        mood = line.get("mood", "info")
        col = {"crit": CRIT, "warn": WARN, "happy": OK}.get(mood, p["a1"])
        t = Text(overflow="ellipsis")
        t.append(f" {line['kao']} ", style=f"bold {p['a2']}")
        t.append("KAGARI » ", style=f"bold {p['a1']}")
        if line.get("label"):
            t.append(f"[{line['label']}] ", style=f"bold {col}")
        t.append(line["en"], style=p["text"])
        t.append(f"  {line['jp']}", style=p["dim"])
        box = self.query_one("#kagari", Static)
        box.set_class(mood == "warn", "-warn")
        box.set_class(mood == "crit", "-crit")
        box.update(t)


def run(hub: str, hub_src: str, node: str | None, theme: str | None) -> None:
    HearthTTY(hub, hub_src, node, theme).run()


__all__ = ["HearthTTY", "__version__", "run"]
