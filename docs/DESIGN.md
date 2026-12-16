# Mara Key: design

Goes with [API.md](API.md) and [CONFIG.md](CONFIG.md). Facts about the stock software: [pixelcade-notes.md](pixelcade-notes.md).

## What it is

One small service on the marquee box. It owns the screen. It shows an **idle scene** (a looping video or a still),
switches to a **game's marquee** when the cabinet says so, draws **overlays** (clock first) on top of anything, and takes
**cues** from the cabinet so both screens can tell one story. Everything is driven over a small HTTP API on the LAN.

What it fixes over the stock player:

| Stock player | Mara Key |
|---|---|
| plays a video once, then holds the last frame | loops a scene for as long as it is up |
| a picture can't replace a playing video (needs a 1 s fade-in video per game as a workaround) | any picture or video can replace anything, any time |
| no custom overlays (21 fixed clock faces, fixed effect list) | own text overlays: clock, any text, later scores |
| doesn't restart the idle loop after a boot | starts the idle scene on boot by itself |
| runs as root, phones home | runs as its own user, no network calls at all |
| hook has to debounce scrolling itself | the service debounces "selected" events |

## Non-goals (v1)

- No art shipped (users bring their own, for example arcade marquee sets from archive.org).
- No upload API: art goes in with `scp`/`rsync`. The web page (WEB.md) shows status, a live view, scenes and tests;
  art files on the page come later.
- No built-in widgets (weather, news, games). No LED-matrix Pixelcade models: LCD/HDMI panels only.
- Not a full clone of the stock API: only the routes hooks call get a compatibility layer (see Decisions); no stock widgets, settings or upload routes.

## The box it targets first

AtGames BitLCD in HDMI mode on an Orange Pi Zero3 (H618, 4 x A53, 4 GB), Armbian / Ubuntu 24.04, ffmpeg 6.1, 1920x360 panel fed by
1920x1080 HDMI of which **only the top 360 rows show**. Any Linux box with `/dev/fb0` and ffmpeg should work the same,
so a plain HDMI marquee on a Raspberry Pi or mini PC is fine too.

Proven on the device: `ffmpeg -re -stream_loop -1 -i X.mp4 -filter_script:v clock.filter -pix_fmt bgra
-f fbdev /dev/fb0` plays at the top of the panel with a live clock, ~75 % of ONE core at 30 fps (decode alone 164 fps).

## Shape

```
  cabinet hooks, scripts, HA                 mara-keyd (one process, Python 3 stdlib)
  ─────────────────────────                  ──────────────────────────────────────────────────
  curl POST /v1/game/select ──┐              ┌ API (ThreadingHTTPServer) ┐
  curl POST /v1/cue        ───┼── HTTP ───▶ │  validate, queue events   │
  curl POST /v1/alert      ───┘              └────────────┬──────────────┘
                                                          ▼
                                             ┌ Director (one thread, owns state) ┐
                                             │ layers: alert > cue > game > idle  │
                                             │ select debounce, timers, holds     │
                                             └────────────┬───────────────────────┘
                                                 "show this" (a Shot)
                                                          ▼
           art folder ◀── Library lookup ──  ┌ Renderer ─────────────────────────┐
           overlay text ── /run/mara-key/ ──▶│ builds ONE ffmpeg command, starts │──▶ /dev/fb0 ──▶ panel
                                             │ it, watches it, restarts on crash │
                                             └───────────────────────────────────┘
```

### Pieces

1. **API**: parses requests, turns them into events on a queue, answers right away (`202`). Never touches ffmpeg.
2. **Director**: the only thing that decides what is on screen. Single thread reading the event queue, so no locking
   games. Holds the layer stack and timers. Output: a **Shot** = (art file, kind still|video, loop, overlays, fit).
