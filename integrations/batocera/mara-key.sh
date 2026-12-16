#!/bin/bash
# Mara Key hook for Batocera: tells the marquee what the cabinet is doing.
# Installed as /userdata/system/scripts/mara-key.sh by install.sh. Settings: /userdata/system/mara-key/marquee.conf
# Callers:
#   Batocera itself (runs every script in /userdata/system/scripts):  gameStart|gameStop <system> <emulator> <core> <rom path>
#   EmulationStation event scripts (configs/emulationstation/scripts/<event>/mara-key.sh):
#     game-selected     -> mara-key.sh select <system> <rom path> <game name>   (the name: marquee pack matching)
#     system-selected   -> mara-key.sh system <system>
#     screensaver-start -> mara-key.sh screensaver
#     screensaver-stop  -> mara-key.sh wake
#   by hand: mara-key.sh test | idle
# System + rom come from the rom path (/userdata/roms/<system>/...), so collections show the real system.
# Every call returns at once; the work runs in the background, in order (one lock).
USERDATA="${USERDATA:-/userdata}"
HOME_DIR="$USERDATA/system/mara-key"
CONF="$HOME_DIR/marquee.conf"
LOG="$USERDATA/system/logs/mara-key.log"
CUEMARK="${TMPDIR:-/tmp}/mara-key-hook.cue"

MARQUEE="http://marquee:8090"; TOKEN=""
ON_GAME_LIST="game"; ON_SYSTEM_LIST="system"; ON_SCREENSAVER="idle"; ON_WAKE="clear"; HISCORE="auto"
[ -f "$CONF" ] && . "$CONF"
MARQUEE="${MARQUEE%/}"

log() { echo "$(date '+%F %T') $*" >>"$LOG"; }

from_path() {  # /userdata/roms/<system>/[sub/]<rom>.<ext> -> SYS + ROM
  local p="${1#"$USERDATA"/roms/}"
  SYS="${p%%/*}"; ROM=$(basename "$1"); ROM="${ROM%.*}"
}

send() {  # $1 = route under /v1, then name=value pairs (URL-encoded by curl)
  local route="$1" args=() kv; shift
  for kv in "$@"; do args+=(--data-urlencode "$kv"); done
  curl -s -o /dev/null -m 3 --connect-timeout 1 ${TOKEN:+-H "Authorization: Bearer $TOKEN"} -X POST "${args[@]}" "$MARQUEE/v1/$route"
}

clear_cue() { curl -s -o /dev/null -m 3 --connect-timeout 1 ${TOKEN:+-H "Authorization: Bearer $TOKEN"} -X DELETE "$MARQUEE/v1/cue"; rm -f "$CUEMARK"; }
clear_ours() { [ -f "$CUEMARK" ] && clear_cue; }   # only a cue this hook started (leave other programs' cues alone)

show() {  # idle | scene:<name> | widget:<name> | none
  case "$1" in
    idle)      clear_ours; send idle ;;
    scene:*)   send cue "scene=${1#scene:}" "loop=true" && touch "$CUEMARK" ;;
    widget:*)  send cue "widget=${1#widget:}" "loop=true" && touch "$CUEMARK" ;;
    none|"")   ;;
    match)     ;;   # the screensaver sync service (mara_key_screensaver) picks the scene per video
    *)         log "unknown setting '$1' (use idle, scene:<name>, widget:<name>, match, system or none)" ;;
  esac
}

hiscore() {  # newest saved high-score file for SYS/ROM -> the marquee's high-score line (silent when none)
  [ "$HISCORE" = off ] && return
  [ -f "$HOME_DIR/hiscore.py" ] && [ -d "$HOME_DIR/hi2txt-xml" ] || return
  local f; f=$(ls -t "$USERDATA"/saves/"$SYS"/*/"$ROM".hi "$USERDATA"/saves/"$SYS"/*/hi/"$ROM".hi 2>/dev/null | head -1)
  [ -n "$f" ] && MARAKEY_TOKEN="$TOKEN" timeout 5 python3 "$HOME_DIR/hiscore.py" --db "$HOME_DIR/hi2txt-xml" --hi "$f" --rom "$ROM" \
    --put "$MARQUEE" --system "$SYS"
}

if [ "$1" = test ]; then   # in the foreground, says what it found
  echo "marquee: $MARQUEE (settings: $CONF)"
  if out=$(curl -s -m 3 --connect-timeout 2 "$MARQUEE/v1/status"); then
    echo "reachable: $(echo "$out" | head -c 120)"; exit 0
  fi
  echo "NOT reachable: check MARQUEE in $CONF" >&2; exit 1
fi

(
  exec 9>"${TMPDIR:-/tmp}/mara-key-hook.lock"
  flock -w 5 9 || exit 0     # keep the calls in order (select ... start)
  case "$1" in
    select)      [ "$ON_GAME_LIST" = game ] || { show "$ON_GAME_LIST"; exit 0; }
                 from_path "$3"; [ -n "$SYS" ] && [ -n "$ROM" ] || exit 0
                 log "select $SYS/$ROM"; clear_ours; send game/select "system=$SYS" "rom=$ROM" "title=$4"; hiscore ;;
    gameStart)   from_path "$5"; log "start $SYS/$ROM"; clear_ours; send game/start "system=$SYS" "rom=$ROM"; hiscore ;;
    gameStop)    from_path "$5"; log "stop $SYS/$ROM"; send game/stop "system=$SYS" "rom=$ROM"; hiscore ;;
    system)      log "system $2"
                 if [ "$ON_SYSTEM_LIST" = system ]; then   # that system's marquee (its own art, else its name card)
                   own=""; [ -f "$USERDATA/system/configs/emulationstation/collections/custom-$2.cfg" ] && own="collection=true"
                   [ -n "$2" ] && { clear_ours; send system/select "system=$2" ${own:+"$own"}; }
                 else show "$ON_SYSTEM_LIST"; fi ;;
    screensaver) log "screensaver"; show "$ON_SCREENSAVER" ;;
    wake)        log "wake"; [ "$ON_WAKE" = clear ] && clear_cue ;;
    idle|menu)   log "idle"; show idle ;;
  esac
  [ "$(wc -l <"$LOG" 2>/dev/null || echo 0)" -gt 500 ] && tail -n 200 "$LOG" >"$LOG.tmp" && mv "$LOG.tmp" "$LOG"
) >/dev/null 2>&1 &
exit 0
