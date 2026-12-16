#!/bin/sh
# Mara Key container start: runs as root just long enough to set up, then the player runs as the mara-key user.
#   - no config mounted: a starter config (the stock example) in /etc/mara-key if that is writable, else used as is
#   - the framebuffer: mara-key joins whatever group owns it on the host (its number differs between boxes)
#   - state + uploads folders and <pack>/imported: owned by mara-key (they may be fresh host folders owned by root)
# Extra arguments go to the player (e.g. --check).
set -eu
CONF=${MARAKEY_CONFIG:-/etc/mara-key/config.toml}
STOCK=/opt/mara-key/config/config.example.toml
if [ ! -f "$CONF" ]; then
  if cp "$STOCK" "$CONF" 2>/dev/null; then echo "mara-key: no config found, wrote the stock one to $CONF"
  else echo "mara-key: no config at $CONF (and can't write one there): using the stock config"; CONF=$STOCK; fi
fi
cd /opt/mara-key
val() {  # a value from the merged config (config.toml + the page's settings), "" if it can't be read
  python3 -c 'import sys; from marakey import config; c = config.load_safe(sys.argv[1])[0]; print(eval(sys.argv[2], {"c": c}))' \
    "$CONF" "$1" 2>/dev/null || true
}
FB=$(val 'c["panel"]["device"]'); FB=${FB:-/dev/fb0}
if [ -e "$FB" ]; then
  gid=$(stat -c %g "$FB")
  if ! id -G mara-key | tr ' ' '\n' | grep -qx "$gid"; then
    grp=$(getent group "$gid" | cut -d: -f1)
    [ -n "$grp" ] || { grp=fb-host; groupadd -g "$gid" "$grp"; }
    usermod -aG "$grp" mara-key
  fi
else
  echo "mara-key: $FB is not in the container: pass it in (compose: devices: [\"$FB:$FB\"]); the player will say more"
fi
STATE=$(val '__import__("os").path.dirname(c["state"]["file"])'); STATE=${STATE:-/var/lib/mara-key/state}
install -d -m 750 "$STATE"; chown -R mara-key:mara-key "$STATE"
UP=$(val 'c["art"]["uploads"]')
if [ -n "$UP" ]; then
  if ! { install -d -m 2775 "$UP" "$UP/scenes" "$UP/alerts" && chown -R mara-key:mara-key "$UP"; } 2>/dev/null; then
    echo "mara-key: $UP is read-only here: its art shows, but uploads from the page will fail"   # e.g. mounted :ro
  fi
fi
PACK=$(val 'c["pack"]["folder"]'); PACK=${PACK:-/var/lib/mara-key/pack}
if [ "$(val 'int(c["pack"]["import_max_gb"] > 0)')" != 0 ]; then   # page imports go ONLY into <pack>/imported
  if ! { install -d -m 2775 "$PACK/imported" && chown mara-key:mara-key "$PACK/imported"; } 2>/dev/null; then
    echo "mara-key: $PACK is read-only here: imports from the page won't work (mount it without :ro)"
  fi
fi
install -d -o mara-key -g mara-key -m 755 "$RUNTIME_DIRECTORY"
exec setpriv --reuid=mara-key --regid=mara-key --init-groups --no-new-privs --inh-caps=-all \
  python3 -m marakey --config "$CONF" "$@"
