# HEARTH // TTY 端末

[HEARTH](../hearth) in the terminal. It shows the same live telemetry as the browser dashboard, in the same sci-fi HUD style: numbered panels with Japanese subtitles, the fleet's palette and KAGARI commenting on what she sees. Use it over SSH, on a headless box, or in a tmux pane next to your work.

<p align="center">
  <img src="assets/hearth-tty.png" alt="hearth-tty showing a three-machine fleet: CORE, NETWORK, THERMAL, CONTAINERS, STORAGE and SYSTEM LOG panels with KAGARI below" width="100%">
</p>

It's a client of a running hub. It reads the same `/ws` stream as the dashboard, so there's nothing to install on the hub and no new port to open.

## Install

```bash
./install.sh             # from a checkout: installs the `hearth` command, then asks for your hub
```

That's `uv tool install .` (or `pipx install .`) plus a first `hearth --configure`. It puts `hearth` (and the longer alias `hearth-tty`) in `~/.local/bin`. Run `./install.sh` again after pulling changes to update. `uv tool uninstall hearth-tty` removes it.

You need Python 3.10+ and a terminal with true colour and a font that has the box-drawing and Japanese glyphs. Any modern terminal works: kitty, Alacritty, foot, WezTerm, GNOME Terminal, Windows Terminal or tmux with `Tc`.

## Use

```bash
hearth                   # open it
hearth --configure       # set the hub (and optionally a theme), checks that the hub answers, saves it
hearth --configure nas:8088 --theme sakura   # the same without questions; --theme fleet clears the theme
hearth --hub pi:8088     # a different hub for this run only
```

If no hub is set anywhere the first time you run `hearth`, it asks for one before it opens.

### Settings

`hearth --configure` writes `~/.config/hearth-tty/config` (`$XDG_CONFIG_HOME` is respected; `$HEARTH_TTY_CONFIG` picks another file). It's plain text you can edit by hand:

```
hub = http://192.168.1.10:8088
theme = sakura     # optional: leave it out to follow the fleet theme
node = nas         # optional: the machine to open first
```

The hub address is looked up in this order, first match wins:

