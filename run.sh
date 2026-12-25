#!/bin/sh
# Starts Arcade Box. Add --windowed to run it in a window.
# The braces make sh read all of this first, because an update can replace this file.
{
    cd "$(dirname "$(readlink -f "$0")")" || exit
    case " $* " in
        *" --play "*) ;;
        *) python3 -m arcadebox.rescue "$@" || true ;;      # once after the Pi starts: get updates
    esac
    exec python3 -m arcadebox "$@"
}
