#!/bin/sh
# Print the selected absolute dependency path. Progress/errors go to stderr.
# Default: pinned submodule, bootstrapped on demand. FM1_BASE: user-owned checkout.
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
if [ -n "${FM1_BASE:-}" ]; then
    BASE=$(CDPATH= cd -- "$FM1_BASE" && pwd) || exit 1
    if [ ! -f "$BASE/tools/build.py" ] || [ ! -f "$BASE/include/plat.h" ] || [ ! -f "$BASE/bsp/chip/usb.c" ]; then
        echo 'FM1_BASE must point to an fm1-base checkout with its bsp submodule initialized.' >&2
        exit 1
    fi

else
    BASE="$ROOT/fm1-base"
    if [ ! -f "$BASE/tools/build.py" ]; then
        git -C "$ROOT" submodule update --init --recursive -- fm1-base >&2
    elif [ ! -f "$BASE/bsp/chip/usb.c" ]; then
        git -C "$BASE" submodule update --init --recursive >&2
    fi
fi
printf '%s\n' "$BASE"
