#!/bin/sh
# Turns the Pi's automatic updates on or off. Arcade Box runs this with sudo.
#   pi_updates.sh on|off restart|no-restart
# The updating itself is done by Debian's unattended-upgrades, about once a day.
set -e
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C DEBIAN_FRONTEND=noninteractive
case "$1" in on) on=1 ;; off) on=0 ;; *) echo "use on or off"; exit 2 ;; esac
case "$2" in restart) restart=true ;; no-restart) restart=false ;; *) echo "use restart or no-restart"; exit 2 ;; esac

if [ "$on" = 1 ] && [ ! -x /usr/bin/unattended-upgrade ]; then
    apt-get update
    apt-get -o DPkg::Lock::Timeout=120 install -y unattended-upgrades
fi

new=$(mktemp)
trap 'rm -f "$new"' EXIT
cat > "$new" <<EOF
// Written by Arcade Box (Settings > Automatic Pi updates).
APT::Periodic::Update-Package-Lists "$on";
APT::Periodic::Unattended-Upgrade "$on";
Unattended-Upgrade::Automatic-Reboot "$restart";
Unattended-Upgrade::Automatic-Reboot-Time "04:00";
// Debian's own updates are already on the list. These are the Pi's.
Unattended-Upgrade::Origins-Pattern {
    "origin=Raspberry Pi Foundation,codename=\${distro_codename}";
    "origin=Raspbian,codename=\${distro_codename}";
};
EOF
install -m 644 -o root -g root "$new" /etc/apt/apt.conf.d/52arcade-updates

if [ "$on" = 1 ] && [ -d /run/systemd/system ]; then
    systemctl enable --now apt-daily.timer apt-daily-upgrade.timer
fi
