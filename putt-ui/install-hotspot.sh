#!/bin/bash
# Birdy's own Wi-Fi when no known one is in range.  Undo: sudo bash install-hotspot.sh --remove
[ "$(id -u)" = 0 ] || { echo "Run with sudo."; exit 1; }
C=/etc/NetworkManager/system-connections/birdy-hotspot.nmconnection
if [ "$1" = --remove ]; then systemctl disable --now birdy-wifi.service; rm -f /etc/systemd/system/birdy-wifi.service /usr/local/sbin/birdy-wifi; nmcli con delete birdy-hotspot; systemctl daemon-reload; echo "Removed."; exit; fi
set -e
install -m 755 "$(dirname "$0")/birdy-wifi" /usr/local/sbin/birdy-wifi
PW=${BIRDY_WIFI_PASSWORD:-$(tr -dc a-hjkmnp-z2-9 < /dev/urandom | head -c 12 || true)}      # a new one per install, or set your own
[ ${#PW} -ge 8 ] || { echo "The password needs at least 8 characters."; exit 1; }
umask 077; cat > $C <<K
[connection]
id=birdy-hotspot
uuid=$(cat /proc/sys/kernel/random/uuid)
type=wifi
interface-name=wlan0
autoconnect=false

[wifi]
mode=ap
ssid=Birdy
band=bg
channel=6

[wifi-security]
key-mgmt=wpa-psk
proto=rsn
pairwise=ccmp
group=ccmp
pmf=1
psk=$PW

[ipv4]
method=shared
address1=10.42.0.1/24

[ipv6]
method=disabled
K
chmod 600 $C; nmcli con load $C; umask 022
cat > /etc/systemd/system/birdy-wifi.service <<'U'
[Unit]
Description=Birdy Wi-Fi fallback
After=NetworkManager.service
Wants=NetworkManager.service
[Service]
ExecStart=/usr/local/sbin/birdy-wifi
Restart=always
RestartSec=10
[Install]
WantedBy=multi-user.target
U
systemctl daemon-reload; systemctl enable birdy-wifi.service; systemctl restart birdy-wifi.service; sync
nmcli -t -f NAME con show | grep -qx birdy-hotspot && systemctl is-active --quiet birdy-wifi && echo "Done. Birdy stays on your Wi-Fi and makes its own when it can't find it. Network: Birdy  Password: $PW" || echo "Something went wrong. Nothing about your normal Wi-Fi was changed."
