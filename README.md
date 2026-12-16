# Mara Key

![The four scenes it comes with: a palm island by day, a purple sunset with a sailboat, a moonlit island with a hammock, and a sea chart with a red X](docs/img/scenes.webp)

An open-source player for LCD arcade marquees. It loops your idle scene, switches to a game's marquee when the cabinet
says so, draws a clock, weather or the game's high score on top, and takes cues so the marquee and the cabinet's
screen can tell one story. One small Python service plus ffmpeg, writing straight to the framebuffer.

Built on an AtGames BitLCD in HDMI mode (it acts as a plain 1920x1080 monitor showing the top 360 rows) driven by an
Orange Pi Zero 3, where it replaced Pixelcade's player software. Any Linux box with `/dev/fb0` and ffmpeg should work:
a Raspberry Pi or mini PC driving an HDMI marquee panel is fine.

### Will it work on my screen?

| Your setup | |
|---|---|
| 1920x360 marquee panel on its own small box (Pi, Orange Pi, mini PC) | Yes. This is what it's made for and tested on |
| Another panel size on its own box | It runs, and you can set the size. But text sizes are fixed for 1920x360 and the default art is drawn for it, so expect to adjust overlays and bring your own art |
| Marquee on the **second monitor output of the cabinet PC itself** | **Not supported yet.** Mara Key needs the screen to itself; it can't share a graphics card with your frontend |
| Panel mounted on its side | Not yet: the picture can't be rotated |

**Not affiliated with Pixelcade.** Mara Key is a clean-room project: no Pixelcade code, binaries or art. It answers
the same few URLs the stock frontend hooks call, so existing hooks keep working.

## What it does

| | |
|---|---|
| Idle scene | loops a video (or shows a picture) for as long as it is up, and starts by itself on boot |
| Game marquees | any picture or video can replace anything, any time (~0.1 s for a still, ~0.3 s for a video) |
| Overlays | clock and date (any format, any time zone), countdowns (to a date, every year, or a timer: "back at 9:30"), fixed text, built-in weather (Open-Meteo or MET Norway, off until you turn it on), or text pushed over the API (weather from Home Assistant, high score); presets to switch them |
| Alerts | a top layer for shutdown screens and notices, with an optional hold time |
| Cues | play a scene at a given time, for syncing with the cabinet's own screen |
| Hooks | one-line `curl` calls; scroll debounce is built in |
| Pixelcade URLs | `/arcade/stream/...`, `/slideshow/...`, `/v2/info` work, on port 8080 too if you want |
| Quiet | runs as its own user, no telemetry; once installed it makes **no outbound network calls** unless you turn on built-in weather (one HTTPS request to one weather host per refresh) or import a marquee pack from a link you paste |
| Web page | `http://<marquee>:8090/`: live view, what's on each layer, CPU + temperature, pick the idle scene, test buttons, an overlay editor (drag, size, colour, font, align, preview on the marquee), time zone, countdown Start / Stop, art uploads, every setting as a form; works on a phone; password for changes |
| No-battery boxes | clocks and countdowns stay hidden until NTP has set the time, so a cold boot never shows 1970; the installer offers to turn on time sync |
| Status | `/v1/status`, a live `/v1/screenshot.jpg`, Prometheus `/metrics` |

## Screenshots

**The web page**, served by the marquee itself: live view, what's on screen, scenes and test buttons. It works on a phone too.

