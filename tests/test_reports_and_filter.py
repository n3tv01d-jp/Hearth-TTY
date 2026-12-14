"""Reports (r / d / w / m) and the system log filter (/ e n)."""

import json

from rich.console import Console
from websockets.asyncio.server import serve

from hearth_tty import report
from hearth_tty.app import HearthTTY, ReportScreen
from hearth_tty.look import BUILTIN, Pack

PAL = BUILTIN[0]
DAY = 86_400_000

WEEK = {
    "node": "nas", "days": 7, "since": 1796601600000, "coverage": 0.97,
    "summary": {"minutes": 9659, "cpu_avg": 4.4, "cpu_peak": 66.0, "cpu_peak_t": 1797093000000, "hot_peak": 52.0,
                "hot_peak_t": 1797169980000, "rx_bytes": 1_750_970_781_300, "tx_bytes": 61_877_431_440, "incidents": 3},
    "daily": [{"day": "2026-12-07", "cpu_avg": 4.3, "cpu_max": 43.0, "mem_avg": 12.1, "hot": 33.0, "rx": 6e9, "tx": 2e9,
               "minutes": 1440, "incidents": 0},
              {"day": "2026-12-08", "cpu_avg": 9.4, "cpu_max": 66.0, "mem_avg": 12.1, "hot": 52.0, "rx": 4e9, "tx": 9e9,
               "minutes": 1440, "incidents": 3}],
    "hottest_day": {"day": "2026-12-08", "hot": 52.0}, "busiest_day": {"day": "2026-12-08"},
    "containers": [{"name": "jellyfin", "cpu_h": 12.5, "mem_max": 900 << 20}, {"name": "[red]evil", "cpu_h": 0.2, "mem_max": 1}],
    "disks": [{"mount": "/srv", "delta": 20 << 30, "used": 13 << 40, "total": 16 << 40}],
    "restarts": [{"name": "paperless", "n": 4, "last": 1797093000000}],
    "incidents": {"warn": 2, "crit": 1},
    "beacons": [{"name": "router", "uptime": 0.9999}, {"name": "printer", "uptime": 0.91}, {"name": "nas-web", "uptime": None}],
}


def plain(renderable, width=120) -> str:
    c = Console(width=width, record=True, color_system=None)
    c.print(renderable)
    return " ".join(c.export_text().split())  # long KAGARI lines wrap; compare words


def test_weekly_report_renders_everything():
    out = plain(report.render(WEEK, 7, "nas", PAL))
    for bit in ("WEEKLY REPORT", "週報", "NAS", "DAY BY DAY", "Tue 08 ⚡ ♨", "jellyfin", "12.50 core-h",
                "[red]evil", "/srv", "+", "paperless ×4", "router", "99.99% up", "91.00% up", "no data",
                "Weekly report! CPU averaged 4.4%", "Tuesday was the hottest day at 52°C",
                "jellyfin burned the most CPU (12.5 core-hours)", "/srv grew by 20.0G", "3 incidents this week"):
        assert bit in out, bit


def test_daily_report_and_empty_report():
    day = dict(WEEK, days=1, daily=WEEK["daily"][:1], incidents={"warn": 0, "crit": 0})
    out = plain(report.render(day, 1, "nas", PAL))
    assert "DAILY REPORT" in out and "DAY BY DAY" not in out  # one day needs no day-by-day table
    assert "Zero incidents — perfect day!" in out
    empty = plain(report.render({"summary": {"minutes": 0}}, 7, "pi", PAL))
    assert "haven't watched this machine long enough" in empty


def test_fetch_errors(monkeypatch):
    import urllib.error

    def no_store(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 503, "no store", {}, None)

    monkeypatch.setattr(report.urllib.request, "urlopen", no_store)
    try:
        report.fetch("http://h:1", "nas", 7)
    except report.ReportError as e:
        assert "keeps no history" in str(e)
    else:
        raise AssertionError("expected ReportError")