3. **Library**: finds the art file for a scene name or a (system, rom) pair. Plain filesystem lookups, no database,
   no index to go stale (rules in [CONFIG.md](CONFIG.md#art-folder)).
4. **Renderer**: turns a Shot into one ffmpeg command line and runs it. One ffmpeg at a time.
5. **Overlay files**: dynamic text lives in small files under `/run/mara-key/`; ffmpeg's `drawtext` re-reads them
   (`textfile=...:reload=1`), so changing overlay *text* never restarts ffmpeg. Only changing the overlay *layout* does.

## Layers (who wins the screen)

Highest active layer is shown. Each layer has at most one Shot.

| Layer | Set by | Ends when |
|---|---|---|
| **alert** | `POST /v1/alert` (shutdown screen, "back in 5") | its `hold` runs out, or `DELETE /v1/alert` |
| **cue** | `POST /v1/cue` (sync with the cabinet) | the cue's scene ends, or `DELETE /v1/cue` |
| **game** | `game/select`, `game/start` | `POST /v1/idle`; `game/stop` only if config `game.on_stop = "idle"` |
| **idle** | config `idle.scene`, `POST /v1/scene` | never (always there) |

- `game/select` is debounced (`game.select_delay_ms`, default 400): newest wins, scrolling past 30 games = one switch.
  `game/start` and everything else act at once and cancel a pending select.
- `game/stop` default is **keep** (after quitting, the frontend's list is still on that game).
- Lookup misses fall back down the chain in [CONFIG.md](CONFIG.md#lookup-order); a total miss = the idle scene, never
  a black screen and never an error card on a live cabinet. Misses are logged and counted (`/metrics`).

## Renderer

Measured on our Orange Pi (H618, Ubuntu's ffmpeg 6.1): **starting ffmpeg costs ~320 ms before it does any work**
(214 shared libraries; 2.1 s with a cold SD-card cache). Starting a fresh ffmpeg per switch made every switch 0.4-0.9 s.
So the renderer keeps **standbys**: ffmpegs that are already loaded and wait on a FIFO for a one-line concat playlist
naming the file. Feeding one = the file is on screen in ~0.1 s (still) or ~0.3 s (video).

Each shot has a **mode**, and each (mode, overlay set) is a **profile** with its own standby:

| Mode | When | ffmpeg | First frame (fed standby) | CPU (one core) |
|---|---|---|---|---|
| `still-once` | still, no overlays (typical game marquee) | decode, draw one frame, exit; the picture stays in the framebuffer | ~0.1 s | 0 % after |
| `still-tick` | still + overlays (clock) | scale once, `loop` the frame at `output.still_fps` (4) in `realtime`, drawtext | ~0.35 s | ~7 % |
| `video-loop` | idle scene, cue, looping game video | `-re -stream_loop -1`, capped at `output.max_fps` | ~0.3 s | ~100 % for a busy 1920x360 30 fps scene (decode + colour convert; filters add ~nothing) |
| `video-once` | video played once | `-re`, last frame stays | ~0.3 s | same while playing |
| `card` | fallback | `color` source + text, 1 fps, no files | cold | ~0 % |

```
standby:  ffmpeg -nostdin [-re -stream_loop -1] -f concat -safe 0 -i /run/mara-key/standby-N.ffconcat \
            -filter_script:v standby-N.graph -an [-frames:v 1 | -fpsmax 30] -pix_fmt bgra -f fbdev /dev/fb0
feed:     ffconcat version 1.0 / file '/var/lib/mara-key/art/fbneo/tempest.jpg'     (written into the FIFO)
graph:    scale+crop|pad to the panel, setsar, [loop,setpts,realtime for still-tick], drawtext per overlay, format=bgra
```

Rules:
- **Frame rate follows need.** ffmpeg holds one frame back before it draws, so a still with a clock at 1 fps would
  take 1 s to appear: 4 fps (`still_fps`) = ~0.35 s for ~7 % CPU. Stills without overlays cost nothing after the first frame.
- **Switching (default `kill-first`):** the old ffmpeg is killed first; its last frame stays on
  screen until the new one draws (~0.3 s for a video, ~0.1 s for a still), never black. Recording the screen at 30 fps
  during a video -> video switch with the old `overlap` default showed 7 new frames, 2 OLD frames, then new:
  both draw while they overlap, a visible flap. `switch = "overlap"` keeps the old way for video -> video (the new one
  fed first, the old stopped `overlap_ms` later). Stills never overlap: if either side is a STILL, the old one is killed first (SIGKILL: SIGTERM took 316-416 ms) and its last frame
  stays on screen until the new one draws: two live writers take turns on the screen (seen as flapping between two
  ticking stills that both had a score line). `output.switch = "kill-first"` forces that always.
- **Replacing standbys:** after a switch, the used standby is replaced 1 s later (not at once: its loading would compete
  with the first frames). At most 4 standbys (~41 MB each, 0 % CPU while waiting); the oldest goes first. Config reload
  throws them all away. The daemon warms the idle profile and the game-still profile at start.
- **Crash handling:** ffmpeg exits when it shouldn't -> restart with backoff (1 s, 2 s, 5 s). 3 fails on the same shot ->
  the idle scene; idle fails too -> the built-in card (`fallback.color` + `fallback.text`, idle overlays kept). A dead
  standby is dropped and replaced on demand. Tested: `kill -9` of the playing ffmpeg = back in ~1 s; a corrupt
  scene file = card after ~3 s.
- **File names** reach ffmpeg only inside the concat playlist, quoted (`'` -> `'\''`), newlines refused; overlay text
  only via `textfile` with `expansion=none`. Clock = drawtext `%{localtime}` built from a plain strftime format.
- **Panel geometry** from config (`panel.width`, `panel.height`, `panel.x`, `panel.y` -> fbdev `xoffset`/`yoffset`).
  An AtGames BitLCD in HDMI mode: 1920x360 at 0,0 of a 1920x1080 framebuffer (`/dev/fb0`, 32 bpp, stride 7680).
- **ffmpeg 7+** renamed `-filter_script:v` to `-/filter:v`; the renderer checks `ffmpeg -version` once at start.
- **Screenshot:** `GET /v1/screenshot.jpg` grabs the panel area of `/dev/fb0` (ffmpeg `-f fbdev -i /dev/fb0`, crop,
  one frame). Works for Mara Key's own output (the stock player's video was invisible to such grabs).
- Fades between shots = later (needs both inputs in one graph).

## Process, boot, files

| What | Where |
|---|---|
| program | `/opt/mara-key/` (Python package + `mara-keyd` entry), no pip dependencies |
| config | `/etc/mara-key/config.toml` (TOML, read by stdlib `tomllib`) |
| art | `/var/lib/mara-key/art/` (configurable; can point at an existing art folder) |
| runtime | `/run/mara-key/` (overlay text, ffmpeg graph, pid) |
| log | journald (`journalctl -u mara-key`) |
| unit | `mara-key.service`: `User=mara-key`, `SupplementaryGroups=video`, `Restart=on-failure` |

- **Not root.** The `video` group can write `/dev/fb0`. Sandboxing on the unit (`ProtectSystem=strict`,
  `ReadWritePaths=/run/mara-key`, `PrivateTmp`, `NoNewPrivileges`). The art folder is read-only to the service;
  it writes only its state folder and the page's upload folder (`art.uploads`, added by install.sh as a drop-in).
- **Boot:** `After=plymouth-quit.service`. Measured on our Orange Pi: Plymouth quits at ~24.5 s, Mara Key's first frame ~4 s later
  (cold SD cache: Python ~1.1 s, ffmpeg's first load ~2.1 s). `install.sh` precompiles the Python files (the service
  user can't write `/opt`). The scene comes up on boot with no hook from the cabinet.
- **Shutdown:** on SIGTERM, if config `shutdown.scene` is set, draw it (one frame) and exit: whatever powers the box off
  next leaves that picture up.
- **No network calls.** The service listens; it never calls out. (Good for a decloud-ed box and for trust.)

## Overlays

An overlay = a text block on top of any Shot.

```toml
[[overlay]]
id = "clock"
clock = "%H:%M"                    # live clock (strftime); or text = "..." fixed; or file = true -> PUT /v1/overlay/<id>
font = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
size = 48
color = "#F2C14E"
x = "w-tw-24"                      # drawtext expressions
y = "24"
shadow = "#000000@0.6"
on = ["idle", "cue"]               # layers it shows on; game marquees stay clean unless listed
```

- Text-only overlays from the API (`PUT /v1/overlay/<id>`) change without a restart (file + `reload`).
- Adding, removing or moving an overlay = new graph = ffmpeg restart, done as an overlap switch (no black).
- Clock-style text Mara Key works out itself: a `clock` file holds `%{localtime:...}` (ffmpeg ticks it); a
  `countdown` file is written by Mara Key once a second, ~20 ms after the wall-clock second turns, so both change
  together. Time zone = `TZ` for the service and every ffmpeg. NTP stays the box's job; Mara Key only reads the
  kernel's sync flag (adjtimex, no privilege) and blanks clocks + countdowns until it is set (CONFIG.md "Time").
- Later: picture overlays (badges, a crew sprite walking across) through `movie=`/`overlay`. Not in v1.

### Selectable overlays

Every overlay can be switched on or off live, one at a time or as a **preset** (a named set, e.g. `clean`,
`clock`, `clock+weather`).

- `POST /v1/overlay/<id>/hide` / `show`, `POST /v1/overlays/preset?name=clock+weather` ([API.md](API.md#overlays)).
- Every overlay draws from its own file in the runtime dir (`overlay-<id>.txt`, drawtext `textfile` + `reload=1` =
  re-read each frame). Switched off, stale or empty = blank file = nothing drawn. A clock's file holds the drawtext
  clock expression `%{localtime:%H\:%M}` (expansion on for clocks only; fixed and fed text keep `expansion=none`), so
  it ticks by itself and can still be blanked. Built in `marakey/overlays.py` (`OverlayState`).
- **Videos:** every overlay allowed on the layer is in the graph, so show/hide/preset never restart a playing video
  (measured on our Orange Pi: same ffmpeg pid, 0 switches; CPU 110 % vs 107 % before, i.e. noise).
- **Stills:** only the switched-on overlays are in the graph, so a still with nothing on stays a draw-once picture at
  0 % CPU. Switching changes its graph = an overlap switch, invisible on a still (same picture).
- What's shown = overlay is in the active preset (or shown by hand) AND its `on` list includes the current layer.
  Example: weather on the idle scene, nothing on game marquees except the high-score line.
- The active preset, hand show/hide and fed text (with its time) survive a restart (`state.file`, default
  `/var/lib/mara-key/state/state.json`; systemd `StateDirectory=mara-key/state`, owned by the service user only),
  so a reboot doesn't undo your pick. Choosing a preset clears hand picks: a preset means exactly its overlays.
- When the game changes, game-scoped fed text (`scope = "game"`, the high score) is cleared.

### Overlay positions

- **Shortcuts:** `pos = "top-left" | "top" | "top-right" | "left" | "center" | "right" | "bottom-left" | "bottom" |
  "bottom-right"` plus `margin` (px, default 24) turn into the drawtext formulas (`top-right` = `x = "w-tw-24"`,
  `y = "24"`). `x`/`y` stay for anything custom; giving both `pos` and `x`/`y` on one overlay is a config error.
- **Per preset:** a preset can override where (and how big) an overlay is, so one layout doesn't have to suit every
  combination. The list form stays valid; the table form adds `place`:

  ```toml
  [presets]
  clock = ["clock", "hiscore"]          # list form: which overlays are on

  [presets.clock-weather]               # table form: on + per-overlay overrides
  on = ["clock", "weather", "hiscore"]
  place.clock = { pos = "top-left" }    # weather takes top-right
  ```
- Moving = a new ffmpeg graph, so a preset switch that moves something goes through the normal overlap switch (the
  new graph starts, the old one stops ~0.35 s later: no black, at most a tiny jump). Show/hide only = no new graph.
  Checked: ffmpeg 6.1 has the `zmq` filter (could move text live), but talking ZMQ from Python needs
  pyzmq (not stdlib), so v1 keeps the overlap switch. Measured: a moving preset = 1 switch, no black frame; a playing
  video restarts from its start (the "tiny jump").
- Placement is checked against the panel at load: an overlay that would land fully off-screen is logged as a warning.

### Fed overlays: data comes from outside (weather, high scores)

Mara Key fetches nothing by default (no outbound calls, see Security); the one exception is the built-in weather
source (docs/weather.md), off until the user turns it on. Otherwise a **feeder** somewhere else pushes text into a
file-fed overlay with `PUT /v1/overlay/<id>`. Any system can be a feeder: Home Assistant, the cabinet, a cron job.

- **Staleness:** a fed overlay can set `max_age` (seconds). No update in that time = it hides itself, so a dead feeder
  never leaves yesterday's weather up. `GET /v1/overlays` shows the age of each.
- **Icons without pictures:** the feeder sends `{"icon": "snowy", "text": "-3°"}`; the overlay's
  `icons` table maps the name to a symbol that is drawn before the text **in the same font and the same drawtext**
  (DejaVu Sans has ☀ ☁ ☂ ❄ ⚡ ☾ ≋). The first idea, a second icon font in its own drawtext, can't line up with
  right-aligned text (ffmpeg's `tw` is per drawtext), so it was dropped; no font download, no extra CPU.
- **ffmpeg 6.x bug:** drawtext drops as many characters from the END of file text as it has extra UTF-8 bytes
  ("❄ -3° snow" showed "❄ -3° s"). Mara Key pads such text with that many spaces when ffmpeg is 6.x (they are the
  ones dropped, and don't count in `tw`); 8.0 is fine.
- **Per-game text:** a fed overlay can be tied to the game layer (`scope = "game"`): its text is cleared when the game
  changes, so a high score never shows on the wrong game. The feeder sends `system` + `rom` with the text; it is kept
  if that game is on screen, is the pending select, or is the last game the API was asked for (the hook sends the
  score right after the select, possibly before the director has handled it); anything else is dropped. A score for
  the game being scrolled to waits aside and is only drawn once that game is on screen, so the switch is ONE redraw
  (otherwise the old picture flickers, redrawn with the new score first). No score = the feeder sends
  nothing; the game change drops the old line.

**Weather:** a feeder pushes `PUT /v1/overlay/weather {"icon": "<condition>", "text": "-3° snow"}` every 15 min and
on change. [weather.md](weather.md) has a Home Assistant automation and a short cron + open-meteo script for people
without HA. An optional built-in fetcher stays a "later" idea, off by default, if people ask for it.

**High scores:** the hard part is reading scores, not showing them, and it all happens on the cabinet:
- Arcade (FBNeo/MAME): the emulators can save high-score tables (`.hi` files / NVRAM) when the hiscore option is on.
  Those are raw game memory: each game needs its own decode rule. **As built:** the rules are hi2txt-xml's per-game
  XML (GPL-2.0, not "or later", so NOT bundled in this GPL-3.0 repo: the user downloads them); `feeders/hiscore/` is
  our own reader of that format. It refuses anything it doesn't fully understand (unknown attribute, file size that
  fits no structure, table not starting at rank 1), so the answer is the right score or no line.
- Consoles: usually no saved table. RetroAchievements leaderboards are the closest; skip for now.
- Flow: cabinet `gameStop` hook -> read + decode that game's file -> `PUT /v1/overlay/hiscore {"system":..., "rom":...,
  "text": "TOP  AAA  1,204,330"}`; also on `gameStart`/select so the score shows while you pick the game.
- Start with a handful of popular games, grow per game. Unknown game = no line, never a wrong one.
- Where the decoder lives: a small separate script (`feeders/hiscore/`), not inside the player.

## Widgets

A widget is a named screen: a background + overlays, defined in config (or on the page), no art file needed
(CONFIG.md "Widgets"). Clean room as everything here: the stock player's widgets are fixed code inside its binary;
ours are things you build and change.

- **No new render mode.** A colour or fade background is drawn once into a PNG in the runtime folder (stdlib
  zlib, ~10 ms for 1920x360; the file name is a hash of the look, so it's never redrawn), and the widget becomes an
  ordinary still or video Shot: standbys, kill-first switching, draw-once-when-nothing-ticks all just work.
  Measured on the H618: a fade + big clock + weather = ~17 % of one core (a full-screen 30 fps video scene is ~100 %).
- **Overlays on a widget ignore presets.** Each overlay has a second text file (`overlay-<id>.w.txt`) that holds
  its text whatever the preset/hand switch says; widget shots read those, with the widget's own placement and look.
  So "big clock" shows its clock even when the preset is `clean`, and turning the clock off on game marquees
  doesn't empty the clock widget.
- **Jukebox:** a list of scenes, played by the director: each video once (the renderer reports it done), each
  picture for `still_s`, then the next; shuffle makes a new order each round. One file = it simply loops.
- **Rotation** (idle layer only): items with seconds; the clock runs only while idle is on screen (paused under a
  game/alert/cue, resumed with the time left). Covered and uncovered = the same item comes back, so a quick game
  doesn't skip the clock you were waiting for.
- **Items + designs:** a widget can carry its own overlays (`items`, ids `<widget>~<n>`, which no config overlay can
  have), so the page builds anything without touching config.toml. The ready-made designs (marakey/designs.py) are
  just widget tables; *Use* copies one. Forecast text is built in Python each second from the weather source's
  forecast (rolls over hours and days by itself) and drawn by plain drawtext; a forecast column is three items (label,
  symbol bigger, value), because one drawtext has one size. 36 items (next 12 hours) = ~12 % of one core on the H618.
- Where it runs: as idle, in the rotation, as a cue (any `then`/`loop`), as an unsaved preview (cue layer).
  Pixelcade's widget URLs stay `501`: our hooks never called them (checked).

## Cues (sync with the cabinet)

The big idea: the bar screensaver on the cabinet and the outside of Mara Key show the **same evening**, and story beats
cross screens. The core stays generic: a cue is just "play scene X now (or at time T)".

```
POST /v1/cue  {"scene": "outside-room-3", "start_at": 1765500000.250, "then": "idle"}
```

- `scene` = a scene name in the art folder (`scenes/outside-room-3.mp4`). What it *means* is the cabinet's business.
- `start_at` (optional, Unix time): both boxes keep time from the same NTP source, so the cabinet can say "start at
  T+1 s" and both screens start together. v1 simply waits until `start_at`, then switches; good to ~100-300 ms.
  Frame-exact sync is not a goal.
- `then` = what happens when a non-looping cue scene ends: `idle` (default) or `hold` (keep the last frame).
- Story beats ("crew member walks into the hut, turns up in the bar") = the cabinet sends cues at the right moments.
  Mara Key does not need a timeline engine for that. If cues get chatty later, a scene can carry a small timeline file.

**The cabinet side is the hard part**, not Mara Key: ES's random-video screensaver doesn't say which video it plays.
One way that works: the cabinet doesn't pick, it LOOKS. ES opens the video file it plays, so a small service on the cabinet
watches the screensaver folder with inotify, confirms the file is open in ES's own process (`/proc/<pid>/fd`), and
sends the cue; when ES closes it and holds no other, the screensaver is over and the cue is dropped. Works with any
frontend that plays files from a folder, no frontend changes. That service is cabinet-specific and not part of
this repo; the cue API above is all Mara Key needs.

## Security

- LAN appliance. Default bind `0.0.0.0:8090`, no auth, same as the stock player. Config can set `api.bind` to one
  address and `api.token`; with a token every change needs `Authorization: Bearer <token>`.
- The web page (WEB.md) is open for looking; its changes need a password (scrypt hash, session cookie, CSRF header).
  Its saved changes go to a separate settings file under the state folder: config.toml is never rewritten.
- The API picks from what's already in the art folder: names are checked against the folder (no `..`, no
  absolute paths, no URLs). It can't run commands or read files. Uploads (logged in or token only) go into the
  upload folder alone, as plain names, size-capped, and must decode in ffmpeg before they're kept.
- ffmpeg gets file paths from the Library only, never raw strings from a request. Overlay text from the API is written
  to a file and read with `textfile=`, so drawtext's own `%{...}` / `:` escaping can't be abused (`expansion=none` on
  API-fed overlays).

## Decisions

1. **Language: Python 3, standard library only** (no pip installs). On the box already, no build step, easy for other
   hobbyists to read and change. ffmpeg does the heavy lifting, so speed doesn't decide it. A Go rewrite stays
   possible later since the API is the contract.
2. **Port: 8090** for the native API, so it can run beside the stock player (8080) while you try it.
3. **Pixelcade URLs: yes, supported**. A small **compatibility layer** maps the
   stock routes that hooks call onto our own actions, so existing Pixelcade hooks (Batocera, RetroBat, scripts) work
   unchanged. Details: [API.md](API.md#pixelcade-compatible-routes). It is an interface only (URL paths in, our own
   behaviour out): no stock code, so clean room holds. New hooks should use `/v1` (debounce, alerts, cues).
4. **Art layout: accept both** `art/<system>/<rom>.*` and the flat `art/<system>-<rom>.*` (Pixelcade-style uploads
   are flat; archive.org sets are folders). Lookup order: [CONFIG.md](CONFIG.md#lookup-order).
