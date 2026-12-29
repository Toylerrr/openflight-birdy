#!/bin/bash
# Sets up Birdy's device management (port 8443), start at power-on, and updates. Run: sudo bash install-admin.sh
# Safe to run again. Undo: sudo bash install-admin.sh --remove
# Everything is inside main(), so this file can be replaced by an update while it runs.
URL=https://github.com/Toylerrr/openflight-birdy.git
STATE=/var/lib/birdy; HELPER=/usr/local/sbin/birdy-admin; SUDOERS=/etc/sudoers.d/birdy-admin
AVAHI=/etc/avahi/services/birdy.service; UNITS=/etc/systemd/system; NAME=openflight-birdy
die(){ echo "$*" >&2; exit 1; }
as(){ runuser -u "$U" -- env HOME="$(getent passwd "$U" | cut -d: -f6)" GIT_TERMINAL_PROMPT=0 "$@"; }
g(){ as git -C "$REPO" "$@"; }
OLDSTART='^@reboot[[:space:]].*/run\.sh[[:space:]]*$'

remove(){
  systemctl disable --now birdy-admin.service birdy-page.service 2>/dev/null
  rm -f $UNITS/birdy-admin.service $UNITS/birdy-page.service $SUDOERS $HELPER $AVAHI; systemctl daemon-reload
  echo "Removed. Birdy's page no longer starts by itself. To start it by hand, run run.sh."
  echo "The pairing keys and certificate are still in $STATE. Delete that folder to forget them."
}

repo(){                                                       # updates need a git checkout
  if [ -e "$REPO/.git" ]; then g config core.fileMode false; return; fi
  echo "Connecting this copy to GitHub, so it can be updated..."
  g init -q -b main && g config core.fileMode false && g remote add origin $URL
  if ! g fetch -q --no-tags origin +refs/heads/main:refs/remotes/origin/main || ! g cat-file -e origin/main:putt-ui/birdy_admin.py 2>/dev/null; then
    rm -rf "$REPO/.git"; echo "That didn't work, so updates are off for now. Run this again when Birdy is online."; return; fi
  g reset -q origin/main; local B="$REPO/before-git-$(date +%Y%m%d-%H%M%S)" f       # changes nothing on disk yet
  while IFS= read -r -d '' f; do [ -f "$REPO/$f" ] && { as mkdir -p "$B/$(dirname "$f")"; as cp -p "$REPO/$f" "$B/$f"; }; done < <(g diff -z --name-only)
  g checkout -q -f -- .; if [ -d "$B" ]; then echo "Files that differed from GitHub were kept in $B"; fi
}

certificate(){                                                # made once and kept: a new one means pairing again
  [ -s $STATE/cert.pem ] && [ -s $STATE/key.pem ] && return
  as openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -sha256 -not_before 20200101000000Z -not_after 20400101000000Z -subj "/CN=$NAME" \
    -addext "subjectAltName=DNS:$NAME.local" -addext "basicConstraints=critical,CA:FALSE" -keyout $STATE/key.new -out $STATE/cert.new 2>/dev/null || die "Couldn't make the certificate. This needs OpenSSL 3.4 or later."
  chmod 600 $STATE/key.new $STATE/cert.new; mv $STATE/key.new $STATE/key.pem; mv $STATE/cert.new $STATE/cert.pem
}

hostname_(){
  local a=${BIRDY_HOSTNAME:-}; [ "$(hostname)" = $NAME ] && return
  if [ -z "$a" ] && [ -t 0 ]; then read -r -p "Change this Pi's name from $(hostname) to $NAME, so $NAME.local finds it? The old name stops working. [y/N] " a; fi
  case $a in [Yy]*) ;; *) echo "The name stays $(hostname)."; return;; esac
  if [ -d /etc/cloud ]; then                                  # cloud-init would put the old name back at the next start
    echo "preserve_hostname: true" > /etc/cloud/cloud.cfg.d/99-birdy.cfg
    [ -f /etc/cloud/templates/hosts.debian.tmpl ] && ! grep -q "$NAME" /etc/cloud/templates/hosts.debian.tmpl && echo "127.0.1.1 $NAME" >> /etc/cloud/templates/hosts.debian.tmpl
  fi
  grep -qw "$NAME" /etc/hosts || echo "127.0.1.1 $NAME" >> /etc/hosts
  hostnamectl set-hostname $NAME; systemctl try-restart avahi-daemon.service; echo "This Pi is now $NAME.local."
}

