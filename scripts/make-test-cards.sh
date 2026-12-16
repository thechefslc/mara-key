#!/bin/sh
# Make Mara Key's own test cards with ffmpeg, so a fresh install shows something before you add your art.
#   sh scripts/make-test-cards.sh [ART_DIR] [WIDTHxHEIGHT]      (default /var/lib/mara-key/art 1920x360)
# Writes (never overwrites existing files):
#   scenes/default.mp4      idle scene: slow lagoon colours + title, 12 s loop
#   alerts/shutdown.jpg     shutdown screen (set [shutdown] scene = "shutdown" to use it)
#   alerts/test.jpg         POST /v1/alert?name=test
#   demo/test-card.jpg      a "game" marquee: POST /v1/game/start?system=demo&rom=test-card
# All made from ffmpeg's built-in sources: no outside art. Released with Mara Key under GPL-3.0.
set -eu
ART=${1:-/var/lib/mara-key/art}
SIZE=${2:-1920x360}
W=${SIZE%x*}; H=${SIZE#*x}
FONT=${FONT:-}
for f in /usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf /usr/share/fonts/TTF/DejaVuSans-Bold.ttf \
         /usr/share/fonts/dejavu/DejaVuSans-Bold.ttf; do
  [ -z "$FONT" ] && [ -f "$f" ] && FONT=$f
done
[ -n "$FONT" ] || { echo "no DejaVu Sans Bold found: apt install fonts-dejavu-core (or set FONT=/path/to.ttf)" >&2; exit 1; }
command -v ffmpeg >/dev/null || { echo "ffmpeg is missing" >&2; exit 1; }
mkdir -p "$ART/scenes" "$ART/alerts" "$ART/demo"
T=$((H * 30 / 100)); S=$((H * 9 / 100))      # title + subtitle size follow the panel height
ff() { ffmpeg -hide_banner -loglevel error -y "$@"; }
text() {  # text TEXT SIZE Y COLOUR
  printf "drawtext=fontfile=%s:text='%s':fontsize=%s:fontcolor=%s:x=(w-tw)/2:y=%s:shadowcolor=black@0.5:shadowx=3:shadowy=3" \
    "$FONT" "$1" "$2" "$4" "$3"
}
make() {  # make FILE: false (keep) when FILE's name is already there with any extension (e.g. the default art's .png)
  for f in "${1%.*}".*; do [ -e "$f" ] && { echo "keep $f"; return 1; }; done; echo "make $1"
}

# Idle scene: two slow gradients (purple sea, teal shallows), 12 s, encoded for cheap decoding on small boxes.
if make "$ART/scenes/default.mp4"; then
  ff -f lavfi -i "gradients=s=${W}x${H}:c0=0x2B1B3D:c1=0x6A3FA0:c2=0x1F8A8A:c3=0x2B1B3D:nb_colors=4:speed=0.012:duration=12:rate=30" \
     -vf "$(text 'Mara Key' "$T" "(h-th)/2-$S" white),$(text 'Put your marquee art in the art folder' "$S" "(h/2)+$S" 0xF3EAD3),format=yuv420p" \
     -c:v libx264 -preset veryfast -tune fastdecode -g 60 -movflags +faststart -an "$ART/scenes/default.mp4"
fi
still() {  # still FILE BG TITLE SUBTITLE
  make "$1" || return 0
  ff -f lavfi -i "color=c=$2:s=${W}x${H}:d=1" -frames:v 1 \
     -vf "$(text "$3" "$T" "(h-th)/2-$S" white),$(text "$4" "$S" "(h/2)+$S" 0xF3EAD3)" -q:v 3 "$1"
}
still "$ART/alerts/shutdown.jpg" 0x1B0F2E "Lights out" "See you next time"
still "$ART/alerts/test.jpg"     0x6A3FA0 "Ahoy" "Alert layer test"
if make "$ART/demo/test-card.jpg"; then
  ff -f lavfi -i "testsrc2=s=${W}x${H}:d=1" -frames:v 1 \
     -vf "drawbox=x=0:y=(ih/2)-$((T*3/4)):w=iw:h=$((T*3/2)):color=0x2B1B3D@0.85:t=fill,$(text 'TEST CARD' "$T" '(h-th)/2' white)" \
     -q:v 3 "$ART/demo/test-card.jpg"
fi
echo "test cards in $ART"
