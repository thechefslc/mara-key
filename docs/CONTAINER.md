# Mara Key in a container

The same player as a bare-metal install (`scripts/install.sh`), packed with the exact ffmpeg it was tuned on (Debian
13's ffmpeg 7.1) and Mara Key's own default art (the island scenes and their holiday versions, system marquees, alert
cards, widget backgrounds). One image per arch: `linux/arm64` (Raspberry Pi 4/5, Orange Pi and other 64-bit ARM
boards) and `linux/amd64` (x86 mini PCs and old desktops). About 400 MB.

Use it if you'd rather not install anything on the box itself, or the box already runs Docker. On a box that only
drives the marquee, the bare-metal install is just as good and starts a few seconds sooner after power-on.

## What the box needs

- A screen the kernel shows as a framebuffer, `/dev/fb0`. Most boards and PCs have one as soon as a monitor is
  plugged in at boot (DRM "fbdev emulation"). Check: `ls /dev/fb0`.
- Docker with compose (`docker compose version`).
- Nothing else drawing on that screen: no desktop on that output (boot to a text console).

## Start it

```sh
mkdir mara-key && cd mara-key
mkdir config art state uploads pack
curl -LO https://raw.githubusercontent.com/thechefslc/mara-key/main/container/compose.yaml
# edit compose.yaml: your time zone (TZ), the framebuffer if it isn't /dev/fb0
docker compose up -d
```

Open `http://<the box>:8090`. On the first start a stock `config/config.toml` is written; change it there (or on
the page, Settings tab) and `docker compose restart`, or `docker kill -s HUP mara-key` to reload without a restart.

Set the page password (the page is read-only until you do):

```sh
docker exec -it -u mara-key mara-key python3 -m marakey --config /etc/mara-key/config.toml --set-password
```

## Folders

| Host folder | In the container | What |
|---|---|---|
| `config/` | `/etc/mara-key` | `config.toml` |
| `art/` | `/var/lib/mara-key/art` | your own art: `scenes/`, `alerts/`, `<system>/<rom>.png`, ... (docs/CONFIG.md) |
| `state/` | `/var/lib/mara-key/state` | what the page saves: settings, password, overlay picks |
| `uploads/` | `/var/lib/mara-key/uploads` | art uploaded from the page |
| `pack/` | `/var/lib/mara-key/pack` | marquee packs named by rom or game title, read in place (docs/CONFIG.md "Marquee pack"); imports from a download link (the page) go into `pack/imported/` only; mount it `:ro` and imports are off |

The player runs as user and group **8090** inside the container (not root); `state/` and `uploads/` are handed to
it on every start (mount `uploads/` read-only and its art still shows, only page uploads fail). Put art in `art/` owned by anyone, as long as it is readable. Any host folder can be mounted in
place of `./art`, `./uploads` or `./pack` (a USB disk, a NAS share): change the left side of that volume line.

The default art lives inside the image (`/var/lib/mara-key/default-art`) and comes with every image update; your own
art with the same name wins.

## Screen details

- **Pixel format:** read from the framebuffer itself (BGRA on most boards and PCs, RGBA on some, RGB565 on 16-bit
  setups), the log says which: `framebuffer /dev/fb0: 32 bits, pixel format bgra`.
- **Which part of the screen:** `[panel]` in config.toml (`width`, `height`, `x`, `y`): a 1920x360 bar is drawn at the
  top-left of a 1920x1080 framebuffer by default.
- **A small blinking block on the picture** is the host's text console cursor. Switch it off on the host: add
  `vt.global_cursor_default=0` to the kernel command line (Debian: `GRUB_CMDLINE_LINUX` in `/etc/default/grub`, then
  `sudo update-grub`; Raspberry Pi: the end of the line in `/boot/firmware/cmdline.txt`) and reboot.
- **Another framebuffer** (`/dev/fb1`): change both `devices:` in compose.yaml and `panel.device` in config.toml.
- The framebuffer's group on the host doesn't matter: the container joins whatever group owns it.

## Good to know

- **Time:** the clock, dates and holidays use `TZ` from compose.yaml (or `time.zone` in config.toml). The host keeps
  the clock right (NTP); Mara Key only reads it, and hides clocks until the host says it's synced.
- **Stop:** `docker compose stop` gives the player 15 s to finish (it stops its ffmpegs itself).
- **Health:** the image has a health check (`GET /v1/status`); `docker ps` shows `healthy`.
- **Logs:** `docker logs -f mara-key`, or the page's Log tab.
- **The stock player's port:** for hooks that still call port 8080, set `compat.port = 8080` in config.toml and add
  `"8080:8080"` to `ports:`.
- **Batocera kit from the page** (Settings -> Setup) copies the kit over SSH; the image includes the SSH client.
- Not in the container on purpose: powering the box off, the boot splash, system monitoring. Those stay the host's.

## Building the image yourself

```sh
sh scripts/build-image.sh                                   # this box's arch, into this box's docker (mara-key:dev)
sh scripts/build-image.sh --platform linux/amd64,linux/arm64 --tag ghcr.io/<you>/mara-key:test --push
```

Another arch than the box's needs QEMU binfmt once: `docker run --privileged --rm tonistiigi/binfmt --install arm64`.
The default art comes from the release (or `ART_DIR=<folder with SHA256SUMS + the zip or the files>`).
