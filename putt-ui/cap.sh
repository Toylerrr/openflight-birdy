#!/bin/bash
# cap.sh RINGFILE EXPOSURE_US GAIN : 640x400 at about 289 fps.   cap.sh set EXPOSURE_US GAIN : change while running.
for m in /dev/media*; do media-ctl -d $m -p 2>/dev/null | grep -q unicam-image && D=$m; done
S=$(media-ctl -d $D -e "ov9281 10-0060")
ctl(){ v4l2-ctl -d $S -c exposure=$(awk "BEGIN{print int($1/7.97+.5)}"),analogue_gain=$(awk "BEGIN{print int($2*16+.5)}"); }
[ "$1" = set ] && { ctl $2 $3; exit; }
media-ctl -d $D -V "'ov9281 10-0060':0 [fmt:Y8_1X8/640x400 field:none]" && v4l2-ctl -d $S -c horizontal_blanking=890 && v4l2-ctl -d $S -c vertical_blanking=34 && ctl $2 $3 || exit 1
exec "$(dirname "$0")/puttcap" 640 400 640 "$1"
