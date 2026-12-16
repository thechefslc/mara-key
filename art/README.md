# Mara Key art

Mara Key's own default idle scenes: four seamless 12-second island loops for a 1920x360 marquee, drawn from
code (no outside art, no game or company logos).

| Scene | What moves |
|---|---|
| `island-cay` | day: palms sway, clouds drift, the water and the sun path shimmer |
| `island-chart` | sea chart: the dotted route marches to the X, reef twinkles, compass rocks, a duck paddles |
| `island-night` | night: stars twinkle, a shooting star, the lantern flickers, the hammock swings |
| `island-sundown` | sunset: the sun's stripes slide, the sailboat bobs, its pennant flutters, reflections ripple |

Build them (needs Python 3 with Pillow, and ffmpeg; run it on any computer, not the marquee box):

    python3 art/islands.py                    # -> art/build/island-*.mp4, 30 fps
    python3 art/islands.py --still            # one PNG per scene, for a quick look
    python3 art/islands.py --only night --fps 20

The installer puts them in place (see "Where it goes" below). Built your own? Copy the videos to
`/var/lib/mara-key/art/scenes/` (or upload them on the web page, Art card), then pick one as the
idle scene on the page or in config.toml (`[idle] scene = "island-cay"`). They are encoded for cheap decoding
(x264 fastdecode); on an Orange Pi Zero 3 each one decodes at about 35-40% of one core.

The four corners and the bottom middle are kept calm on purpose: that's where the stock overlays (date, clock,
countdown, weather) go.

## System marquee backgrounds

`art/systems.py` draws one background per kind of system (arcade, console, handheld, computer, other): night sky,
an island with the kind's emblem on the left, calm space on the right where Mara Key writes the system's name live.
The frontend's collections get their own drawing (Favorites a star, Last Played an hourglass, Never Played a treasure
chest, your own collections a message in a bottle, ...), the same ones as in the Batocera themes.
They show for games with no marquee (`game.default = "system"`, docs/CONFIG.md "Lookup order").

    python3 art/systems.py                    # -> art/build/system-<kind>.png (Pillow only)

The installer puts them in the default-art folder as `_systems/<kind>.png`; your own go in
`/var/lib/mara-key/art/_systems/<kind>.png`. Without them the
system marquee uses a purple-to-teal fade.

## Alert cards, demo marquee, widget backgrounds

`art/cards.py` draws the rest of the default set as 1920x360 PNG stills (Pillow only):

| File | Installed as | What |
|---|---|---|
| `alert-shutdown.png` | `alerts/shutdown.png` | "Lights out": night island, the lantern string dark. The stock `[shutdown] scene` |
| `alert-starting.png` | `alerts/starting.png` | "Setting sail": dawn, a boat leaving. Fire it yourself, e.g. when the cabinet powers on |
| `alert-ahoy.png` | `alerts/ahoy.png` | a general "Ahoy!" card with a message in a bottle |
| `demo-island-hopper.png` | `demo/island-hopper.png` | a made-up game marquee: `POST /v1/game/start?system=demo&rom=island-hopper` |
| `bg-lagoon.png`, `bg-night.png`, `bg-chart.png` | `scenes/` | widget backgrounds: plain middle for the clock or forecast, decoration at both ends |

    python3 art/cards.py                      # -> art/build/*.png
    python3 art/cards.py --sheet sheet.png    # + one preview sheet (backgrounds with a sample clock on them)

The web page's widget designs "On the island backgrounds" use the three backgrounds.

## Where it goes

`install.sh` downloads all of it from the release into Mara Key's own default-art folder,
`/var/lib/mara-key/default-art` (`art.defaults`), on every install and update. Your art (`/var/lib/mara-key/art`,
the uploads folder) is looked at first, so your own `alerts/shutdown.jpg` wins over ours; "Reset to defaults" on
the page turns that around until you restore your snapshot (docs/WEB.md "Start over"). Built them yourself? Put
them in the same folders under `/var/lib/mara-key/art/` instead, or serve them to the installer with
`ART_URL=file:///path/to/folder` (a folder holding the files + a SHA256SUMS).

Licence: the art is CC BY-SA 4.0, the script GPL-3.0 (see `art/LICENSE`).