![The web page on a computer: a live view of the marquee with a big clock, and cards for what's on screen, the scenes and test buttons](docs/img/page.webp)

**The overlay editor:** drag the clock, date, weather or countdown where you want it.

![The overlay editor: the marquee with a draggable box per overlay, and settings for position, text, format and shadow](docs/img/page-overlays.webp)

**Widgets:** clocks, forecasts and countdowns as whole screens.

![Six widgets: clocks with and without weather, a three-day forecast and a countdown to Christmas](docs/img/widgets.webp)

**Holidays:** small touches that come and go by date.

![The scenes on holidays: a pumpkin for Halloween, fairy lights for Christmas, a heart-shaped cloud for Valentine's, a shamrock for St Patrick's](docs/img/holidays.webp)

**The two Batocera themes** for the cabinet's own screen, Islands and Charted.

![Two Batocera themes: Islands with an arcade cabinet on a palm island, Charted with a controller on a night-blue sea chart](docs/img/themes.webp)

<details><summary>The web page on a phone</summary>

![The web page on a phone](docs/img/page-phone.webp)

</details>

## Needs

- Linux with a framebuffer (`/dev/fb0`) and systemd
- Python 3.11+ (standard library only, nothing from pip)
- ffmpeg (6.1 and 8.0 tested) and the DejaVu fonts: `sudo apt install ffmpeg fonts-dejavu-core`

On a box that runs Pixelcade's player: stop and disable that first (`systemctl disable --now <its service>`). Only one
program can drive the screen. Its files can stay on the box, so you can switch back any time.

### AtGames BitLCD: switch it to HDMI mode

The BitLCD has a small **Mode Switch** on the back, beside the USB port for artwork files (#9 in the
[AtGames manual](https://assets.atgames.net/arcade/assets/Legends-BitLCD-Marquee-Instruction-Manual.pdf)).

1. Power the BitLCD off.
2. Flip the switch **away from** that USB port. Toward the USB port is the BitLCD's own mode (the manual's setting), where
   it plays files from a USB stick.
3. Run an HDMI cable from your box to the BitLCD's HDMI port (#10), then power on the BitLCD first and the box second.

It then acts as a 1920x1080 monitor that shows only the top 360 rows, which is what Mara Key's default `[panel]` setting
expects. To go back to the BitLCD's own mode, flip the switch back.

## Install

Two ways: straight on the box (below), or [with Docker](#install-with-docker). On a box that does nothing but the
marquee, straight on the box is the simplest.

### On the box

```sh
sudo apt install git ffmpeg fonts-dejavu-core
git clone https://github.com/thechefslc/mara-key.git
cd mara-key
sudo ART_OWNER=$USER sh scripts/install.sh      # PANEL=1920x360 by default; set it for other panel sizes
# media somewhere else (a USB disk, /srv, ...): MEDIA_DIR=/srv/marquee (art/ uploads/ pack/ in it),
# or one at a time: ART_DIR=... UPLOADS_DIR=... PACK_DIR=...  (written into /etc/mara-key/config.toml)
sudo systemctl enable --now mara-key
```

That installs to `/opt/mara-key`, a config at `/etc/mara-key/config.toml` (never overwritten on update), the art
folder `/var/lib/mara-key/art`, and Mara Key's own default art, so the screen shows something right away: four
animated island scenes (`island-cay` is the starting idle scene; `island-chart`, `island-night`, `island-sundown`),
system marquee backgrounds, alert cards (`shutdown`, `starting`, `ahoy`), widget backgrounds and a demo game marquee,
downloaded from this release into `/var/lib/mara-key/default-art` and checked against its SHA256SUMS (your own art
with the same name always wins; **Reset to defaults** on the page's Settings tab shows the stock look again, and
Restore brings your setup back). No internet on the box? It starts on plain test cards instead (`scripts/get-art.py` fetches the scenes later; see
[art/README.md](art/README.md)). Update = `git pull` and run `install.sh` again.

Open `http://<marquee>:8090/` in a browser for the web page. It is look-only until you set a password
(`cd /opt/mara-key && sudo python3 -m marakey --set-password`); details in [docs/WEB.md](docs/WEB.md).

### Install with Docker

The image has everything in it (ffmpeg, the default art), for 64-bit ARM boards and x86 PCs. The box needs Docker with
compose, a screen at `/dev/fb0` (`ls /dev/fb0`), and no desktop running on that screen.

```sh
mkdir mara-key && cd mara-key
mkdir config art state uploads pack
curl -LO https://raw.githubusercontent.com/thechefslc/mara-key/main/container/compose.yaml
nano compose.yaml                    # set TZ to your time zone
sudo docker compose up -d
```

Open `http://<the box>:8090/`. Your own art goes in `art/`, the settings are in `config/config.toml`. To be able to change
things on the page, set its password:

```sh
sudo docker exec -it -u mara-key mara-key python3 -m marakey --config /etc/mara-key/config.toml --set-password
```

Update: `sudo docker compose pull && sudo docker compose up -d`. Folders, screen settings and building the image yourself:
[docs/CONTAINER.md](docs/CONTAINER.md).

### Try it

From any machine on your network:

```sh
M=http://<marquee>:8090
curl -s -X POST "$M/v1/game/start?system=demo&rom=island-hopper" # a "game" marquee (test-card without the download)
curl -s -X POST "$M/v1/alert?name=ahoy&hold=5"                   # alert for 5 s (test without the download)
curl -s -X POST "$M/v1/idle"                                     # back to the idle scene
curl -s "$M/v1/status"
curl -s -o now.jpg "$M/v1/screenshot.jpg"                        # what's on the panel right now
```

## Your art

Game marquee art isn't shipped here (it isn't ours to give away): arcade marquee sets are easy to find on
archive.org. Drop them in the art folder; both layouts work, names match case-insensitively:

```
/var/lib/mara-key/art/
  scenes/default.mp4          idle scene (config [idle] scene = "default")
  alerts/shutdown.jpg         alert screens
  mame/tempest.png            one folder per system ...
  fbneo-tempest.jpg           ... or flat <system>-<rom> names
  mame/_default.png           optional: for games of that system with no own art
```

Or upload art from the web page (Art card): it goes to its own folder, `/var/lib/mara-key/uploads` (`art.uploads`),
which the installer lets Mara Key write; your own art folder stays read-only to it. The page also lists the games
that had no marquee of their own, with an Upload button each.

A game without art shows its system's marquee (or the idle scene, a scene or a widget: your pick), and is listed on
the page's Missing tab. Systems can fall back to each
other (`fbneo` -> `mame` -> `arcade` by default). Full rules: [docs/CONFIG.md](docs/CONFIG.md).

Size art to your panel (1920x360 on a BitLCD) or let `output.fit` crop or letterbox it. For videos, H.264 with
`-tune fastdecode` keeps small boxes cool.

## Hook it to your frontend

The cabinet tells Mara Key what's happening:

```sh
curl -s -m 2 -X POST "$M/v1/game/select?system=$SYSTEM&rom=$ROM"   # resting on a game in the list
curl -s -m 2 -X POST "$M/v1/game/start?system=$SYSTEM&rom=$ROM"    # game launched
curl -s -m 2 -X POST "$M/v1/idle"                                  # back to the scene
```

`rom` is the file name without folder or extension. **On Batocera** it's ready-made: one command installs the hooks
for game lists, game start/stop, the system carousel and the screensaver (plus high scores if you like), see
[integrations/batocera/](integrations/batocera/):

```sh
sh integrations/batocera/install.sh --ssh root@batocera --islands http://<marquee>:8090
```

Already have Pixelcade hooks? Set `[compat] port = 8080` and they work unchanged. All routes:
[docs/API.md](docs/API.md).

## Overlays, weather, high scores

The example config has a clock, a date, a New Year countdown and a weather overlay, and presets to switch them
(`clock`, `clock-weather`, `clock-date`, `new-year`, `clean`):

```sh
curl -s -X POST "$M/v1/overlays/preset?name=clock-weather"
curl -s -X PUT  "$M/v1/overlay/weather" -d '{"icon":"snowy","text":"-3°"}'
```

Where the text comes from:

- **Weather:** built in (Open-Meteo or MET Norway, no key needed; off until you set it up), or pushed by a Home
  Assistant automation or a small script: [docs/weather.md](docs/weather.md).
- **High scores:** [feeders/hiscore/](feeders/hiscore/) reads the `.hi` files FBNeo and MAME save, on the cabinet,
  and sends the top score for the game on screen. It needs the hi2txt-xml rules, which you download yourself.

## Configure

`/etc/mara-key/config.toml`; every key has a default and unknown keys are an error, so typos don't fail silently.
Panel size and offset, frame rate cap, fit mode, overlays (font, size, colour, position), presets, aliases, an API
token, the shutdown screen. Reference: [docs/CONFIG.md](docs/CONFIG.md). Apply with `sudo systemctl reload mara-key`;
a bad config is refused and the old one kept, so a typo never blanks the marquee.

Check a config before you reload it: `cd /opt/mara-key && python3 -m marakey --config /etc/mara-key/config.toml --check`.

## How it works

One process: a tiny HTTP API, a "director" that decides which layer wins (alert > cue > game > idle), and a renderer
that keeps pre-started ffmpegs waiting so a switch costs ~0.1-0.3 s instead of ffmpeg's start-up time.
Details, measurements and the reasons behind them: [docs/DESIGN.md](docs/DESIGN.md).
What the stock player does, for comparison: [docs/pixelcade-notes.md](docs/pixelcade-notes.md).

On an Orange Pi Zero 3 (Allwinner H618) a 30 fps 1920x360 scene with a clock is about one of its four cores; a still marquee
without overlays costs nothing after the first frame.

## Tests

```sh
python3 -m unittest discover -s tests
```

## Licence

GPL-3.0 ([LICENSE](LICENSE)): use it, change it, and if you share your changes, share them under the same terms.
The test cards are made by `scripts/make-test-cards.sh` from ffmpeg's built-in sources and are under the same licence.