1. `--hub URL`
2. `$HEARTH_TTY_HUB`, then `$HEARTH_HUB` (the variable HEARTH's agents use)
3. The saved config
4. The hub [NEOSH](../neosh) is linked to (`neo link URL`, read from `~/.config/neosh/neosh.conf`)
5. `http://127.0.0.1:8088`

`nas:8088` is read as `http://nas:8088`. A sub-path behind a reverse proxy works too, for example `https://lab.example/hearth`.

| Option | |
|---|---|
| `--configure [URL]` | Set and save the hub (asks when no URL is given) |
| `--hub URL` | The hub's address for this run |
| `--node ID` | Open this machine first (like `?node=` on the dashboard) |
| `--theme ID` | Use this palette and ignore the fleet theme (with `--configure`: save it) |

## Panels

| Panel | What it shows |
|---|---|
| Fleet strip | One card per machine: online or LOST, CPU, memory, hottest temperature, containers and alerts. Click a card or press its number to switch to it. When there are more machines than fit, a scrollbar appears under the cards: scroll with the mouse wheel, or use `←` `→` and the strip follows the selected machine. |
| 01 CORE 炉心 | CPU gauge and its history, one bar per core, memory, swap, load average, clock speed, CPU temperature, CPU model |
| 02 NETWORK 通信 | The primary interface with RX/TX rates and their history, totals, TCP/UDP counts, plus every other interface |
| 03 THERMAL 熱源 | Every sensor, scaled to its critical point and coloured by warn/crit level, plus fans |
| 04 CONTAINERS 艦隊 | Containers with state, health, CPU, memory and compose project. Broken ones are listed first. |
| 05 STORAGE 記憶域 | Filesystem usage, the hub's days-until-full forecast and S.M.A.R.T. drive health |
| 09 SYSTEM LOG 記録 | The hub's event log for the whole fleet |
| KAGARI 篝 | The navigator, with the same priorities as the dashboard: meltdowns, silent nodes, recoveries, Docker trouble, drive health, full or filling disks, heat, CPU and memory pressure, heavy traffic. When all is calm she rotates through greetings and idle lines, including the shared ones from the hub's theme pack. |

On a terminal narrower than 110 columns the panels stack and the page scrolls.

## Keys

| Key | |
|---|---|
| `←` `→` / `[` `]` | Previous / next machine |
| `1`–`9` | Jump to a machine |
| `t` | Next palette, in this terminal only |
| `f` | Follow the fleet theme again |
| `s` | Hide / show stopped containers (`exited` or `created`). Restarting, dead and paused containers always stay listed, so trouble is never hidden. The footer shows which one `s` will do next. |
| `r` | Reports for the machine you're watching (see below) |
| `/` | Filter the system log as you type. `Enter` keeps the filter, `Esc` clears it |
| `e` | Log level: everything → warnings and up → critical only |
| `n` | Log: only events from the machine you're watching |
| `q` | Quit |

## Reports

`r` opens a full-screen report for the machine you're watching, built from the hub's archive (`/api/report`, the same data as the dashboard's reports). Inside it:

| Key | |
|---|---|
| `d` | Daily: the last 24 hours |
| `w` | Weekly: the last 7 days |
| `m` | The last 30 days |
| `Esc` / `r` | Back to the dashboard |

A report has KAGARI's summary, the headline numbers (average and peak CPU, the hottest moment, traffic, incidents, how much of the time the machine was watched), a day-by-day table (⚡ busiest day, ♨ hottest), the containers that used the most CPU, storage growth, restart streaks and beacon uptime. Sections with nothing to show are left out. A hub that runs without its database has no reports; KAGARI says so.

## System log filter

The log holds the hub's recent events for the whole fleet (up to 500 while hearth-tty runs). Filters combine:

- `/` searches as you type. Every word has to appear in the message, source, machine or level, so `docker nas` finds Docker events on nas. Matches are highlighted.
- `e` cycles everything → warnings and up → critical only.
- `n` shows only the machine you're watching, and follows you when you switch machines.

The log's bottom edge shows the active filters and how many events match, e.g. `“docker” · warn + crit · 6/80`. Events from earlier days show their weekday (`Sat 09:10`).

## Themes

hearth-tty follows the fleet. When someone picks a theme in HEARTH, every open hearth-tty switches too, just like the dashboard, GATE, ARSENAL, RyuCore, KuroDeck and NEOSH. It loads `GET /api/theme` when it connects and again whenever the theme `rev` the hub sends changes. Custom palettes and KAGARI lines from your `pack.json` are included. With no hub it uses the nine built-in palettes. Status colours (green / amber / red) never change with the theme, as in HEARTH.

## Security

- **Read-only.** hearth-tty never sends anything to the hub except which machine to watch. It has no container controls, so it's safe to leave running on a shared screen.
- Everything the hub sends is shown as plain text. Container names, event messages and pack text can't inject terminal escapes or markup, and control characters in pack text are stripped.
- Like the dashboard, the hub has no login. If yours sits behind an authenticating reverse proxy, hearth-tty can't log in through it yet. Reach the hub over your LAN or an SSH tunnel instead (`ssh -L 8088:localhost:8088 hub`, then `hearth-tty --hub localhost:8088`).

## Development

```bash
uv sync --group dev
uv run pytest          # unit tests + the app driven against a fake hub
uv run hearth          # run from the checkout without installing
uv run ruff check src tests
```

| File | |
|---|---|
| `report.py` | Fetching and laying out the reports |
| `cli.py`, `config.py` | The `hearth` command, `--configure` and the saved settings |
| `link.py` | Finds the hub and keeps the `/ws` link open, with the dashboard's backoff |
| `look.py` | Palettes, the theme pack and the Textual themes made from them |
| `kagari.py` | KAGARI's lines and priorities |
| `app.py`, `hearth.tcss` | The Textual app and its layout |

## License

Copyright (C) 2026 n3tv01d. [GNU Affero General Public License v3.0](LICENSE), the same as HEARTH.