EVENTS = [
    {"id": 1, "t": 0, "lvl": "info", "src": "fleet", "msg": "pi joined the fleet", "node": "pi"},
    {"id": 2, "t": 0, "lvl": "warn", "src": "thermal", "msg": "sdb high 51°C", "node": "nas"},
    {"id": 3, "t": 0, "lvl": "crit", "src": "docker", "msg": "paperless exited (code 1)", "node": "nas"},
    {"id": 4, "t": 0, "lvl": "ok", "src": "docker", "msg": "paperless running again", "node": "nas", "rec": True},
    {"id": 5, "t": 0, "lvl": "warn", "src": "docker", "msg": "[bold]immich unhealthy", "node": "pi"},
]
FLEET = [{"id": "nas", "name": "nas", "online": True}, {"id": "pi", "name": "pi", "online": True}]


async def _hub(ws):
    from test_app import data

    await ws.send(json.dumps({"type": "hello", "node": "nas", "fleet": FLEET, "history": {}, "data": data("nas", 5),
                              "events": EVENTS, "theme": {"id": "hearth", "rev": "r1"}}))
    await ws.wait_closed()


def shown(app):
    return sorted(i for i, e in app.events.items() if app.log_match(e))


async def _started(pilot, app):
    for _ in range(50):
        await pilot.pause(0.1)
        if app.data:
            return


async def test_log_filter(monkeypatch):
    from hearth_tty import app as app_mod

    monkeypatch.setattr(app_mod, "fetch_pack", lambda base: Pack.parse({"rev": "r1", "palettes": BUILTIN}))
    async with serve(_hub, "127.0.0.1", 0) as server:
        app = HearthTTY(f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}")
        async with app.run_test(size=(150, 46)) as pilot:
            await _started(pilot, app)
            log = app.query_one("#log")
            assert shown(app) == [1, 2, 3, 4, 5] and log.border_subtitle == "5 events"

            await pilot.press("e")  # warnings and up
            assert shown(app) == [2, 3, 5] and "warn + crit · 3/5" in log.border_subtitle
            await pilot.press("e")  # critical only
            assert shown(app) == [3]
            await pilot.press("e")  # back to everything
            assert shown(app) == [1, 2, 3, 4, 5]

            await pilot.press("n")  # this machine only
            assert shown(app) == [2, 3, 4] and "nas only" in log.border_subtitle

            await pilot.press("slash")
            assert app.focused is app.query_one("#logq")
            for ch in "paperless":
                await pilot.press(ch)  # typing goes to the box, not to the app's keys (p, s, e, …)
            assert app.show_stopped and app.log_level == "all"
            assert shown(app) == [3, 4] and "“paperless”" in log.border_subtitle
            await pilot.press("enter")  # keep the filter, give the keys back
            assert app.focused is None and app.log_text == "paperless"
            await pilot.press("e")
            assert shown(app) == [3]

            await pilot.press("slash")
            await pilot.press("escape")  # clear the text filter
            assert app.log_text == "" and not app.query_one("#logq").has_class("-open")
            await pilot.press("e", "e", "n")
            assert shown(app) == [1, 2, 3, 4, 5]

            await pilot.press("slash", "b", "o", "l", "d")  # markup in a search can't break the subtitle
            assert shown(app) == [5]


async def test_report_screen(monkeypatch):
    from hearth_tty import app as app_mod

    monkeypatch.setattr(app_mod, "fetch_pack", lambda base: Pack.parse({"rev": "r1", "palettes": BUILTIN}))
    asked = []

    def fake_fetch(hub, node, days, timeout=10.0):
        asked.append((node, days))
        if days == 30:
            raise report.ReportError("this hub keeps no history (its database is unavailable)")
        return dict(WEEK, days=days)

    monkeypatch.setattr(report, "fetch", fake_fetch)
    async with serve(_hub, "127.0.0.1", 0) as server:
        app = HearthTTY(f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}")
        async with app.run_test(size=(150, 46)) as pilot:
            await _started(pilot, app)
            await pilot.press("r")
            await pilot.pause(0.3)
            scr = app.screen
            assert isinstance(scr, ReportScreen) and asked == [("nas", 1)] and scr.data["days"] == 1

            await pilot.press("w")
            await pilot.pause(0.3)
            assert asked[-1] == ("nas", 7) and scr.data["days"] == 7
            await pilot.press("right")  # machine keys are off while the report is open
            assert app.node == "nas"

            await pilot.press("m")
            await pilot.pause(0.3)
            assert scr.data is None  # the error is shown instead
            await pilot.press("escape")
            await pilot.pause(0.1)
            assert not isinstance(app.screen, ReportScreen)
