# What the stock Pixelcade LCD player does (clean-room notes)

Behaviour only, seen from outside: HTTP calls, logs, what the screen does, files on disk. **No code, binaries or art
copied, and none goes in this repo.** Written from watching Pixelcade's software
(7.8.4) on our own Orange Pi Zero 3 + BitLCD.
✔ = seen on the device.

## Process and boot

- ✔ One Go binary (`pixlcd`, go1.24) run as **root** by a systemd service; Java 21 for extras. Writes `/dev/fb0` itself.
- ✔ Boot: U-Boot (no picture on the H618) -> Plymouth (DRM) -> the player takes over. Only the top 360 rows of a
  1920x1080 HDMI picture are on the panel.
- ✔ A boot helper reboots the box if `/etc/hosts` doesn't contain the factory `pixelcadedx-` name (rename trap).
- ✔ After a boot it shows the idle **picture** but does **not** restart its slideshow (Attract Mode).
- ✔ The boot helper is a oneshot unit that only does the hostname check (and the reboot trap). It is independent of
  the player: keep the `/etc/hosts` alias, leave the unit alone.
- ✔ Nothing restarts the stock player once stopped cleanly: its unit is `Restart=on-failure`, and the Wi-Fi
  watchdog timer (every 30 s) only touches Wi-Fi/avahi. `systemctl stop|disable` holds.

## Screen behaviour

- ✔ A video plays **once**, then the last frame holds. A one-item slideshow is the only way to loop it.
- ✔ A **picture cannot replace a playing video**: it logs "Displaying JPG" but the video plays to the end. A video does
  cut a video off. Hence the 1 s fade-in-video-per-game workaround.
- ✔ `?novideo` on a stream call swaps pictures instantly.
- ✔ At startup it indexes the video folder; deleted videos are still tried first until a restart.
- ✔ Widgets (21 clock faces, weather, Galaga, Tron, ...) are code inside the binary, no art files. The overlay effects
  route takes a fixed effect list; an unknown name blanks the screen. No custom text.

## API shape (what hooks call)

- ✔ `GET /arcade/stream/<system>/<rom>` (+ `?novideo`): show a game's marquee. `default/<name>` = system marquee.
- ✔ `GET /slideshow/start?includeVideos=yes`, `/slideshow/stop`, `/slideshow/status` (`"running":true`),
  `POST /slideshow/items`.
- ✔ `GET /settings?key=K&value=V` (set), `?key=getSettings` (read all, contains keys: never print).
- ✔ `/v2/info`, `/v2/theme`, `/v2/artwork/delete?filename=...&storage=internal` (also drops the matching .jpg),
  batch upload with `systems=` / `types=`.
- ✔ `/<widget>/status|start|stop`. No auth on any of it.

## Art lookup

- ✔ Looks for `<system>-<rom>.<ext>` (flat names). Upload folder (`/media/pixelcade/lcdmarquees/`) wins over the stock
  pack (`/home/pi/pixelcade/lcdmarquees/`, ~72k files; `fbneo-*` are links to `mame-*`).
- ✔ Console names stored lowercase still match (`nes-duck hunt (world).jpg`).
- ✔ Game info from `gamemetadata.csv`: `rom,"Title%year%maker%genre%rating"`.

## Game launch signal

- ✔ Its own frontend hooks call the stream route; its log shows `[GAMELAUNCH]` and `[SYSTEM] Displaying JPG: ...`.
- Mara Key never reads that log: hooks call its API instead.

## Network

- ✔ Phones home: analytics events, a licence service, update/art checks, connectivity checks.
  Mara Key makes no outbound calls at all.

## What Mara Key takes from this (ideas, not code)

- Flat `<system>-<rom>` names as a second accepted layout (art people already have).
- Case-insensitive matching.
- Pictures and videos from one folder tree, video wins.
- Fix list: loop videos, pictures over video, start on boot, own overlays, no root, no phoning home.
