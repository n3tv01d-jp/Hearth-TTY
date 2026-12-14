#!/usr/bin/env bash
# Install (or update) the `hearth` command from this checkout, then offer to configure the hub.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

if command -v uv >/dev/null; then
    uv tool install --force --reinstall "$here"
elif command -v pipx >/dev/null; then
    pipx install --force "$here"
else
    echo "Needs uv (https://docs.astral.sh/uv/) or pipx." >&2
    exit 1
fi

if ! command -v hearth >/dev/null; then
    echo "Installed, but 'hearth' isn't on your PATH yet. Run: uv tool update-shell  (then open a new terminal)" >&2
    exit 0
fi

cfg=${HEARTH_TTY_CONFIG:-${XDG_CONFIG_HOME:-$HOME/.config}/hearth-tty/config}
if [[ ! -f $cfg && -t 0 ]]; then
    hearth --configure
else
    echo "Done. Run: hearth   (change the hub with: hearth --configure)"
fi
