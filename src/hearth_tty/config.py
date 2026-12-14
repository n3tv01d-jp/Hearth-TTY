"""The saved settings: ~/.config/hearth-tty/config, plain `key = value` lines (written by `hearth --configure`)."""

from __future__ import annotations

import json
import os
import re
import tempfile
import urllib.request
from pathlib import Path

KEYS = ("hub", "theme", "node")
ID = re.compile(r"^[a-z0-9_]{1,32}$")


def path() -> Path:
    if os.getenv("HEARTH_TTY_CONFIG"):
        return Path(os.environ["HEARTH_TTY_CONFIG"])
    return Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config") / "hearth-tty" / "config"


def load() -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        text = path().read_text(errors="replace")
    except OSError:
        return out
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        k, sep, v = line.partition("=")
        k, v = k.strip(), v.strip().strip("'\"")
        if sep and k in KEYS and v:
            out[k] = v
    return out


def save(cfg: dict[str, str]) -> Path:
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# hearth-tty settings. Edit by hand or run: hearth --configure", ""]
    lines += [f"{k} = {cfg[k]}" for k in KEYS if cfg.get(k)]
    fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".config.")
    try:
        with os.fdopen(fd, "w") as f:
            f.write("\n".join(lines) + "\n")
        os.replace(tmp, p)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return p


def probe(hub: str, timeout: float = 4.0) -> tuple[list[dict], list[str]]:
    """Ask the hub for its machines and palette ids. Raises OSError/ValueError when it isn't a HEARTH hub."""

    def get(route: str):
        req = urllib.request.Request(f"{hub}{route}", headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read(1 << 20))

    fleet = get("/api/fleet")
    if not isinstance(fleet, list):
        raise ValueError("that answered, but it doesn't look like a HEARTH hub")  # noqa: TRY004 (callers catch ValueError)
    try:
        themes = [p["id"] for p in get("/api/theme").get("palettes") or [] if isinstance(p, dict) and "id" in p]
    except (OSError, ValueError, AttributeError):
        themes = []
    return [n for n in fleet if isinstance(n, dict)], themes
