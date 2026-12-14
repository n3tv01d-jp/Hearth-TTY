"""Drive the app against a fake hub that speaks HEARTH's /ws protocol."""

import asyncio
import json

from textual.events import MouseScrollDown
from websockets.asyncio.server import serve

from hearth_tty.app import HearthTTY, NodeCard
from hearth_tty.look import BUILTIN


def data(name, cpu):
    return {"t": 0, "node": name, "host": {"name": name, "uptime": 3600, "os": "Linux", "arch": "x86_64"},
            "cpu": {"total": cpu, "cores": [cpu, cpu], "load": [0.1, 0.2, 0.3], "mhz": 3400},
            "mem": {"pct": 40.0, "used": 4 << 30, "total": 8 << 30, "swap_pct": 0, "swap_used": 0, "swap_total": 0},
            "net": {"primary": "eth0", "ifaces": [{"name": "eth0", "up": True, "rx": 1000, "tx": 500, "total_rx": 1, "total_tx": 2}],
                    "conns": {"established": 3, "udp": 1}},
            "temps": [{"id": "k/Tctl/0", "chip": "k10temp", "label": "Tctl", "c": 50.0, "warn": 85, "crit": 95, "lvl": "ok"}],
            "fans": [], "hot": {"c": 50.0},
            "disks": [{"dev": "sda1", "mount": "/", "fs": "ext4", "total": 100, "used": 50, "free": 50, "pct": 50.0}],
            "smart": {"available": False, "reason": "no drives", "drives": []},
            "docker": {"online": True, "running": 1, "total": 2, "containers": [
                {"id": "a", "name": "[bold]web", "state": "running", "health": "healthy", "cpu": 1.5, "mem": 1 << 20},
                {"id": "b", "name": "db", "state": "exited"},
                {"id": "c", "name": "loop", "state": "restarting"},
                {"id": "d", "name": "frozen", "state": "paused"}]}}


FLEET = [{"id": "nas", "name": "nas", "online": True, "cpu": 10, "mem": 40},
         {"id": "pi", "name": "pi", "online": True, "cpu": 70, "mem": 40}]


class FakeHub:
    def __init__(self):
        self.selected = []
        self.theme = {"id": "hearth", "rev": "r1"}

    async def handler(self, ws):
        node = "nas"

        async def hello():
            await ws.send(json.dumps({"type": "hello", "node": node, "fleet": FLEET, "history": {"cpu": [1, 2, 3]},
                                      "data": data(node, 10 if node == "nas" else 70), "theme": self.theme,
                                      "events": [{"id": 1, "t": 0, "lvl": "warn", "src": "docker", "msg": "[red]x", "node": "nas"}]}))

        await hello()
        async for raw in ws:
            m = json.loads(raw)
            if m.get("type") == "select":
                node = m["node"]
                self.selected.append(node)
                await hello()


async def test_live_link_and_node_switch(monkeypatch):
    hub = FakeHub()
    # the pack fetch is plain HTTP; hand back a fleet theme of SAKURA instead of starting an HTTP server
    from hearth_tty import app as app_mod
    from hearth_tty.look import Pack
    monkeypatch.setattr(app_mod, "fetch_pack", lambda base: Pack.parse({"theme": "sakura", "rev": "r1", "palettes": BUILTIN}))

    async with serve(hub.handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        app = HearthTTY(f"http://127.0.0.1:{port}")
        async with app.run_test(size=(150, 46)) as pilot:
            for _ in range(50):
                await pilot.pause(0.1)
                if app.data:
                    break
            assert app.linked and app.node == "nas"
            assert app.theme == "hearth-sakura"  # follows the fleet theme from the pack
            assert len(list(app.query(NodeCard))) == 2
            assert list(app.hist_cpu) == [1, 2, 3]
            assert 1 in app.events

            await pilot.press("right")
            for _ in range(30):
                await pilot.pause(0.1)
                if app.data and app.data["host"]["name"] == "pi":
                    break
            assert hub.selected == ["pi"] and app.node == "pi"

            await pilot.press("t")
            assert app.theme_lock and app.theme != "hearth-sakura"
            await pilot.press("f")
            assert app.theme == "hearth-sakura"

            def shown():
                return [c["name"] for c in app.ctr_items(app.data["docker"])]

            assert app.check_action("hide_stopped", ()) and not app.check_action("show_stopped", ())
            await pilot.press("s")
            await pilot.pause(0.1)
            assert not app.show_stopped
            assert app.check_action("show_stopped", ()) and not app.check_action("hide_stopped", ())
            names = shown()
            assert "db" not in names  # exited: hidden
            assert "loop" in names  # restarting: a problem, never hidden
            assert "frozen" in names
            await pilot.press("s")
            await pilot.pause(0.1)
            assert app.show_stopped and "db" in shown()
            await pilot.press("s")
            await pilot.press("1")
            await pilot.pause(0.5)
            assert hub.selected == ["pi", "nas"]
        await asyncio.sleep(0)


async def test_big_fleet_scrolls(monkeypatch):
    """More machines than fit: the strip scrolls with the wheel and follows the selected machine."""
    from hearth_tty import app as app_mod
    from hearth_tty.app import FleetStrip
    from hearth_tty.look import Pack

    monkeypatch.setattr(app_mod, "fetch_pack", lambda base: Pack.parse({"rev": "r1", "palettes": BUILTIN}))
    fleet = [{"id": f"node{i}", "name": f"node{i}", "online": True, "cpu": 5, "mem": 30} for i in range(10)]

    async def handler(ws):
        # the hub opens on a machine that starts off-screen
        async for _ in _hello_then_selects(ws, fleet, "node7"):
            pass

    async with serve(handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        app = HearthTTY(f"http://127.0.0.1:{port}")
        async with app.run_test(size=(120, 40)) as pilot:
            for _ in range(50):
                await pilot.pause(0.1)
                if len(list(app.query(NodeCard))) == 10:
                    break
            await pilot.pause(0.2)
            strip = app.query_one("#fleet", FleetStrip)
            assert strip.max_scroll_x > 0
            assert strip.outer_size.height == 5  # four-row cards plus the scrollbar
            card7 = list(app.query(NodeCard))[7]
            assert app.node == "node7" and strip.region.contains_region(card7.region)  # scrolled into view at start
            strip.scroll_home(animate=False)
            await pilot.pause(0.1)

            await pilot._post_mouse_events([MouseScrollDown], "#fleet")  # a plain mouse wheel moves it sideways
            await pilot.pause(0.1)
            assert strip.scroll_x > 0
            strip.scroll_home(animate=False)

            for _ in range(2):  # walk to the last machine with the arrow key
                await pilot.press("right")
            await pilot.pause(0.5)
            assert app.node == "node9"
            last = list(app.query(NodeCard))[-1]
            assert strip.scroll_x == strip.max_scroll_x
            assert strip.region.contains_region(last.region)  # the selected card is in view


async def _hello_then_selects(ws, fleet, start):
    async def hello(node):
        await ws.send(json.dumps({"type": "hello", "node": node, "fleet": fleet, "history": {},
                                  "data": data(node, 5), "events": [], "theme": {"id": "hearth", "rev": "r1"}}))

    await hello(start)
    async for raw in ws:
        m = json.loads(raw)
        if m.get("type") == "select":
            await hello(m["node"])
            yield m["node"]
