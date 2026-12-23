#!/bin/sh
# Sets up Arcade Box on Raspberry Pi OS (or any Debian or Ubuntu desktop).
set -e
cd "$(dirname "$(readlink -f "$0")")"
if [ "$(id -u)" = 0 ]; then
    echo "Run this without sudo. It asks for your password when it needs it."
    exit 1
fi
packages=""
sudo="${ARCADE_SUDO:-sudo}"     # Arcade Box sets this when it updates itself
python3 -c "import pygame" 2>/dev/null || packages="$packages python3-pygame"
# For MakeCode games: numpy makes the sounds, and Node.js runs the converter.
python3 -c "import numpy" 2>/dev/null || packages="$packages python3-numpy"
command -v node >/dev/null || command -v nodejs >/dev/null || packages="$packages nodejs"
if [ -n "$packages" ]; then
    $sudo apt-get update
    $sudo apt-get install -y --no-install-recommends $packages
fi
apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$apps"
cat > "$apps/arcade-box.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Arcade Box
Comment=Browse, install and play your games
Exec="$PWD/run.sh"
Icon=applications-games
Categories=Game;
EOF
echo "Done! Start it with ./run.sh, or from the Games menu."
