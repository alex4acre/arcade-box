#!/bin/sh
# Starts Arcade Box. Add --windowed to run it in a window.
cd "$(dirname "$(readlink -f "$0")")" && exec python3 -m arcadebox "$@"
