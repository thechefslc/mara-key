# Mara Key: config and art folder

## Config file

`/etc/mara-key/config.toml`. Every key has a default; an empty file works on a 1920x360 panel at `/dev/fb0`.
Unknown keys = startup error with the key named (typos shouldn't fail silently).

```toml
[api]
bind = "0.0.0.0"
port = 8090
token = ""                 # set = Bearer token required on actions (see below)

[panel]
device = "/dev/fb0"
width = 1920               # the part of the framebuffer the panel shows
height = 360
x = 0
y = 0

[output]
max_fps = 30
fit = "fill"               # fill (crop to cover) | fit (letterbox) | stretch
still_fps = 4              # stills with overlays: ffmpeg holds a frame back, so first frame ~1/still_fps s
switch = "kill-first"      # kill-first: old stopped first, its last frame holds ~0.3 s | overlap: video -> video only,
                           # new first + old stopped overlap_ms later (no freeze, but both draw = a short flap)
overlap_ms = 350

[art]
root = "/var/lib/mara-key/art"
extensions = ["mp4", "webm", "mkv", "png", "jpg", "jpeg", "gif"]   # first hit wins, in this order (video before still)

[idle]
scene = "default"          # scenes/<name>.*

[fallback]                 # built-in card when nothing else can be shown
color = "#2B1B3D"
text = "Mara Key"

[game]
select_delay_ms = 400
on_stop = "keep"           # keep | idle
system_select = true       # the cabinet's menu on a system: show that system (its _default, else a name card); false = idle
system_default = true      # use <system>/_default.* when a game has no art
video_loop = true          # game videos loop; false = play once, hold last frame
media = "video"            # video = a game's video when it has one; still = pictures only (less CPU; a game with
                           # only a video shows one frame of it, made once); packs: picture or video of the same name

[game.aliases]             # system name the cabinet sends -> other folders to try, in order
fbneo = ["mame", "arcade"]
mame = ["arcade"]

[compat]                   # Pixelcade-compatible routes (API.md)
enabled = true
port = 0                   # 0 = native port only; 8080 once the stock player is off, for hooks that hard-code it

[state]
file = "/var/lib/mara-key/state/state.json"   # preset + hand show/hide + fed text, kept over a reboot

[web]                      # the web page on the API port (WEB.md)
enabled = true
settings = "/var/lib/mara-key/state/settings.toml"   # the page's changes, read on top of this file
password_file = "/var/lib/mara-key/state/password"   # scrypt hash: python3 -m marakey --set-password
session_hours = 12
# the page's overlay editor writes [overlays.<id>] tables to the settings file only (WEB.md); the Time card writes [time]

[shutdown]
scene = ""                 # alert name drawn on SIGTERM (the example config: "shutdown"); empty = leave the screen as is

[[overlay]]
id = "clock"
clock = "%H:%M"            # strftime format; or text = "fixed text"; or file = true (API-fed)
font = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
size = 44
color = "#FFFFFF"
x = "w-tw-24"
y = "20"
shadow = "#000000@0.6"
on = ["idle", "cue"]

[[overlay]]
id = "note"
file = true                # text from PUT /v1/overlay/note
font = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
size = 32
color = "#FFFFFF"
x = "24"
y = "h-th-20"
on = ["idle", "game"]

[[overlay]]                # fed from outside, e.g. Home Assistant (docs/weather.md)
id = "weather"
file = true
max_age = 3600             # no update for 1 h -> hides itself
font = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
size = 40
color = "#FFFFFF"
pos = "bottom-right"
on = ["idle", "cue"]
[overlay.icons]            # icon name the feeder sends -> symbol drawn before the text, in the SAME font
sunny = "☀"                # names = Home Assistant weather states (the example config has all 15)
cloudy = "☁"
rainy = "☂"
snowy = "❄"
clear-night = "☾"

[[overlay]]                # fed by the cabinet's high-score reader (feeders/hiscore)
id = "hiscore"
file = true
scope = "game"             # cleared when the game changes; text must name system + rom
size = 30
color = "#F3EAD3"
box = "#1B0F2E@0.75"       # readable on any marquee art
pos = "bottom-right"
margin = 14
on = ["game"]              # a still with no score text stays a plain picture (0% CPU)

[presets]                  # name -> overlays that are on; first one is the default
clock-weather = ["clock", "weather", "hiscore", "note"]
clock = ["clock", "hiscore", "note"]
clean = []
```

**api.token:** empty (the default) = the cabinet's hooks need nothing: anything on your network may show a game, a
scene or an alert, set overlay text or start a countdown. Changing settings, art, imports and the cabinet install
always need the page's login (or the token). On a network you don't trust (shared, guests, an open Wi-Fi), set a token
and give it to your hooks: `TOKEN="..."` in the Batocera kit's `marquee.conf`; anything else sends
`Authorization: Bearer <token>`.

**Position:** `pos = "top-right"` (also `top-left`, `top`, `left`, `center`, `right`, `bottom-left`, `bottom`,
`bottom-right`) + `margin = 24` instead of `x`/`y`; use one or the other, not both. With a pixel `x` (a whole
number), `align` says which part of the text sits at `x`: `"left"` (default, the left edge: longer text grows to the
right), `"center"` (the middle: grows both ways, so `x = 960, align = "center"` stays centred on a 1920 px panel
whatever the text) or `"right"` (the right edge). A `pos` or an `x` formula already places the text; `align` changes
nothing there. A preset can move an overlay with
the table form ([DESIGN.md](DESIGN.md#overlay-positions)):

```toml
[presets.clock-weather]
on = ["clock", "weather", "hiscore", "note"]
place.clock = { pos = "top-left" }
```

**Where it shows:** an overlay's `on` lists the places it may appear: `idle` (the idle scene, widget or rotation),
`game` (a game's own marquee, or an alias's), `system` (a system's `_default` picture standing in for a game with no
marquee of its own), `cue` (scenes and widgets played on cue) and `alert`. The page's overlay editor changes it too
(**Shows on**, saved in the settings file). A game's high score on `game` but not `system`, for example, never sits on
a generic system picture.

A preset can also narrow WHERE an overlay shows with `layers.<id>` (only places in both the preset's list and the
overlay's `on` show), e.g. the clock on the idle scene but not on game marquees. Give the overlay every layer it may ever use, then one preset per
choice; picking a preset switches it for all games at once:

```toml
[[overlay]]
id = "clock"
on = ["idle", "cue", "game"]

[presets.clock-weather]                 # game marquees stay clean
on = ["clock", "weather", "hiscore"]
layers.clock = ["idle", "cue"]
layers.weather = ["idle", "cue"]

[presets]
clock-weather-games = ["clock", "weather", "hiscore"]   # same, plus clock + weather on every game marquee
```

`on` = where an overlay may appear (narrowed by the preset's `layers`); the preset (plus hand show/hide) =
whether it's switched on. Both have to say yes. Icon glyph codes above are examples: check them against the font file you install.

## Widgets

A widget is a named screen made from **a background + overlays**, with no art file needed. Use it as the idle
screen, in the idle **rotation**, as a cue, from the API (`POST /v1/widget`, `POST /v1/cue?widget=`) or from the page.

```toml
[widgets.big-clock]
color = "#2B1B3D"            # background: one colour ...
gradient = "#5B3A8C"         # ... fading to this one (optional)
direction = "horizontal"     # horizontal (left -> right) | vertical (top -> bottom)
overlays = ["clock", "weather"]
place.clock = { pos = "center", size = 160, color = "#F3EAD3" }
place.weather = { pos = "bottom-right" }

[widgets.harbour]
scene = "island-cay"         # a scene (picture or video) as the background
overlays = ["clock"]

[widgets.jukebox]
scenes = ["island-cay", "island-night", "island-sundown"]   # played one after another
shuffle = true               # a new order every round (never the same file twice in a row)
still_s = 10                 # a picture in the list stays this long
```

- **Background:** exactly one of `color` (+ `gradient`), `scene`, `scenes`. A colour/fade is drawn once into a PNG
  in the runtime folder, so a colour widget costs what a picture costs: nothing when nothing on it ticks, a few % of
  a core with a clock (4 fps, `output.still_fps`). One video in `scene`/`scenes` loops; a list plays each file once,
  then the next; missing scenes are skipped.
- **Overlays:** ids from `[[overlay]]`. The widget alone decides what is on it: presets and hand show/hide don't
  hide anything inside a widget (they still rule scenes and game marquees), and an overlay's `on` layers don't
  apply. `place.<id>` changes where it sits and how it looks *on this widget only*: `pos`, `margin`, `x`, `y`,
  `size`, `align`, `color`, `font`, `shadow`, `box`. Fed text (weather) shows when there is some, as everywhere.
  Game-scoped overlays (high score) can't go on a widget.
- Names: lower-case letters, digits, `-` and `_`. A widget saved on the page replaces a config.toml widget of the
  same name as a whole (delete it on the page and config.toml's comes back).

### A widget's own items

`items` = overlays that belong to the widget alone (no `[[overlay]]` needed): the same keys as `[[overlay]]` except
`id`, `on`, `file`, `scope`, `max_age` and `icons`; one of `text`, `clock`, `countdown`, `forecast`. Up to 40.

```toml
[widgets.three-days]
color = "#2B1B3D"
gradient = "#1F5E66"
items = [
  { forecast = "daily", entry = "{day}", start = 0, x = "w*0.1667-tw/2", y = "30", size = 58, color = "#D9AB45" },
  { forecast = "daily", entry = "{icon}", start = 0, x = "w*0.1667-tw/2", y = "(h-th)/2", size = 110 },
  { forecast = "daily", entry = "{hi}° / {lo}°", start = 0, x = "w*0.1667-tw/2", y = "h-th-30", size = 58 },
  # ... the same for start = 1 at w*0.5 and start = 2 at w*0.8333
]
```

**Ready-made designs:** the page's *New widget* opens a gallery (big clock, clock + date, 12-hour, with seconds, clock +
day; weather now, 3-day, 5-day, next 18 hours, next 12 hours; clock + weather, clock + 3 days; countdown to a day,
timer). *Use* copies one into
the editor as a new widget of yours; `design = "<name>"` remembers where it came from. `GET /v1/widgets/designs`
lists them (as widget tables you can paste into config.toml too).

**Countdowns in widgets:** every `countdown` item is a countdown of its own (as many as you like): it's listed on the
page's Time card and in `GET /v1/countdowns` as `<widget> (widget)` (id `<widget>~<n>`), with Start / Reset / Stop,
its end text and end alert, kept over a restart. To show a config.toml countdown full-screen instead (one countdown,
two places), tick that overlay on the widget (`overlays = ["timer"]` + `place.timer`).

### Forecast overlays

`forecast = "now" | "daily" | "hourly"` makes text from the built-in weather source ([weather.md](weather.md)
"Built-in"): no extra requests, the forecast comes in the same answer as the current weather. Without the built-in
source (provider off) a forecast overlay is empty. Works as a widget item and as a normal `[[overlay]]`.

| Key | Default | |
|---|---|---|
| `entry` | per kind | one entry's text; fields below |
| `start` | 0 | first entry. daily: 0 = today (the box's time zone), 1 = tomorrow; hourly: 0 = the next whole hour |
| `count` | 1 | how many entries (1..24) |
| `step` | 1 | hourly: hours between entries |
| `sep` | three spaces | between entries; `"\n"` = one under the other |
| `hour_format` | `%H:%M` | hourly: how `{time}` looks (strftime, e.g. `%-I %p`) |
| `text_align` | (left) | `left` / `center` / `right`: lines inside a block of several lines |

Fields: **now** `{temp} {icon} {cond} {hi} {lo} {unit}` (hi/lo = today's); **daily** `{day}` (Today, Tue, ...),
`{dayname}` (Tuesday), `{date}` (15), `{month}` (Dec), `{icon} {cond} {hi} {lo} {unit}`; **hourly** `{time} {icon}
{cond} {temp} {unit}`. `{icon}` = the symbol from the weather overlay's `icons` table (else a built-in one that
DejaVu Sans has); `{cond}` = a word (Sunny, Partly cloudy, Rain, Snow, ...). Temperatures in `weather.units`.
MET Norway: hourly steps for ~2.5 days, then 6-hourly (an hourly entry with no step at that hour ends the list); today's
high/low counts only the hours still to come. Open-Meteo: hourly for 7 days, full-day highs/lows.

### Idle: scene, widget or rotation

```toml
[idle]
scene = "island-cay"         # the plain idle scene
widget = ""                  # a widget instead (wins over scene)
rotation = [                 # take turns (wins over both); s = seconds, 5..86400
  { scene = "island-cay", s = 120 },
  { widget = "big-clock", s = 30 },
  { widget = "jukebox", s = 300 },
]
```

The rotation's clock runs only while the idle layer is on screen: a game, alert or cue pauses it, and it carries on
with the same item and the time it had left (at least 5 s). A jukebox in a rotation keeps its place between turns.
`POST /v1/scene` or `POST /v1/widget` takes the idle layer by hand until a reload or restart (or `POST /v1/rotation`).
If a widget has nothing it can show (its scenes are gone), the idle scene shows, then the fallback card.
Turns that can't show are **skipped**: a missing scene, an unknown widget, a widget whose background scene is
missing, or a weather widget (forecast items) while `[weather]` is off. The stock config (config.example.toml)
rotates the four island scenes with the three island widgets (`island-clock`, `island-night-weather`,
`island-chart-forecast`): without the weather on, the two weather ones are skipped.

## Weather

Built-in weather (`[weather]`, off by default, config.toml only): see [weather.md](weather.md) "Built-in".

## Holidays

```toml
[holidays]
on = true                  # false = the plain scenes all year
skip = ["easter"]          # holidays to leave out (newyear valentines stpatricks easter july4 halloween thanksgiving christmas)
[holidays.dates]           # move one (the box's local date, MM-DD..MM-DD, may wrap past New Year)
christmas = "12-10..12-26"
[holidays.custom.game-day] # your own (id: lowercase letters, digits, -; 50 at most)
title = "Game day"
dates = "03-04..03-04"
```

**Your own holidays** work like the built-in ones: while one is on, scene `X` plays `X@<id>`
(`scenes/island-cay@game-day.mp4`), alerts too. Mara Key ships no pictures for them: upload them on the Art card
with "For a holiday" set (it adds the `@<id>`). On a day two holidays share, yours wins. `skip` takes their ids too.

Built-in dates: New Year Dec 31-Jan 1, Valentine's Feb 12-14, St Patrick's Mar 15-17, Easter Good Friday-Easter Monday
(computed), July 4 Jul 2-4, Halloween Oct 24-31, Thanksgiving 4th Thursday of November to that Sunday (computed),
Christmas Dec 1-26. While one is on, scene `X` plays `X@<holiday>` (e.g. `scenes/island-cay@christmas.mp4`) when it
exists. The page's Holidays card (Settings tab) sets all of this; its Preview plays a holiday for 10 minutes.

## Time

```toml
[time]
zone = "America/New_York"  # empty = the box's own time zone
hide_unsynced = true       # default
unsynced_text = "--:--"    # default "" = nothing
```

- **Formats:** a `clock` overlay takes any strftime format: `%H:%M` (13:05), `%H:%M:%S`, `%-I:%M %p` (1:05 PM),
  `%a %-d %b` (Sun 13 Dec), `%Y-%m-%d`. Day and month names are always English (ffmpeg draws the clock and ignores the
  box's language). The page's overlay editor has a picker with a live sample (`GET /v1/time/sample?format=...`).
  Not allowed in a format: quotes, backslashes, braces.
- **Zone:** Mara Key runs itself and its ffmpegs with `TZ` = this zone, so a box left on UTC still shows local time.
  Logs use it too.
- **Synced clock:** NTP is the box's job (chrony, systemd-timesyncd or ntpd), never Mara Key's: it runs without the
  right to set the clock. It only asks the kernel whether the clock is synced (the answer `timedatectl` shows as
  "System clock synchronized"). Until it is, clocks and countdowns show `unsynced_text` instead of 1970 or the time
  of the last power cut; they appear within a second of the sync. Boxes without a battery-backed clock (Orange Pi,
  Raspberry Pi) need this after every power cut. Nothing syncing? `scripts/install.sh` offers to turn on
  systemd-timesyncd (`SET_NTP=1`, `NTP_SERVER=<your router>`; default `pool.ntp.org`).
  `GET /v1/time`, the page's Time card and `mara_key_clock_synced` show the state.

## Countdowns

```toml
[[overlay]]
id = "newyear"
countdown = "01-01 00:00"      # every year; or "2030-06-01 20:00" once; or "timer" (started from the page/API)
template = "New Year in {left}"
style = "auto"                 # auto: "18 d 4 h", under a day "2:14:05", under an hour "4:05"
                               # hms: "434:14:05"   dhm: "18 d 4 h 12 min"   days: "18 days"
end_text = "Happy New Year!"   # shown at zero ...
end_hold = 60                  # ... for this many seconds, then the overlay hides
end_alert = ""                 # alerts/<name>: fired ONCE at zero, held end_hold seconds
pos = "bottom"
on = ["idle", "cue"]
```

Times are local, in the `[time]` zone. Mara Key writes the text once a second, just after the clock's second turns,
so it ticks with a clock overlay; no ffmpeg restart. A started timer (`POST /v1/countdown/<id>?minutes=5`, or the
page's Start, for a length or until a "back at" time) wins over the config date and survives a restart (state
file); `DELETE` stops it. When it ends, its end text shows for `end_hold`, then a dated countdown goes back to
its date by itself; a `timer` countdown keeps the last length for Reset. The end runs once:
not again after a restart, and not at all if the box comes up long after the end (it was off). A countdown with
nothing to show is left out of a still's graph (the still stays a 0 % CPU picture).

Reload: `systemctl reload mara-key` (SIGHUP) or `POST /v1/reload`. A bad config on reload is refused and the old one
kept (logged), so a typo never blanks a live marquee.

## Marquee pack

```toml
[pack]
on = false                          # the page's Marquee pack card turns it on
folder = "/var/lib/mara-key/pack"   # config.toml only: where you copied the pack
systems = []                        # [] = every arcade system (fbneo, mame, neogeo, cps1 ...); or a list
min_score = 0.86                    # how sure an automatic match must be (0.5..1)
import_max_gb = 20                  # config.toml only: biggest download the page may import; 0 = imports off
[pack.matches]                      # the page writes these: a file picked by hand, or "" = none for that game
"fbneo/simpsons" = "Simpsons_2p.jpg"
```

For marquee packs named by **rom** ("005 (MAME).jpg", "Aladdin (USA) (GEN).png") or by **game title**
("Ms. Pac-Man.jpg"); one folder can hold both kinds, and several packs. Copy a pack you got
yourself into the folder (any layout; subfolders are read too; Mara Key only reads it, never changes it, and ships
no pack art) and switch it on. The service user needs read access (`install.sh` creates the folder). Put it
somewhere else with `sudo PACK_DIR=/media/usb/pack sh scripts/install.sh` (or `MEDIA_DIR=`, "Media folders" below).

- **By rom** (every system, `systems` doesn't limit it unless you set a list): a file named
  `<rom> (<TAG>).<ext>`, where the tag says the system: `MAME`, `FBNEO`, `ARCADE`, `GUN` = any arcade system;
  `NES`, `FAM`, `FDS`, `SNES`, `SV`, `N64`, `NDS`, `GB`, `GBC`, `GBA`, `PKM`, `VB`, `GEN`, `MD`, `SMSU`, `SMS`,
  `GG`, `SG1000`, `SSG`, `32X`, `SCD`, `SAT`, `DC`, `PSX`, `PSP`, `PSPM`, `PS2`, `NGCD`, `NGP`, `NGPC`, `3DO`,
  `SVM`, `MAGO2`, `PCE`, `TG16`, `LYNX`, `JAG`, `A2600`, `A7800` = that console. The rom is the file name without
  its extension, as the cabinet sends it ("Aladdin (USA)" for `Aladdin (USA).md`); the region is part of the name.
  When the exact name finds nothing, trailing revision, version, language and disc tags are dropped on both sides
  ("Zelda (USA) (Rev A)" finds "Zelda (USA) (NES).jpg"). A file with no tag counts only on the pack's `systems`.
  Other tags (like a jukebox pack's) are not matched by rom. Needs no title, so it works from the first select.
- **Titles** come from the cabinet: the Batocera hook sends the game list's name with `game/select` (`title=`), and
  Mara Key keeps it per system/rom (`pack-titles.json` next to the state file). A game only gets a pack marquee
  once it has been picked on the cabinet with a hook that sends titles.
- **Matching by title** (the pack's `systems` only, after the rom): title and file names are cleaned the same way (case, accents, punctuation, "the/a/an", roman
  numerals, notes like "(Arcade)"/"(USA)", a trailing " 1") and compared; a file named "Series 3 - Game Name" also
  answers to "Game Name", "X aka Y" to "Y". Close spellings count with a lower score. Under `min_score` = no match.
- **Not matched by themselves** (only by a hand pick): files in a folder whose name starts with "alt" (alternate
  versions) and files ending in `_2p`, `_3p`, `_4p`, `_lightgun`, `_daphne`, `_alt`.
- **Hand picks** (`[pack.matches]`, the page's Change button) always win; `""` = never a pack picture for that game.
- In the lookup order the pack comes right after your own marquees (step 2b below).
- **Import from a download link** (the card's "Import from a link"; logged in): paste an https link to a pack you may
  use: a `.zip`, one picture/video, or an archive.org item page (it lists the item's zips; one zip is taken at once).
  It downloads in the background (progress + Cancel on the card; a dropped connection resumes) and the pictures and
  videos are unpacked into `<folder>/imported/<file name>/` (zips one level inside are unpacked too; other files,
  paths leaving the folder and links are skipped; the zip is deleted after). That `imported` folder is the only place
  the service writes (install.sh gives it access); the rest of the pack folder stays read-only to it. Imported
  folders are listed with a Delete button. Limits: the download at most `import_max_gb`, unpacked at most 4 times
  that, a free-space check before downloading and unpacking. `.7z`/`.rar` can't be unpacked: unpack those on a
  computer and copy the folder in. The box needs outgoing HTTPS to the link's server.

## Media folders

Where the art lives, all in config.toml (never the page): `[art] root` (your art, default `/var/lib/mara-key/art`),
`[art] uploads` (the page's uploads, `/var/lib/mara-key/uploads`), `[pack] folder` (`/var/lib/mara-key/pack`).
Mara Key's own default art stays in `/var/lib/mara-key/default-art` (install.sh manages it).
The easy way to move them is the installer, which writes config.toml, creates the folders and sets up the service's
sandbox:

```sh
sudo MEDIA_DIR=/srv/marquee sh scripts/install.sh            # art/, uploads/, pack/ inside /srv/marquee
sudo ART_DIR=/media/usb/art PACK_DIR=/media/usb/pack sh scripts/install.sh
sudo UPLOADS_DIR= sh scripts/install.sh                      # uploads off
```

Later installs keep what config.toml says. Changed a folder in config.toml by hand? Run install.sh again. Under
`/home` works too (the service then gets read-only access to /home instead of none); the service user `mara-key`
must be able to read the folders (install.sh warns if it can't; a home folder is often private: `chmod o+rx`).
System folders (`/etc`, `/usr`, `/root`, ...) are refused.

## Art folder

```
art/
  scenes/            idle + cue scenes          scenes/default.mp4, scenes/outside-room-3.mp4
  alerts/            alert screens              alerts/shutdown.jpg
  <system>/          one folder per system      fbneo/tempest.jpg, nes/duck hunt (world).png
  <system>/_default.*                           shown for a game of that system with no own art (opt)
  <system>-<rom>.*   flat form, also accepted   fbneo-tempest.jpg
```

- Names match **case-insensitively** (cabinets disagree about case; some art packs store lowercase).
- Video or still is decided by the extension. A game can have both: `tempest.mp4` + `tempest.jpg` -> the video plays
  (looping, or once then holds its last frame with `video_loop = false`). `game.media = "still"` (page: Settings,
  Games) turns that round: the picture always, and a game with only a video gets one frame of it.
- The service only reads this folder. Put art in with `rsync`/`scp`; `POST /v1/reload` is only needed if you
  delete/rename a lot (lookups re-check the folder on their own; folder listings are cached per directory mtime).
- **Uploads from the web page** go to their own folder, `art.uploads` (default `/var/lib/mara-key/uploads`, same
  layout: `scenes/`, `alerts/`, `<system>/<rom>.*`), never into `art.root`. Mara Key looks there **first**, so an
  upload with the same name as a hand-placed file is used instead of it (the page says which). It can be any
  absolute folder that isn't inside `art.root` (or around it); `install.sh` creates it, owned by the service user,
  and adds it to the service's sandbox (`ReadWritePaths`, a drop-in `mara-key.service.d/uploads.conf`): the service
  may write there and nowhere else besides its state folder. Changed `art.uploads`? Run `install.sh` again.
  `uploads = ""` turns uploads off. `max_upload_mb` (default 500) caps one file. `[art]` can only be set in
  config.toml, never from the page.
- **Mara Key's own default art** (island scenes, system marquees, alert cards `shutdown`/`starting`/`ahoy`, widget
  backgrounds `bg-*`, the demo marquee) lives in its own folder, `art.defaults` (default
  `/var/lib/mara-key/default-art`, same layout). `install.sh` fills it from the release on every install/update
  (only what changed; `scripts/get-art.py`) and it is looked at **last**, so any file of yours with the same name
  wins. Don't put your own files there: an update replaces that folder's contents. `defaults = ""` = none.
- **Defaults mode** ("Reset to defaults" on the page, Settings tab): settings.toml holds only `[base] defaults =
  true`. The box then runs on the stock example config (installed as `/opt/mara-key/config/config.example.toml`)
  instead of config.toml, except the sections that describe the machine: `panel`, `output`, `art`, `api`, `web`,
  `compat`, `state`, `time`, `weather` and `game.aliases`. The default art is looked at **first**, so the stock
  look shows even where you have your own `alerts/shutdown.*`; your game marquees still show. With `own_art =
  false` in `[base]` (the page's "hide my own art too") ONLY the default art is used: art.root and the uploads are
  left out (not deleted), so it looks like a fresh install; cues for your scenes get `409`, games show system
  marquees, and the Missing list isn't filled while it's on. Page changes made
  after the reset sit on top of it as usual. Every reset/restore keeps a snapshot (docs/WEB.md "Start over").
- Bring your own art: arcade marquee sets on archive.org (most are `<rom>.png`, drop them in `art/mame/`).
  Size them to the panel or let `fit` crop/letterbox.

## Lookup order

For `game/select|start` with `system=S`, `rom=R` (first hit wins):

1. `art/S/R.*`, then flat `art/S-R.*`
2. for each alias A of S: `art/A/R.*`, then `art/A-R.*`
2b. the marquee pack, if on: a hand pick, else a file named by R for S, else (S one of its systems) the game title's
   best match
3. a pick for S (or an alias) in `game.defaults` (set on the page: Art card, **Defaults** tab)
4. `art/S/_default.*`, then each alias's `_default.*` (if `game.system_default`)
5. `game.default`, for every other game with no art (logged once per game so the log says which art is missing)

What steps 3 and 5 can show:

| Value | Shows |
|---|---|
| `"system"` (default) | the **system marquee**: a background for the kind of system (`art/_systems/<kind>.*`: arcade, console, handheld, computer, other) with the system's name and "maker · year" drawn over it, e.g. "Super Nintendo / Nintendo · 1991". About 110 system ids are known (Batocera's folder names); others get a name made from the id. No background picture = a purple-to-teal fade |
| `"idle"` | the idle screen (the game layer is set but empty) |
| `"scene:<name>"` | that scene (missing = the idle screen) |
| `"widget:<name>"` | that widget |

```toml
[game]
default = "system"
defaults.snes = "scene:island-chart"     # wins over art/snes/_default.*
```

Everything a game with no own art shows counts as `system` for overlays (`on = ["system"]`, see "Where it
shows"). The backgrounds come with the default art download (`scripts/get-art.py`) or from `art/systems.py`; put
your own as `art/_systems/<kind>.png` (or upload one there). A picture named after the system wins over its kind's:
`art/_systems/snes.png`. The default art has those for Batocera's collections (`all`, `favorites`, `recent`,
`neverplayed`, `2players`, `4players`, `retroachievements`, `vertical`, `lightgun`, `wheel`, `trackball`, `spinner`),
for `ports`, `steam`, `flatpak` and `fbneo`, and `collection.png` for the collections you made yourself. Each step looks in the upload folder first, then in
`art.root`. Games that end at step 3, 4 or 5 go on the page's
**Missing** list (kept in the state folder as `missing-art.json`, up to 1000 games, most asked first); a game drops
off by itself once it has art.

Scenes and alerts: `art/scenes/<name>.*` / `art/alerts/<name>.*`; missing = `409` from the API, and at startup a
missing idle scene = the built-in plain card plus a warning.
