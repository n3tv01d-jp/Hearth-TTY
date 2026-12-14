"""The link to a HEARTH hub: the same /ws stream the browser dashboard reads."""

from __future__ import annotations

import asyncio
import json
import os
import re
from collections.abc import Awaitable, Callable
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

DEFAULT_HUB = "http://127.0.0.1:8088"


def normalise(url: str) -> str:
    """'nas:8088' → 'http://nas:8088'; trailing slashes go. Sub-paths (reverse proxies) are kept."""
    url = url.strip()
    if not re.match(r"^https?://", url, re.IGNORECASE):
        url = "http://" + url
    parts = urlsplit(url)
    if not parts.hostname:
        raise ValueError(f"not a hub address: {url!r}")
    return urlunsplit((parts.scheme.lower(), parts.netloc, parts.path.rstrip("/"), "", ""))


def neosh_hub() -> str | None:
    """The hub NEOSH is linked to (`neo link URL`), so both follow the same fleet."""
    cfg = Path(os.getenv("NEOSH_CONFIG") or Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config") / "neosh/neosh.conf")
    try:
        for line in cfg.read_text(errors="replace").splitlines():
            k, sep, v = line.partition("=")
            if sep and k.strip() == "hub":
                v = v.split("#", 1)[0].strip().strip("'\"")
                return v if v and v != "off" else None
    except OSError:
        pass
    return None


def resolve_hub(arg: str | None, saved: str | None = None) -> tuple[str, str]:
    """(url, where it came from): --hub, then $HEARTH_TTY_HUB / $HEARTH_HUB, then the saved config,
    then NEOSH's link, then localhost."""
    for src, val in (("--hub", arg), ("$HEARTH_TTY_HUB", os.getenv("HEARTH_TTY_HUB")),
                     ("$HEARTH_HUB", os.getenv("HEARTH_HUB")), ("config", saved), ("neosh", neosh_hub())):
        if val:
            return normalise(val), src
    return DEFAULT_HUB, "default"


def ws_url(base: str, node: str | None) -> str:
    parts = urlsplit(base)
    scheme = "wss" if parts.scheme == "https" else "ws"
    q = f"node={quote(node)}" if node else ""
    return urlunsplit((scheme, parts.netloc, parts.path + "/ws", q, ""))


class Link:
    """Keeps one connection to the hub open, reconnecting with backoff like the dashboard does."""

    def __init__(self, base: str, on_message: Callable[[dict], Awaitable[None] | None],
                 on_state: Callable[[bool, str | None], None]) -> None:
        self.base = base
        self.on_message = on_message
        self.on_state = on_state
        self.node: str | None = None
        self.ws: ClientConnection | None = None

    async def select(self, node: str) -> None:
        self.node = node
        if self.ws is not None:
            try:
                await self.ws.send(json.dumps({"type": "select", "node": node}))
            except ConnectionClosed:
                pass

    async def run(self) -> None:
        retry = 1.0
        while True:
            try:
                async with connect(ws_url(self.base, self.node), open_timeout=8, max_size=8 << 20,
                                   ping_interval=20, ping_timeout=20) as ws:
                    self.ws = ws
                    retry = 1.0
                    self.on_state(True, None)
                    async for raw in ws:
                        try:
                            m = json.loads(raw)
                        except ValueError:
                            continue
                        if isinstance(m, dict):
                            r = self.on_message(m)
                            if asyncio.iscoroutine(r):
                                await r
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001 (any failure means: no link, try again)
                self.on_state(False, _why(e))
            else:
                self.on_state(False, "hub closed the link")
            finally:
                self.ws = None
            await asyncio.sleep(retry)
            retry = min(retry * 1.6, 15.0)


def _why(e: Exception) -> str:
    if isinstance(e, ConnectionRefusedError) or "Connect call failed" in str(e):
        return "connection refused"
    if isinstance(e, TimeoutError):
        return "timed out"
    msg = str(e) or e.__class__.__name__
    if isinstance(e, OSError) and e.strerror:
        msg = e.strerror
    return msg[:120]
