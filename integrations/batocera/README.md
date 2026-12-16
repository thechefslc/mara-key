# Mara Key for Batocera

Hooks that tell the marquee what your Batocera cabinet is doing: the game you're resting on in a list, the game you
start, the system carousel and the screensaver. Plain shell + `curl`, nothing to compile. Everything goes in
`/userdata`, so it survives Batocera updates. No reboot needed.

## Quick start (5 minutes)

1. Mara Key is running on the marquee and its web page opens at `http://<marquee>:8090/`.
2. Easiest: open `http://<marquee>:8090/setup`, step 4 has a line to paste on the cabinet (it fetches this kit from
   the marquee), or a button that installs it over ssh. By hand: copy this folder to the cabinet and install, giving
   the marquee's address:

   ```sh
   # from a machine with this repo (the marquee itself is fine): copies the kit over ssh and installs it
   sh integrations/batocera/install.sh --ssh root@batocera --islands http://<marquee>:8090
   # or ON the Batocera box (F4 / ssh), from a copy of this folder:
   sh install.sh --islands http://<marquee>:8090
   ```

   The default Batocera ssh login is `root` / `linux`. The installer ends with a test call: `reachable: ...` means
   the cabinet can see the marquee. The first install restarts EmulationStation once, because it only finds new
   hooks when it starts. If a game is running it doesn't: restart EmulationStation yourself afterwards.
3. Go back to EmulationStation and move around. With `--islands` (the sample setup, uses the island scenes the
   marquee installs):

   | On the cabinet | The marquee shows |
   |---|---|
   | system carousel | the system you're on: its own marquee art, else its island card with name, maker and year |
   | a game list | the marquee of the game you're on, or its system's island marquee when it has no art |
   | playing | that game's marquee (and its high score with `--hiscore`) |
   | screensaver | `island-sundown`, until you wake it |

   Without `--islands` the screensaver shows the marquee's idle scene (the carousel works the same either way).

Put your marquee art on the marquee (web page, Art card, or `art/<system>/<rom>.png`): see
[docs/CONFIG.md](../../docs/CONFIG.md). The system name is the rom folder (`/userdata/roms/<system>/`), also when
you browse a collection, so `fbneo/sf2.png` is found from the Fighting collection too.

## Settings

`/userdata/system/mara-key/marquee.conf`, read at every event (a change works at once):

| Setting | Default | |
|---|---|---|
| `MARQUEE` | `http://marquee:8090` | the marquee's address |
| `ON_GAME_LIST` | `game` | in a game list: `game` = the game you're on, or one of the values below |
| `ON_SYSTEM_LIST` | `system` | the system carousel: `system` = the marquee of the system you're on (its own `_default` art, else a card with its name, maker and year), or one of the values below |
| `ON_SCREENSAVER` | `idle` | the screensaver starts |
| `ON_WAKE` | `clear` | the screensaver ends: `clear` drops a scene or widget shown on top, `none` leaves it |
| `HISCORE` | `auto` | `auto` = send the top score when the reader is installed, `off` = never |

