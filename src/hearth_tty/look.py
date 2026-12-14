"""The HEARTH look: palettes, the fleet theme and KAGARI's shared lines from the hub's theme pack."""

from __future__ import annotations

import json
import re
import urllib.request
from dataclasses import dataclass, field

from textual.theme import Theme

from .fmt import CRIT, OK, WARN

KEYS = ("a1", "a2", "a3", "surface", "bg", "bg2", "panel", "text", "dim", "faint")
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
ID = re.compile(r"^[a-z0-9_]{1,32}$")

# Same values as HEARTH's built-in palettes (hearth/app/hearth/pack.py), used until a hub answers.
_P = [
    ("hearth", "HEARTH", "炉心", "#3ef3ff #ff3ea5 #9b7bff #0e142a #05060d #0a0d1c #090d1c #d8f6ff #7d93b5 #45567a"),
    ("redline", "REDLINE", "赤警報", "#ff6a3d #ffd23f #ff9a76 #260e0c #0b0405 #160808 #180909 #ffe9e0 #b58a7d #6e4a42"),
    ("mecha", "MECHA", "機甲", "#8dff5c #ffe14d #4dffd2 #101e10 #040805 #08110a #09140b #e4ffe0 #86a982 #47613f"),
    ("sakura", "SAKURA", "桜", "#ff9ad5 #8fdcff #d4b3ff #241022 #0b0510 #150a18 #180a1a #ffeaf6 #b48aa6 #6b4a63"),
    ("eclipse", "ECLIPSE", "月蝕", "#c3a6ff #ffcb5c #7fb4ff #16102a #06050e #0d0a1c #0e0a1e #ece6ff #8d86b5 #4c4675"),
    ("kurenai", "KURENAI", "紅", "#ff2e4d #ff8a8a #c21a3a #22060a #0a0203 #160406 #1a0508 #ffe3e6 #b57a82 #6e3a42"),
    ("abyss", "ABYSS", "深海", "#2f9bff #3effc1 #5a6bff #061226 #02060d #051022 #050e1e #def0ff #7a97b8 #3c5475"),
    ("aurum", "AURUM", "黄金", "#ffc94a #fff1b8 #d98b2b #1e1608 #090702 #141006 #161006 #fff5dc #b5a27a #6e5f3e"),
    ("specter", "SPECTER", "幽霊", "#e6eef7 #9fb4c9 #6e8296 #14171c #060708 #0d0f12 #101216 #f2f5f8 #8c96a2 #4c5560"),
]
BUILTIN = [{"id": i, "name": n, "jp": j, **dict(zip(KEYS, cols.split()))} for i, n, j, cols in _P]


def _clean(s: object, n: int) -> str:
    """Plain text only: control characters and Rich markup brackets can't sneak in from the hub."""
    return re.sub(r"[\x00-\x1f\x7f]", "", str(s))[:n]


def valid_palette(p: object) -> dict | None:
    if not isinstance(p, dict) or not isinstance(p.get("id"), str) or not ID.match(p["id"]):
        return None
    if not all(isinstance(p.get(k), str) and HEX.match(p[k]) for k in KEYS):
        return None
    out = {k: p[k].lower() for k in KEYS}
    out["id"] = p["id"]
    out["name"] = _clean(p.get("name") or p["id"].upper(), 32)
    out["jp"] = _clean(p.get("jp") or "", 16)
    return out


def valid_line(x: object) -> dict | None:
    if not isinstance(x, dict) or not all(isinstance(x.get(k), str) and x[k] for k in ("kao", "en", "jp")):
        return None
    line = {"kao": _clean(x["kao"], 40), "en": _clean(x["en"], 300), "jp": _clean(x["jp"], 80)}
    if isinstance(x.get("until"), (int, float)):
        line["until"] = x["until"]
    return line


def textual_theme(p: dict) -> Theme:
    return Theme(
        name=f"hearth-{p['id']}", primary=p["a1"], secondary=p["a3"], accent=p["a2"],
        foreground=p["text"], background=p["bg"], surface=p["panel"], panel=p["surface"],
        success=OK, warning=WARN, error=CRIT, dark=True,
        variables={"text-muted": p["dim"], "footer-key-foreground": p["a1"], "footer-background": p["bg2"],
                   "block-cursor-background": p["a1"], "scrollbar": p["faint"], "border": p["faint"]},
    )


@dataclass
class Pack:
    """What the hub's GET /api/theme says (or the built-ins when there's no hub)."""

    theme: str = "hearth"
    rev: str | None = None
    palettes: list[dict] = field(default_factory=lambda: [dict(p) for p in BUILTIN])
    greetings: list[dict] = field(default_factory=list)
    idle: list[dict] = field(default_factory=list)

    def get(self, pid: str) -> dict | None:
        return next((p for p in self.palettes if p["id"] == pid), None)

    @classmethod
    def parse(cls, data: dict) -> Pack:
        pals = [p for p in (valid_palette(x) for x in data.get("palettes") or []) if p][:64] or [dict(p) for p in BUILTIN]
        k = data.get("kagari") or {}
        pack = cls(
            theme=str(data.get("theme") or "hearth"), rev=str(data.get("rev") or "") or None, palettes=pals,
            greetings=[x for x in (valid_line(g) for g in k.get("greetings") or []) if x][:24],
            idle=[x for x in (valid_line(g) for g in k.get("idle") or []) if x][:64],
        )
        if not pack.get(pack.theme):
            pack.theme = "hearth"
        return pack


def fetch_pack(base: str, timeout: float = 5.0) -> Pack:
    req = urllib.request.Request(f"{base}/api/theme", headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return Pack.parse(json.loads(r.read(1 << 20)))
