#!/bin/sh
# Mara Key hook kit for Batocera: install, update or remove it. Run it ON the Batocera box, or from another
# machine with --ssh. Only touches /userdata (survives Batocera updates), no reboot needed. The first install restarts
# EmulationStation once (never while a game runs): it only finds new hooks when it starts.
#
#   sh install.sh [--hiscore] [--islands] [MARQUEE_URL]     install or update (e.g. http://marquee:8090)
#   sh install.sh --ssh root@batocera [same options]        the same, over ssh from this machine
#   sh install.sh uninstall [--all]                         remove the hooks (--all: settings + high-score files too)
#
#   --hiscore   also install the high-score reader and download its rules (hi2txt-xml, GPL-2.0, ~6 MB, from GitHub)
#   --islands   the island sample: screensaver = island-sundown (a screensaver setting you changed yourself is kept)
#   --theme[=ZIP_OR_DIR]  also the "mara-key-islands" EmulationStation theme (downloaded from the release, or the
#               zip/folder given; --theme=charted = the sea-chart sister "mara-key-charted" instead, --theme=islands
#               = the default; a zip/folder of either is told apart by its theme.xml) and the screensaver sync service (ON_SCREENSAVER="match": a video's marquee
#               scene of the same name); pick the theme in Main menu -> User interface settings -> Theme set.
#               Also the 4 island screensaver videos (island-cay/chart/sundown/night.mp4, from the release's
#               mara-key-screensavers.zip) in a folder of their own, /userdata/screensaver-mara-key, and ES's
#               screensaver set to play them ("random video", custom video source = that folder): ES restarts once.
#   --loops=ZIP_OR_DIR  take the screensaver videos from this zip/folder instead of the download (with --theme)
#   --no-loops  --theme without the screensaver videos (ES's screensaver settings stay as they are)
#   --holiday-loops  with the screensaver videos: also their holiday versions (OPTIONAL, ~200 MB, the release's
#               mara-key-screensavers-holidays.zip): on a holiday the marquee knows (Christmas, Halloween, ...) the
#               screensaver plays e.g. island-cay@christmas.mp4 as island-cay.mp4. Installed once, they stay through
#               later updates without the option; `uninstall` removes them.
set -e
USERDATA="${USERDATA:-/userdata}"
KIT=$(cd "$(dirname "$0")" && pwd)
HOME_DIR="$USERDATA/system/mara-key"
CONF="$HOME_DIR/marquee.conf"
HOOK="$USERDATA/system/scripts/mara-key.sh"
ES="$USERDATA/system/configs/emulationstation/scripts"
EVENTS="game-selected system-selected screensaver-start screensaver-stop"
THEME_NAME=mara-key-islands
THEMES="mara-key-islands mara-key-charted"
RELEASE="https://github.com/thechefslc/mara-key/releases/latest/download"
LOOPS_URL="${LOOPS_URL:-$RELEASE/mara-key-screensavers.zip}"
HOLIDAY_LOOPS_URL="${HOLIDAY_LOOPS_URL:-$RELEASE/mara-key-screensavers-holidays.zip}"
LOOPS_DIR="$USERDATA/screensaver-mara-key"
LOOPS_STORE="$USERDATA/system/mara-key/loops"   # every version (holidays); LOOPS_DIR links the one on now
ES_SETTINGS="$USERDATA/system/configs/emulationstation/es_settings.cfg"
SERVICE="$USERDATA/system/services/mara_key_screensaver"
RULES_URL="https://github.com/GreatStoneEx/hi2txt-xml/archive/refs/heads/main.tar.gz"

say() { echo "mara-key: $*"; }

