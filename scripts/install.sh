#!/bin/sh
# Install (or update) Mara Key on the marquee box. Run as root from a copy of the repo:  sudo sh scripts/install.sh
# Leaves the service DISABLED on a first install; your config and art are never overwritten.
# ART_OWNER=<user> makes the art + pack folders writable for that user (so you can rsync art in without sudo).
# Media folders (default under /var/lib/mara-key): ART_DIR=<folder> (your art), UPLOADS_DIR=<folder> (the page's
# uploads; "" = off), PACK_DIR=<folder> (a marquee pack read in place), or MEDIA_DIR=<folder> = all three in it
# (art/, uploads/, pack/). They are written into /etc/mara-key/config.toml ([art] root/uploads, [pack] folder) and
# created; later installs keep what config.toml says. A USB disk, /srv, /mnt ... or under /home all work (the service
# gets read access there; it must be able to read the folder: the installer warns if it can't).
# Mara Key's own default art (island scenes, system marquees, alert cards, widget backgrounds, a demo marquee) goes in
# /var/lib/mara-key/default-art, downloaded from the release on every install/update (scripts/get-art.py, checksummed,
# only what changed; NO_ART_DOWNLOAD=1 skips it). Your art in /var/lib/mara-key/art is never overwritten; copies of the
# defaults that older versions put there are removed. No download? Test cards are made instead
# (scripts/make-test-cards.sh; PANEL=WxH sets their size, default 1920x360; NO_TEST_CARDS=1 skips them).
# A new config starts on the "island-cay" scene, or on the test card "default" when the download didn't work.
set -eu
SRC=$(cd "$(dirname "$0")/.." && pwd)
command -v ffmpeg >/dev/null || { echo "ffmpeg is missing: apt install ffmpeg fonts-dejavu-core" >&2; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "need Python 3.11+" >&2; exit 1; }
id mara-key >/dev/null 2>&1 || useradd --system --no-create-home --home-dir /nonexistent \
  --shell /usr/sbin/nologin --groups video mara-key
install -d -m 755 /opt/mara-key /etc/mara-key /var/lib/mara-key
rm -rf /opt/mara-key/marakey.new
cp -r "$SRC/marakey" /opt/mara-key/marakey.new
find /opt/mara-key/marakey.new -name __pycache__ -prune -exec rm -rf {} +
rm -rf /opt/mara-key/marakey && mv /opt/mara-key/marakey.new /opt/mara-key/marakey
python3 -m compileall -q /opt/mara-key/marakey   # the service user can't write here: compile once, start fast
# the cabinet kits the setup page hands out (/setup/batocera.tar) + the high-score reader they install
rm -rf /opt/mara-key/integrations /opt/mara-key/feeders
mkdir -p /opt/mara-key/feeders/hiscore
cp -r "$SRC/integrations" /opt/mara-key/integrations
cp "$SRC/feeders/hiscore/hiscore.py" /opt/mara-key/feeders/hiscore/hiscore.py
# the stock config, for "Reset to defaults" on the page (config.DEFAULTS_KEEP)
install -d -m 755 /opt/mara-key/config /var/lib/mara-key/default-art
install -m 644 "$SRC/config/config.example.toml" /opt/mara-key/config/config.example.toml
DEF=/var/lib/mara-key/default-art
NEW_CONFIG=
if [ ! -f /etc/mara-key/config.toml ]; then
  install -m 644 "$SRC/config/config.example.toml" /etc/mara-key/config.toml
  NEW_CONFIG=1
fi
# media folders: given ones go into config.toml, then everything below uses what config.toml says
mk() ( cd /opt/mara-key && python3 -m marakey --config /etc/mara-key/config.toml "$@" )
if [ -n "${MEDIA_DIR:-}" ]; then
  ART_DIR=${ART_DIR-$MEDIA_DIR/art}; UPLOADS_DIR=${UPLOADS_DIR-$MEDIA_DIR/uploads}; PACK_DIR=${PACK_DIR-$MEDIA_DIR/pack}
