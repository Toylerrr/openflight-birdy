#!/bin/bash
# Opens the putting page by itself when a phone joins Birdy's own Wi-Fi.  Undo: sudo bash install-portal.sh --remove
[ "$(id -u)" = 0 ] || { echo "Run with sudo."; exit 1; }
D=/etc/NetworkManager/dnsmasq-shared.d/birdy-portal.conf; U=/etc/systemd/system/birdy-portal.service
if [ "$1" = --remove ]; then systemctl disable --now birdy-portal.service; rm -f $D $U /usr/local/sbin/birdy-portal; systemctl daemon-reload; echo "Removed."; exit; fi
set -e; cd "$(dirname "$0")"
install -m 755 birdy-portal /usr/local/sbin/birdy-portal
install -d -m 755 /etc/NetworkManager/dnsmasq-shared.d; install -m 644 birdy-portal.conf $D
cat > $U <<'K'
[Unit]
Description=Open the Birdy page on joining its Wi-Fi
After=network.target
[Service]
ExecStart=/usr/local/sbin/birdy-portal
DynamicUser=yes
AmbientCapabilities=CAP_NET_BIND_SERVICE
CapabilityBoundingSet=CAP_NET_BIND_SERVICE
NoNewPrivileges=yes
Restart=always
RestartSec=5
[Install]
WantedBy=multi-user.target
K
systemctl daemon-reload; systemctl enable birdy-portal.service; systemctl restart birdy-portal.service; sync; sleep 2
systemctl is-active --quiet birdy-portal && echo "Done. The page will open by itself on Birdy's Wi-Fi." || { echo "It did not start:"; journalctl -u birdy-portal -n 5 --no-pager; }