if [ "$1" = --ssh ]; then   # copy the kit (and the high-score reader) over and run this script there
  host="$2"; shift 2
  [ -n "$host" ] || { echo "usage: sh install.sh --ssh root@batocera [options]" >&2; exit 2; }
  hs="$KIT/../../feeders/hiscore/hiscore.py"
  tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
  cp -r "$KIT" "$tmp/batocera"; [ -f "$hs" ] && cp "$hs" "$tmp/batocera/hiscore.py"
  args=""
  for a in "$@"; do   # a local theme zip/folder rides along in the kit
    case "$a" in
      --theme=islands|--theme=charted) ;;
      --theme=*) cp -r "${a#--theme=}" "$tmp/batocera/theme-src" || exit 1
                 a="--theme=/tmp/mara-key-kit/batocera/theme-src" ;;
      --loops=*) cp -r "${a#--loops=}" "$tmp/batocera/loops-src" || exit 1
                 a="--loops=/tmp/mara-key-kit/batocera/loops-src" ;;
    esac
    args="$args $a"
  done
  tar cf - -C "$tmp" batocera | ssh "$host" 'rm -rf /tmp/mara-key-kit && mkdir /tmp/mara-key-kit && tar xf - -C /tmp/mara-key-kit &&
    sh /tmp/mara-key-kit/batocera/install.sh '"$args"'; rc=$?; rm -rf /tmp/mara-key-kit; exit $rc'
  exit $?
fi

es_running() { pgrep -f "^emulationstation" >/dev/null 2>&1; }
es_stop() {  # ES writes es_settings.cfg when it quits: change it only while ES is stopped
  es_running || return 1
  /etc/init.d/S31emulationstation stop >/dev/null 2>&1 || true
  for _ in $(seq 1 40); do es_running || return 0; sleep 0.5; done
  echo "EmulationStation did not stop: screensaver settings not changed" >&2; exit 1
}
es_start() { (setsid /etc/init.d/S31emulationstation start </dev/null >/dev/null 2>&1 &) ; }
es_set() {  # es_set TYPE NAME VALUE: set or add one setting in es_settings.cfg
  if [ ! -f "$ES_SETTINGS" ]; then mkdir -p "$(dirname "$ES_SETTINGS")"; printf '<?xml version="1.0"?>\n<config>\n</config>\n' >"$ES_SETTINGS"; fi
  if grep -q "name=\"$2\"" "$ES_SETTINGS"; then
    sed -i "s|<$1 name=\"$2\" value=\"[^\"]*\" */>|<$1 name=\"$2\" value=\"$3\" />|" "$ES_SETTINGS"
  else
    sed -i "s|</config>|\t<$1 name=\"$2\" value=\"$3\" />\n</config>|" "$ES_SETTINGS"
  fi
}

if [ "$1" = uninstall ]; then
  if [ -f "$SERVICE" ]; then
    batocera-services stop mara_key_screensaver >/dev/null 2>&1 || "$SERVICE" stop || true
    batocera-services disable mara_key_screensaver >/dev/null 2>&1 || true
    rm -f "$SERVICE"; say "removed the screensaver sync service"
  fi
  if [ -d "$LOOPS_DIR" ]; then
    if grep -q "name=\"SlideshowScreenSaverVideoDir\" value=\"$LOOPS_DIR\"" "$ES_SETTINGS" 2>/dev/null; then
      was=no; es_stop && was=yes
      es_set string SlideshowScreenSaverVideoDir "$USERDATA/screensaver"
      [ "$was" = yes ] && es_start
      say "ES's screensaver folder set back to $USERDATA/screensaver"
    fi
    rm -rf "$LOOPS_DIR" "$LOOPS_STORE"; say "removed the island screensaver videos"
  fi
  for t in $THEMES; do
    if [ -d "$USERDATA/themes/$t" ]; then
      rm -rf "$USERDATA/themes/$t"
      say "removed the $t theme (if it was picked, ES goes back to its stock theme at the next start)"
    fi
  done
  rm -f "$HOOK"
  for e in $EVENTS; do rm -f "$ES/$e/mara-key.sh"; rmdir "$ES/$e" 2>/dev/null || true; done
  if [ "$2" = --all ]; then rm -rf "$HOME_DIR"; say "removed the hooks, settings and high-score files"
  else say "removed the hooks; settings + high-score files kept in $HOME_DIR (uninstall --all removes them)"; fi
  exit 0