main(){
  [ "$(id -u)" = 0 ] || die "Run with sudo."
  [ "$1" = --remove ] && { remove; return; }
  set -e; umask 022
  U=${SUDO_USER:-}; [[ $U =~ ^[a-z_][a-z0-9_-]*$ ]] && [ "$U" != root ] || die "Run this with sudo from Birdy's normal user."
  REPO=$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd); UI=$REPO/putt-ui
  [[ $REPO =~ ^[A-Za-z0-9/._-]+$ ]] || die "Move this folder somewhere without spaces or unusual characters in its path."
  [ "$(stat -c %U "$REPO")" = "$U" ] || die "The folder $REPO must belong to $U."
  local need=(); for c in git iw gcc openssl; do PATH=$PATH:/usr/sbin:/sbin command -v $c >/dev/null || need+=($c); done
  if [ ${#need[@]} -gt 0 ]; then echo "Installing ${need[*]}..."; apt-get update -qq && apt-get install -y -qq --no-install-recommends "${need[@]}" >/dev/null; fi
  repo
  for f in birdy-admin birdy_admin.py birdy_update.py birdy-wifi admin.html ../VERSION; do [ -f "$UI/$f" ] || die "$UI/$f is missing."; done
  as bash -c 'cd "$1" && chmod +x cap.sh run.sh
    [ ballfit.so -nt ballfit.c ] || { gcc -O3 -mcpu=cortex-a53 -shared -fPIC -o ballfit.so.new ballfit.c -lm && mv ballfit.so.new ballfit.so; }
    [ puttcap -nt puttcap.c ] || { gcc -O3 -mcpu=cortex-a53 -o puttcap.new puttcap.c -lpthread && mv puttcap.new puttcap; }' _ "$UI"

  install -d -m 700 -o "$U" -g "$(id -gn "$U")" $STATE
  [ -s $STATE/id ] || as bash -c 'umask 077; od -An -N8 -tx1 /dev/urandom | tr -d " \n" > "$1"' _ $STATE/id
  certificate

  install -m 755 -o root -g root "$UI/birdy-admin" $HELPER.new; mv $HELPER.new $HELPER
  local t; t=$(mktemp); cat > "$t" <<S
# Birdy's user may run this one helper as root, and nothing else through this file.
Defaults!$HELPER !use_pty, !syslog, !pam_session
$U ALL=(root) NOPASSWD: $HELPER
S
  visudo -cqf "$t" || die "The permission file didn't pass its check, so nothing was changed."
  install -m 440 -o root -g root "$t" $SUDOERS; rm -f "$t"

  local HOTSPOT=
  if [ ! -f /etc/NetworkManager/system-connections/birdy-hotspot.nmconnection ]; then HOTSPOT=$(bash "$UI/install-hotspot.sh") || die "$HOTSPOT"
  else install -m 755 "$UI/birdy-wifi" /usr/local/sbin/birdy-wifi; systemctl try-restart birdy-wifi.service; fi

  cat > $UNITS/birdy-page.service <<S
[Unit]
Description=Birdy putting page
[Service]
User=$U
WorkingDirectory=$UI
ExecStart=/usr/bin/python3 -u $UI/setup_ui.py
Restart=always
RestartSec=3
[Install]
WantedBy=multi-user.target
S
  # KillMode=process: a join or an update that is under way must survive a restart of this service.
  cat > $UNITS/birdy-admin.service <<S
[Unit]
Description=Birdy device management
After=NetworkManager.service
[Service]
User=$U
WorkingDirectory=$UI
ExecStart=/usr/bin/python3 -u $UI/birdy_admin.py
StateDirectory=birdy
StateDirectoryMode=0700
RuntimeDirectory=birdy
RuntimeDirectoryPreserve=yes
UMask=0077
KillMode=process
Nice=10
CPUWeight=20
IOWeight=20
Restart=always
RestartSec=5
[Install]
WantedBy=multi-user.target
S
  if [ -d /etc/avahi/services ]; then cat > $AVAHI <<S
<?xml version="1.0" standalone="no"?>
<!DOCTYPE service-group SYSTEM "avahi-service.dtd">
<service-group><name replace-wildcards="yes">Birdy on %h</name>
<service><type>_birdy._tcp</type><port>8080</port><txt-record>id=$(cat $STATE/id)</txt-record><txt-record>api=1</txt-record></service></service-group>
S
  fi

  if crontab -u "$U" -l 2>/dev/null | grep -q "$OLDSTART"; then
    echo "Birdy's page now starts as a system service, so this line is being removed from $U's crontab:"
    crontab -u "$U" -l | grep "$OLDSTART"
    { crontab -u "$U" -l | grep -v "$OLDSTART" || true; } | crontab -u "$U" -
  fi
  pkill -u "$U" -f '^/bin/bash .*putt[^ ]*/run\.sh$' || true; pkill -u "$U" -f '^python3 -u setup_ui\.py$' || true      # the one the crontab started
  sleep 1; hostname_
  systemctl daemon-reload; systemctl enable -q birdy-page.service birdy-admin.service; systemctl restart birdy-page.service birdy-admin.service; sync
  for _ in $(seq 45); do
    if curl -fs -m 4 http://127.0.0.1:8080/api/v1/info >/dev/null && curl -fsk -m 4 https://127.0.0.1:8443/api/v1/pair >/dev/null; then
      echo "Done. Pair Birdy from OpenFlight Manager, or open https://$(hostname).local:8443 and choose a password."
      [ -n "$HOTSPOT" ] && echo "$HOTSPOT"; return 0
    fi; sleep 2
  done
  die "Birdy's programs didn't start. See: journalctl -u birdy-page -u birdy-admin"
}
main "$@"; exit