fi
[ -n "${ART_DIR:-}" ] && mk --set-folder art "$ART_DIR"
[ -n "${UPLOADS_DIR+set}" ] && mk --set-folder uploads "$UPLOADS_DIR"
[ -n "${PACK_DIR:-}" ] && mk --set-folder pack "$PACK_DIR"
ART=$(mk --paths | sed -n 's/^art //p'); PACK=$(mk --paths | sed -n 's/^pack //p')
not_system() {  # refuse to create/own a system folder
  case "$2" in
    /|/etc|/etc/*|/usr|/usr/*|/bin|/bin/*|/sbin|/sbin/*|/lib|/lib/*|/boot|/boot/*|/proc|/proc/*|/sys|/sys/*|/dev|/dev/*|/opt/mara-key|/opt/mara-key/*|/root|/root/*|/var/lib/mara-key/state|/var/lib/mara-key/state/*)
      echo "$1 = $2 is a system folder: pick another (e.g. /var/lib/mara-key/$1, /srv/marquee/$1)" >&2; exit 1 ;;
  esac
}
not_system art "$ART"; not_system pack "$PACK"
install -d -m 755 "$ART" "$ART/scenes" "$ART/alerts" "$PACK"
rm -f "$ART/.default-art"   # the old "default art set" stamp
if [ -z "${NO_ART_DOWNLOAD:-}" ]; then
  python3 "$SRC/scripts/get-art.py" --tidy "$ART" "$DEF" || echo "default art not (fully) downloaded"
fi
if [ -z "${NO_TEST_CARDS:-}" ] && ! ls "$DEF"/alerts/shutdown.* >/dev/null 2>&1; then
  sh "$SRC/scripts/make-test-cards.sh" "$DEF" "${PANEL:-1920x360}"
fi
if [ -n "$NEW_CONFIG" ]; then
  { ls "$DEF"/scenes/island-cay.* || ls "$ART"/scenes/island-cay.*; } >/dev/null 2>&1 ||
    sed -i 's/^scene = "island-cay"\( *\)#.*/scene = "default"\1# art\/scenes\/default.mp4 (the test card; the island scenes did not download)/' \
      /etc/mara-key/config.toml
fi
install -m 644 "$SRC/systemd/mara-key.service" /etc/systemd/system/mara-key.service
install -m 644 "$SRC/systemd/mara-key-console.service" /etc/systemd/system/mara-key-console.service
if [ -n "${ART_OWNER:-}" ]; then   # (a FAT/exFAT disk can't change owners: then its mount options decide)
  chown -R "$ART_OWNER" "$ART" 2>/dev/null && chown "$ART_OWNER" "$PACK" 2>/dev/null || echo "note: couldn't give $ART / $PACK to $ART_OWNER"
fi
mk --check
# The sandbox hides /home from the service: media there gets read-only access instead (a drop-in).
MEDIA_DROPIN=/etc/systemd/system/mara-key.service.d/media.conf
UP=$(mk --uploads-dir)
case "$ART $PACK $UP" in
  /home/*|*" /home/"*)
    install -d -m 755 /etc/systemd/system/mara-key.service.d
    printf '[Service]\n# media under /home (written by install.sh): read-only access instead of hidden\nProtectHome=read-only\n' > "$MEDIA_DROPIN" ;;
  *) rm -f "$MEDIA_DROPIN" ;;
esac
for d in "$ART" "$PACK"; do   # the service user must be able to read them (a home folder is often private)
  command -v runuser >/dev/null && ! runuser -u mara-key -- test -r "$d" -a -x "$d" 2>/dev/null &&
    echo "WARNING: the service (user mara-key) can't read $d: chmod o+rx it and the folders above it" >&2
done
echo "media: art $ART · pack $PACK · default art $DEF"
# The web page's art uploads (art.uploads in config.toml, default /var/lib/mara-key/uploads): the service may write
# there and nowhere else besides its state folder. A drop-in adds that folder to the systemd sandbox; change
# art.uploads = run this again. Empty = uploads off.
DROPIN=/etc/systemd/system/mara-key.service.d/uploads.conf
case "$UP" in
  "") rm -f "$DROPIN"; echo "art uploads: off" ;;
  /|/etc|/etc/*|/usr|/usr/*|/bin|/bin/*|/sbin|/sbin/*|/lib|/lib/*|/boot|/boot/*|/proc|/proc/*|/sys|/sys/*|/dev|/dev/*|/opt/mara-key|/opt/mara-key/*|/root|/root/*)
    echo "art.uploads = $UP is a system folder: refusing to make it writable (pick e.g. /var/lib/mara-key/uploads)" >&2; exit 1 ;;
  *)
    install -d -o mara-key -g mara-key -m 2775 "$UP" "$UP/scenes" "$UP/alerts"
    install -d -m 755 /etc/systemd/system/mara-key.service.d
    printf '[Service]\n# art.uploads from config.toml (written by install.sh): the page may upload art here\nReadWritePaths=%s\n' "$UP" > "$DROPIN"
    echo "art uploads: $UP" ;;
esac
# Imports from a download link (the page's Marquee pack card): written ONLY into <pack folder>/imported; the rest
# of the pack folder stays read-only to the service. pack.import_max_gb = 0 in config.toml turns imports off.
IMP_DROPIN=/etc/systemd/system/mara-key.service.d/pack-import.conf
IMP="$PACK/imported"
if [ "$(mk --import-max-gb)" = 0 ]; then
  rm -f "$IMP_DROPIN"; echo "pack imports: off"
elif install -d -o mara-key -g mara-key -m 2775 "$IMP" 2>/dev/null && chown mara-key:mara-key "$IMP" 2>/dev/null; then
  install -d -m 755 /etc/systemd/system/mara-key.service.d
  printf '[Service]\n# <pack folder>/imported (written by install.sh): the page may import marquees here\nReadWritePaths=%s\n' "$IMP" > "$IMP_DROPIN"
  echo "pack imports: $IMP"
else
  rm -f "$IMP_DROPIN"; echo "note: couldn't make $IMP for the service (a FAT disk?): imports from the page won't work"
fi
systemctl daemon-reload
systemctl enable --quiet mara-key-console 2>/dev/null && systemctl restart mara-key-console ||
  echo "note: couldn't switch off the text console's cursor (it may blink on top of still pictures)"
# The clock: Mara Key shows it but never sets it (docs/CONFIG.md "Time"). Boxes without a battery-backed clock (Orange Pi,
# Raspberry Pi) start at a wrong time after every power cut until NTP fixes it. SET_NTP=1 turns on systemd-timesyncd
# without asking; NTP_SERVER=<host> picks the server (default pool.ntp.org; your router is a good pick).
if ! pgrep -x chronyd >/dev/null && ! pgrep -x ntpd >/dev/null && ! pgrep -x ntpsec >/dev/null \
   && [ "$(timedatectl show -p NTPSynchronized --value 2>/dev/null)" != yes ] \
   && [ "$(timedatectl show -p NTP --value 2>/dev/null)" != yes ]; then
  echo "nothing keeps this box's clock right (no NTP service running): clocks stay hidden until it is synced."
  ans=${SET_NTP:-}
  if [ -z "$ans" ] && [ -t 0 ]; then printf "turn on systemd-timesyncd with %s? [y/N] " "${NTP_SERVER:-pool.ntp.org}"; read -r ans; fi
  case "$ans" in
    1|y|Y|yes)
      command -v /lib/systemd/systemd-timesyncd >/dev/null || [ -x /usr/lib/systemd/systemd-timesyncd ] \
        || apt-get install -y systemd-timesyncd
      install -d /etc/systemd/timesyncd.conf.d
      printf '[Time]\nNTP=%s\n' "${NTP_SERVER:-pool.ntp.org}" > /etc/systemd/timesyncd.conf.d/mara-key.conf
      timedatectl set-ntp true && systemctl restart systemd-timesyncd && echo "time sync on (${NTP_SERVER:-pool.ntp.org})" ;;
    *) echo "  later: sudo SET_NTP=1 sh scripts/install.sh   (or install chrony)" ;;
  esac
fi
[ -s /var/lib/mara-key/state/password ] || echo "web page: http://<this box>:8090/ is look-only until you set a password:
  cd /opt/mara-key && sudo python3 -m marakey --set-password"
if systemctl is-active --quiet mara-key; then systemctl restart mara-key; echo "restarted mara-key"; 
else echo "installed. Start: systemctl start mara-key   On every boot: systemctl enable mara-key"; fi