Values: `idle` (the marquee's idle scene, widget or rotation), `scene:<name>` (that scene, looping),
`widget:<name>` (that widget), `none` (send nothing). A scene or widget from these settings stays until the next
game or event; the hook drops it before showing a game, so it never hides one. Cues from other programs are left
alone, except by `ON_WAKE="clear"`.

Scrolling fast through a list is fine: the marquee waits until you rest on a game (`game.select_delay_ms`).
What happens when a game ends is the marquee's `game.on_stop` (`keep` = its marquee stays, `idle` = back to the scene).

## High scores

`--hiscore` also installs the high-score reader ([feeders/hiscore](../../feeders/hiscore/)) and downloads its game
rules (hi2txt-xml, GPL-2.0, not part of Mara Key) into `/userdata/system/mara-key/`. After a game is picked, started
or quit, the hook reads that game's saved `.hi` file (FBNeo, MAME, mame2003-plus with their hiscore option on) and
sends the top entry to the marquee's high-score overlay. No file or no rule = no line. Needs an overlay with
`scope = "game"` on the marquee: see CONFIG.md.

## Island theme + screensaver sync (optional)

`--theme` also installs **mara-key-islands**, an EmulationStation theme in the same island look as the marquee:
system carousel, game lists, menus and loading screen. About 100 popular systems get a picture of their kind of
machine on an island; every other system gets the island for arcade, console, handheld, computer or other. Your own
picture for a system wins: put it in `/userdata/themes/mara-key-islands/art/logos/<system>.png` (kept on updates).

    sh install.sh --theme                    # downloads the theme from the release
    sh install.sh --theme=/path/to/zip-or-folder
    sh install.sh --theme=charted            # the sea-chart sister instead: mara-key-charted

**mara-key-charted** is the second look, the marquee's sea chart: systems are keys on a dotted route across a night
chart with a gold ring round the chosen one, games are listed on a parchment card with a red X on the pick. Same
machine drawings, same `art/logos/` rule (in its own folder). Both can be installed side by side; pick one in Theme set.

Pick it in Main menu -> User interface settings -> Theme set. The same option adds the screensaver sync service:
with `ON_SCREENSAVER="match"`, while the video screensaver plays `island-night.mp4` the marquee shows its scene
`island-night`, and a video with no scene of that name gets the idle. New settings get `match` by itself; existing
settings keep theirs (set it in `marquee.conf`).

It also brings four island screensaver videos, the big-screen partners of the marquee's island scenes
(`island-cay`, `island-chart`, `island-sundown`, `island-night`, 60 s each), into a folder of their own,
`/userdata/screensaver-mara-key`, and sets EmulationStation's screensaver to play them ("random video" with that
folder as the custom video source). ES has to be stopped to take that setting, so it restarts once (your
`es_settings.cfg` is backed up in `/userdata/system/mara-key/backup-<time>/`). Your own videos can go in the same
folder; give one the name of a marquee scene and the marquee follows it too.

    sh install.sh --theme --loops=/path/to/zip-or-folder   # videos from here instead of the download
    sh install.sh --theme --no-loops                       # theme + sync only, screensaver settings untouched
    sh install.sh --theme --holiday-loops                  # + the OPTIONAL holiday versions (~200 MB)

Holiday versions (optional): with `--holiday-loops` the screensaver also gets each video's holiday versions
(`island-cay@christmas.mp4`, ...: lights on the palms at Christmas, a pumpkin and bats at Halloween, ...). They live
in `/userdata/system/mara-key/loops`; the sync service asks the marquee once a minute which holiday is on (its
calendar and the page's Holidays card, Preview included) and puts the right version under the plain name. Once
installed they stay through later updates without the option.

`uninstall` removes the theme, the videos (and points the screensaver back to `/userdata/screensaver`) and the
service too.

## What gets installed

| File | Called by |
|---|---|
| `/userdata/system/scripts/mara-key.sh` | Batocera at game start + stop (it runs every script in that folder), and the four scripts below |
| `/userdata/system/configs/emulationstation/scripts/game-selected/mara-key.sh` | EmulationStation, a game in a list |
| `.../system-selected/mara-key.sh` | the system carousel |
| `.../screensaver-start/mara-key.sh`, `.../screensaver-stop/mara-key.sh` | the screensaver |
| `/userdata/system/mara-key/marquee.conf` | your settings (never overwritten by an update) |
| `/userdata/system/mara-key/hiscore.py`, `hi2txt-xml/` | `--hiscore` only |

Log: `/userdata/system/logs/mara-key.log`. Every hook returns at once and does its work in the background, one call
at a time, so EmulationStation never waits for the marquee (or for a marquee that is switched off).

Try it by hand on the cabinet: `/userdata/system/scripts/mara-key.sh test` (is the marquee reachable?),
`mara-key.sh idle`.

## Update, remove

- Update: run `install.sh` again (with or without `--ssh`). Your settings stay; a file you changed is backed up in
  `/userdata/system/mara-key/backup-<time>/` first.
- Remove: `sh install.sh uninstall` (settings and high-score files stay), `sh install.sh uninstall --all` (all gone).
  Over ssh: `sh install.sh --ssh root@batocera uninstall`.
- Old Pixelcade hooks: the installer warns when another script in `/userdata/system/scripts/` looks like a marquee
  hook. Two hooks fight over the screen, so remove one. (Mara Key also answers the Pixelcade URLs on port 8080 if you
  would rather keep the old hooks: `[compat]` in CONFIG.md.)
