"""hearth [--hub URL] [--node ID] [--theme ID] | hearth --configure [URL]"""

from __future__ import annotations

import argparse
import os
import sys

from . import __version__, config
from .link import normalise, resolve_hub

C = sys.stdout.isatty() and not os.getenv("NO_COLOR")


def _c(code: str, s: str) -> str:
    return f"\x1b[{code}m{s}\x1b[0m" if C else s


def cyan(s: str) -> str:
    return _c("1;38;2;62;243;255", s)


def pink(s: str) -> str:
    return _c("1;38;2;255;62;165", s)


def dim(s: str) -> str:
    return _c("38;2;125;147;181", s)


def ok(s: str) -> str:
    return _c("38;2;93;255;158", s)


def bad(s: str) -> str:
    return _c("38;2;255;59;92", s)


def ask(prompt: str, default: str = "") -> str:
    try:
        v = input(f"{prompt}{dim(f' [{default}]') if default else ''}: ").strip()
    except EOFError:
        v = ""
    return v or default


def check(hub: str) -> list[str] | None:
    """Probe the hub and report; palette ids on success, None on failure."""
    print(dim(f"  ⟳ contacting {hub} …"))
    try:
        fleet, themes = config.probe(hub)
    except (OSError, ValueError) as e:
        why = getattr(e, "reason", None) or e
        print(bad(f"  ✖ no HEARTH hub there ({why})"))
        return None
    names = ", ".join(str(n.get("name") or n.get("id")) for n in fleet) or "no machines yet"
    print(ok(f"  ● linked: {len(fleet)} machine{'' if len(fleet) == 1 else 's'} ({names})"))
    return themes


def configure(url: str | None, theme: str | None) -> int:
    cfg = config.load()
    print(f"\n {cyan('⬡ HEARTH')} {pink('// TTY')} {dim('端末 · configure')}\n")
    interactive = url is None
    if interactive and not sys.stdin.isatty():
        print(bad("  --configure needs a terminal, or pass the address: hearth --configure http://HUB:8088"))
        return 2
    while True:
        raw = url if url is not None else ask(f"  {cyan('Hub address')} {dim('(e.g. 192.168.1.10:8088)')}",
                                                cfg.get("hub") or resolve_hub(None)[0])
        try:
            hub = normalise(raw)
        except ValueError as e:
            print(bad(f"  ✖ {e}"))
            if not interactive:
                return 2
            continue
        themes = check(hub)
        if themes is not None or not interactive:
            break
        if ask(f"  {cyan('Save it anyway?')} {dim('(y/N)')}").lower().startswith("y"):
            break
    cfg["hub"] = hub
    if theme is not None:
        if theme in ("", "fleet"):
            cfg.pop("theme", None)
        else:
            cfg["theme"] = theme
    elif interactive:
        ids = themes or []
        if ids:
            print(dim(f"  palettes: {' '.join(ids)}"))
        t = ask(f"  {cyan('Theme')} {dim('(blank = follow the fleet)')}", cfg.get("theme", "")).lower()
        if t in ("", "fleet"):
            cfg.pop("theme", None)
        elif config.ID.match(t):
            cfg["theme"] = t
        else:
            print(bad(f"  ✖ ignoring theme {t!r}"))
    p = config.save(cfg)
    print(f"\n  {ok('✔ saved')} {dim(str(p))}")
    print(f"  Run {cyan('hearth')} to open it.  {dim('(ﾉ◕ヮ◕)ﾉ*:･ﾟ✧')}\n")
    return 0 if themes is not None or interactive else 1


def main(argv: list[str] | None = None) -> int:
    prog = os.path.basename(sys.argv[0]) if sys.argv and sys.argv[0] else "hearth"
    if prog not in ("hearth", "hearth-tty"):
        prog = "hearth"
    ap = argparse.ArgumentParser(
        prog=prog,
        description="HEARTH // TTY 端末 — watch a HEARTH homelab hub from the terminal.",
        epilog=f"Hub address: --hub, then $HEARTH_TTY_HUB or $HEARTH_HUB, then the saved config ({config.path()}), "
               "then the hub NEOSH is linked to, then http://127.0.0.1:8088.")
    ap.add_argument("--configure", nargs="?", const="", metavar="URL",
                    help="set the hub (and theme) and save them; asks interactively when no URL is given")
    ap.add_argument("--hub", metavar="URL", help="HEARTH hub address for this run, e.g. http://192.168.1.10:8088 or nas:8088")
    ap.add_argument("--node", metavar="ID", help="open this machine first (as ?node= on the dashboard)")
    ap.add_argument("--theme", metavar="ID", help="use this palette instead of following the fleet theme "
                                                  "(with --configure: save it; 'fleet' clears it)")
    ap.add_argument("-V", "--version", action="version", version=f"hearth-tty {__version__}")
    a = ap.parse_args(argv)

    if a.configure is not None:
        return configure(a.configure or a.hub or None, a.theme)

    cfg = config.load()
    try:
        hub, src = resolve_hub(a.hub, cfg.get("hub"))
    except ValueError as e:
        ap.error(str(e))
    if src == "default" and not config.path().exists() and sys.stdin.isatty() and sys.stdout.isatty():
        print(dim("  No hub configured yet. Let's set one up (you can redo this any time with: hearth --configure)."))
        if configure(None, None) != 0:
            return 1
        cfg = config.load()
        hub, src = resolve_hub(a.hub, cfg.get("hub"))
    from .app import run  # Textual is slow to import; keep --help and --configure fast

    run(hub, src, a.node or cfg.get("node"), a.theme or cfg.get("theme"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
