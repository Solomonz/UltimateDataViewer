#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Runs Ultimate Data Viewer in a Python environment of its own (.venv, beside this script), so nothing depends on
# the packages installed on this system. The first run makes the environment and installs what pyproject.toml
# lists (that needs the internet once); later runs reuse it, and reinstall only when pyproject.toml changes.
#
#   ./udv.sh info        ./udv.sh convert mario        ./udv.sh serve        ./udv.sh --help
#
# UDV_PYTHON=/path/to/python3 picks the Python the environment is made from (3.10 or later).
set -e
here=$(cd "$(dirname "$0")" && pwd)
venv="$here/.venv"
python="$venv/bin/python"

if [ ! -x "$python" ]; then
    base="${UDV_PYTHON:-}"
    if [ -z "$base" ]; then
        for candidate in python3.14 python3.13 python3.12 python3.11 python3.10 python3 python; do
            if command -v "$candidate" >/dev/null 2>&1 &&
               "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
                base=$candidate
                break
            fi
        done
    fi
    if [ -z "$base" ]; then
        echo "udv: needs Python 3.10 or later; install it (python3), or set UDV_PYTHON to one." >&2
        exit 1
    fi
    echo "udv: making its Python environment in .venv (once)..." >&2
    if ! "$base" -m venv "$venv"; then
        echo "udv: could not make the environment. On Debian or Ubuntu, install python3-venv first." >&2
        rm -rf "$venv"
        exit 1
    fi
fi

stamp="$venv/.udv-installed"
want=$(cksum < "$here/pyproject.toml")
if [ ! -f "$stamp" ] || [ "$(cat "$stamp")" != "$want" ]; then
    echo "udv: installing what it needs into .venv..." >&2
    "$python" -m pip install --quiet --disable-pip-version-check -e "$here"
    printf '%s' "$want" > "$stamp"
fi

exec "$python" -m udv "$@"