fi

HISCORE=no; ISLANDS=no; THEME=no; THEME_SRC=""; LOOPS=yes; LOOPS_SRC=""; HOLIDAY_LOOPS=no; URL=""
for a in "$@"; do
  case "$a" in
    --hiscore) HISCORE=yes ;;
    --islands) ISLANDS=yes ;;
    --theme) THEME=yes ;;
    --theme=islands) THEME=yes; THEME_NAME=mara-key-islands ;;
    --theme=charted) THEME=yes; THEME_NAME=mara-key-charted ;;
    --theme=*) THEME=yes; THEME_SRC="${a#--theme=}" ;;
    --loops=*) LOOPS_SRC="${a#--loops=}" ;;
    --no-loops) LOOPS=no ;;
    --holiday-loops) HOLIDAY_LOOPS=yes ;;
    http://*|https://*) URL="${a%/}" ;;
    *) echo "unknown option: $a (see the top of install.sh)" >&2; exit 2 ;;
  esac
done
[ -d "$USERDATA/system" ] || { echo "no $USERDATA/system here: run this on the Batocera box, or use --ssh" >&2; exit 1; }

STAMP=$(date +%Y%m%d-%H%M%S)
backup() {  # keep a copy of a file we are about to replace, if it differs
  [ -f "$1" ] && ! cmp -s "$1" "$2" || return 0
  mkdir -p "$HOME_DIR/backup-$STAMP"; cp -p "$1" "$HOME_DIR/backup-$STAMP/$(echo "${1#"$USERDATA"/}" | tr / _)"
}
put() {  # put SRC DEST: copy, executable
  backup "$2" "$1"; mkdir -p "$(dirname "$2")"; cp "$1" "$2"; chmod 755 "$2"
}

mkdir -p "$HOME_DIR" "$USERDATA/system/logs"
put "$KIT/mara-key.sh" "$HOOK"
NEW_HOOKS=no; ES_FRESH=no   # ES_FRESH: the theme part below already restarted ES
for e in $EVENTS; do [ -f "$ES/$e/mara-key.sh" ] || NEW_HOOKS=yes; done
for e in $EVENTS; do put "$KIT/es-scripts/$e.sh" "$ES/$e/mara-key.sh"; done

islands_on() { sed -i 's|^ON_SCREENSAVER=.*|ON_SCREENSAVER="scene:island-sundown"  # the screensaver starts|' "$CONF"; }

NEW_CONF=no
if [ -f "$CONF" ]; then
  say "settings kept: $CONF"
  if [ -n "$URL" ] && ! grep -qx "MARQUEE=\"$URL\"" "$CONF"; then
    backup "$CONF" /dev/null; sed -i "s|^MARQUEE=.*|MARQUEE=\"$URL\"|" "$CONF"; say "marquee address set to $URL"
  fi
  if [ "$ISLANDS" = yes ] && ! grep -q '^ON_SCREENSAVER="scene:island-sundown"' "$CONF"; then
    if grep -q '^ON_SCREENSAVER="idle"' "$CONF"; then
      backup "$CONF" /dev/null; islands_on; say "island sample on: the screensaver shows island-sundown"
    else say "--islands: your own ON_SCREENSAVER in $CONF is kept"; fi
  fi
else
  NEW_CONF=yes
  cp "$KIT/marquee.conf.example" "$CONF"
  [ -n "$URL" ] && sed -i "s|^MARQUEE=.*|MARQUEE=\"$URL\"|" "$CONF"
  if [ "$ISLANDS" = yes ]; then islands_on; fi
  say "settings written: $CONF"
fi

if [ "$HISCORE" = yes ]; then
  hs="$KIT/hiscore.py"; [ -f "$hs" ] || hs="$KIT/../../feeders/hiscore/hiscore.py"
  [ -f "$hs" ] || { echo "hiscore.py not found next to the kit" >&2; exit 1; }
  put "$hs" "$HOME_DIR/hiscore.py"; chmod 644 "$HOME_DIR/hiscore.py"
  if [ -d "$HOME_DIR/hi2txt-xml" ]; then say "high-score rules kept: $HOME_DIR/hi2txt-xml"
  else
    mkdir -p "$HOME_DIR/hi2txt-xml"
    curl -sfL "$RULES_URL" | tar -xz -C "$HOME_DIR/hi2txt-xml" --strip-components=4 --wildcards '*/src/main/db/*' \
      && say "high-score rules: $(ls "$HOME_DIR/hi2txt-xml" | wc -l) files" \
      || { rmdir "$HOME_DIR/hi2txt-xml" 2>/dev/null; say "could not download the high-score rules (no internet?): run again later"; }
  fi
fi

if [ "$THEME" = yes ]; then
  tmp=$(mktemp -d)
  src="$THEME_SRC"
  if [ -z "$src" ]; then
    url="${THEME_URL:-$RELEASE/$THEME_NAME.zip}"
    curl -sfL -o "$tmp/theme.zip" "$url" || { rm -rf "$tmp"; echo "could not download $url" >&2; exit 1; }
    src="$tmp/theme.zip"
  fi
  if [ -d "$src" ]; then   # a theme folder: which of the two it is says its theme.xml
    grep -q "Mara Key charted" "$src/theme.xml" 2>/dev/null && THEME_NAME=mara-key-charted
    cp -r "$src" "$tmp/$THEME_NAME"
  else
    unzip -q "$src" -d "$tmp" || { rm -rf "$tmp"; echo "not a zip: $src" >&2; exit 1; }
    [ -f "$tmp/$THEME_NAME/theme.xml" ] || for t in $THEMES; do [ -f "$tmp/$t/theme.xml" ] && THEME_NAME=$t; done
  fi
  [ -f "$tmp/$THEME_NAME/theme.xml" ] || { rm -rf "$tmp"; echo "no $THEME_NAME/theme.xml in $src" >&2; exit 1; }
  if [ -d "$USERDATA/themes/$THEME_NAME/art/logos" ]; then   # your own system pictures stay
    mkdir -p "$tmp/$THEME_NAME/art/logos"; cp -r "$USERDATA/themes/$THEME_NAME/art/logos/." "$tmp/$THEME_NAME/art/logos/"
  fi
  mkdir -p "$USERDATA/themes"; rm -rf "$USERDATA/themes/$THEME_NAME"; mv "$tmp/$THEME_NAME" "$USERDATA/themes/"
  rm -rf "$tmp"
  say "theme installed: $USERDATA/themes/$THEME_NAME (pick it: Main menu -> User interface settings -> Theme set)"
  if [ "$LOOPS" = yes ]; then
    tmp=$(mktemp -d)
    src="$LOOPS_SRC"
    if [ -z "$src" ]; then
      curl -sfL -o "$tmp/loops.zip" "$LOOPS_URL" || { rm -rf "$tmp"; echo "could not download $LOOPS_URL" >&2; exit 1; }
      src="$tmp/loops.zip"
      if [ "$HOLIDAY_LOOPS" = yes ]; then
        say "downloading the holiday screensaver videos (~200 MB)"
        curl -sfL -o "$tmp/holidays.zip" "$HOLIDAY_LOOPS_URL" \
          || { rm -rf "$tmp"; echo "could not download $HOLIDAY_LOOPS_URL" >&2; exit 1; }
      fi
    fi
    mkdir -p "$tmp/in"
    if [ -d "$src" ]; then cp "$src"/island-*.mp4 "$tmp/in/" 2>/dev/null || true
    else unzip -q -j "$src" 'island-*.mp4' -d "$tmp/in" || { rm -rf "$tmp"; echo "not a zip: $src" >&2; exit 1; }; fi
    if [ -f "$tmp/holidays.zip" ]; then
      unzip -q -j "$tmp/holidays.zip" 'island-*@*.mp4' -d "$tmp/in" || { rm -rf "$tmp"; echo "not a zip: $HOLIDAY_LOOPS_URL" >&2; exit 1; }
    fi
    ls "$tmp/in"/island-*.mp4 >/dev/null 2>&1 || { rm -rf "$tmp"; echo "no island-*.mp4 in $src" >&2; exit 1; }
    # every version in the store; the folder ES plays gets the plain names, as hard links the sync service swaps for
    # a holiday's version (island-cay@christmas.mp4 plays as island-cay.mp4 while it is Christmas on the marquee)
    # (only the files given are replaced: holiday versions from an earlier --holiday-loops stay)
    mkdir -p "$LOOPS_DIR" "$LOOPS_STORE"
    for f in "$tmp/in"/island-*.mp4; do rm -f "$LOOPS_STORE/${f##*/}"; cp "$f" "$LOOPS_STORE/"; done
    rm -rf "$tmp"
    for f in "$LOOPS_STORE"/island-*.mp4; do
      b=${f##*/}; case "$b" in *@*) continue ;; esac
      ln -f "$f" "$LOOPS_DIR/.$b.new" 2>/dev/null || cp -f "$f" "$LOOPS_DIR/.$b.new"; mv -f "$LOOPS_DIR/.$b.new" "$LOOPS_DIR/$b"
    done
    say "screensaver videos: $(ls "$LOOPS_DIR" | wc -l) in $LOOPS_DIR (+ $(ls "$LOOPS_STORE" | grep -c @) holiday versions)"
    if ! grep -q "name=\"SlideshowScreenSaverVideoDir\" value=\"$LOOPS_DIR\"" "$ES_SETTINGS" 2>/dev/null; then
      was=no; es_stop && was=yes
      [ -f "$ES_SETTINGS" ] && backup "$ES_SETTINGS" /dev/null
      es_set string ScreenSaverBehavior "random video"
      es_set bool SlideshowScreenSaverCustomVideoSource true
      es_set string SlideshowScreenSaverVideoDir "$LOOPS_DIR"
      [ "$was" = yes ] && { es_start; ES_FRESH=yes; say "EmulationStation restarted to pick up the screensaver settings"; }
      say "ES screensaver: random video from $LOOPS_DIR (your own videos: put them there too, or change it back in es_settings.cfg)"
    fi
  fi
  put "$KIT/mara_key_screensaver" "$SERVICE"
  batocera-services enable mara_key_screensaver >/dev/null 2>&1 || true
  "$SERVICE" stop >/dev/null 2>&1 || true; "$SERVICE" start
  grep -q '^ON_SCREENSAVER="match"' "$CONF" || {
    if [ "$NEW_CONF" = yes ]; then
      sed -i 's|^ON_SCREENSAVER=.*|ON_SCREENSAVER="match"    # the screensaver starts|' "$CONF"
      say "screensaver sync on: a video's marquee scene of the same name (ON_SCREENSAVER=\"match\")"
    else
      say "screensaver sync installed; to use it set ON_SCREENSAVER=\"match\" in $CONF"
    fi; }
fi

[ -d "$HOME_DIR/backup-$STAMP" ] && say "replaced files backed up in $HOME_DIR/backup-$STAMP"
for f in "$USERDATA"/system/scripts/*; do
  case "$f" in "$HOOK"|*'*') ;; *) grep -qiE 'marquee|pixelcade|8090|8080' "$f" 2>/dev/null &&
    say "note: $f also looks like a marquee hook; two hooks will fight, remove one" ;; esac
done
if [ "$NEW_HOOKS" = yes ] && [ "$ES_FRESH" = no ] && es_running; then   # ES looks for hooks only when it starts
  if curl -s -m 3 http://localhost:1234/runningGame 2>/dev/null | grep -q "NO GAME RUNNING" &&
     command -v batocera-es-swissknife >/dev/null 2>&1; then
    (setsid batocera-es-swissknife --restart </dev/null >/dev/null 2>&1 &)
    say "EmulationStation restarts now so it finds the new hooks"
  else say "restart EmulationStation (or the cabinet) once: it only finds new hooks when it starts"; fi
fi
say "installed. Test:"
"$HOOK" test || true
