# Mara Key: the web page

Open `http://<marquee box>:8090/` in any browser (phone or desktop). Plain HTML + JS shipped inside the package
(`marakey/page/`): no build step, nothing loaded from the internet, works with the box offline.

## What it shows and does

The page is in tabs (each has its own address, so links and Back work; the last one is remembered): **Now** (on
screen, scenes, tests), **Overlays** (the overlay editor + time and countdowns), **Widgets**, **Art**, **Settings**
and **Log**. The live view sits above the tabs on all of them except Overlays (the editor has its own picture).
On a wide screen each tab uses the whole width: lists go into 2 or 3 columns (scenes, widgets, art, settings
sections) and the time card puts its countdowns next to the form; on a phone everything is one column.

- **Setup** (`/setup`, the *Setup* link at the top; the first-run banner points there too): the first steps on one
  page, each ticked when done: password (how to set it), time (network time + zone), the idle screen, and **your
  cabinet**: the Batocera hooks ([integrations/batocera](../integrations/batocera/)) with *high scores* and *island
  sample* options, two ways: a line to paste on the cabinet (`curl -s http://<marquee>:8090/setup/batocera.sh | sh`,
  fetches the kit from the marquee), or *Install* / *Remove* with the cabinet's address, user and password: the
  marquee does it over ssh (the password is used once, never stored; the cabinet's host key goes to
  `state/cabinet_known_hosts`). "Last heard from a cabinet" shows the newest hook call (when, from which address,
  what), so you see the hooks work as soon as you move in EmulationStation.

- **Live view:** a screenshot of the panel every 2 s while the tab is visible (paused when hidden or unticked).
  Each grab starts an ffmpeg (about 0.7 s on an Allwinner H618), so an open page costs roughly a third of one core;
  grabs are shared, so several open pages still mean one grab per second at most.
- **On screen:** the layer stack (alert > cue > game > idle) with what is on each, the highest one highlighted;
  what the renderer shows, overlays, ffmpeg + Mara Key CPU (% of one core), whole-box CPU, load, temperature,
  switches/restarts, and a warning when the page's settings were refused.
- **Scenes:** every scene in `art/scenes/`. *Set as idle* saves it (survives a restart). *Play* runs it once as a cue,
  then back to whatever was under it.
- **Widgets:** every widget (config.toml's and the page's) with *Play* (as a cue, looping, until *Clear cue*),
  *Set as idle* (saved), *Edit*, *Delete* (page widgets only). *New widget* opens the design gallery (clocks,
  weather, both): *Preview* on the marquee, *Use* to open a copy in the editor, or *Start blank*. The editor's **On
  it** list holds the widget's own items (clock/date, weather now, days, hours, text), each folded to one line; open
  one for what it shows (clock format picks or custom; forecast kind, entry text with its fields, from/how many/every,
  side by side or stacked), its spot (9 spots or custom x/y formulas), size, colour, line alignment, shadow; ↑/↓, Copy,
  ✕; *+ Clock / Date / Weather now / Days / Hours / Countdown / Text* (a countdown item = its own countdown,
  started/stopped on the Time card). "Preview on the marquee as I change it" shows each change
  ~0.7 s later. *Edit*: name, background (one colour,
  a two-colour fade + direction, a scene, or a list of scenes with order, shuffle and how long a picture stays),
  and per overlay a tick + spot (the nine `pos` spots), size and colour for this widget only. *Preview on the
  marquee* shows it as a cue without saving (gone after 10 min, on *Stop preview*, *Cancel* or *Save*).
  **Rotation:** the idle screen's turns: scene or widget + seconds each, ↑/↓ to reorder, ✕ to remove, *Save
  rotation*; the item on screen is outlined with its time left (or "paused" while something covers the idle layer);
  *Restart* starts it again after a scene or widget was picked by hand.
- **Tests:** show a game marquee (system + game picked from the art folder), fire an alert with a hold time, clear the
  alert or cue, back to idle.
- **Overlays (editor):** *Edit overlays* opens the live view with a box over each overlay. Drag a box to move it
  (it snaps to the nine `pos` spots: corners, edges, centre; elsewhere it gets plain x/y pixels and snaps sideways to
  the middle line or a side margin at any height), or use the 3x3 grid + margin (easier on a phone). **Grows from**
  left / middle / right sets `align` (which part of the text stays put when it gets longer) without moving it;
  *Centre on its row* puts its middle in the middle of the screen at the same height; x is then that point. Per overlay: size, colour, font (every .ttf/.otf/.ttc under
  `/usr/share/fonts` and `/usr/local/share/fonts` on the box), shadow and box behind the text (colour + opacity),
  switched on/off, *Back to config.toml*. The preset picker is here too.
  **Preview:** with "preview on the marquee as I go" ticked, each change shows on the real marquee ~0.7 s later
  (each is a new ffmpeg graph, so the screen switches once). A preview is NOT saved: *Undo changes* drops it, and it
  goes back to the saved look by itself after 10 minutes or on a restart. *Save* writes the overlays to the settings
  file. The boxes are measured in the browser with a similar font, so they are handles, not pixel-exact: the
  picture behind them is the truth.
  **Format:** a clock overlay gets a format picker (24 h, 12 h, with seconds, date styles) or a custom strftime
  format, with a sample from the box; a countdown overlay gets a picker for what it counts to (a timer, started
  with Start now either for a length - hours / min / sec plus quick lengths - or until a "back at" time in the box's
  own time zone, with quick picks for the next quarter hour, half hour and hour; a time already gone today means
  tomorrow; a date + time; or the same day every year, with quick picks like New
  Year and Christmas; Feb 30 becomes Feb 29), its text, time-left style, end text, end hold and end alert, with a
  sample. The timer length and back-at time are for Start now only; they aren't saved.
- **Time:** whether the box's clock is synced (and by what), the time zone (saved as `[time] zone`), hide clocks +
  countdowns until synced, and what to show meanwhile. **Countdowns:** each countdown overlay with its text now and
  Start / Reset / Stop; Start runs "for" some minutes or until a "back at" time (the box's clock; a time gone
  today means tomorrow).
- **Art:** upload pictures and videos (drop a file or pick one, then: a scene, an alert, or a game's marquee =
  system + ROM name), with a progress bar; a name that is already uploaded asks before replacing. Lists of scenes,
  alerts and game marquees (filter, *Show* on the marquee; uploads can be renamed, moved to another system or
  deleted; hand-placed art is read-only, and greyed out when an upload replaces it). **Missing:** games the cabinet
  asked for that had no marquee of their own, most asked first, what each shows instead, with *Upload* (fills in
  system + name) and *Dismiss*. **Defaults:** what a game with no marquee shows (the system marquee, the idle screen,
  a scene or a widget), and per system (every system with art, on the Missing list or with a pick) a pick that wins
  over it, *Picture* (upload that system's `_default`) and *Test* (shows that system's fallback now, not listed as
  missing). Docs: CONFIG.md "Lookup order". Uploads go to `art.uploads` only (docs/CONFIG.md "Art folder"); checked by ffmpeg before they're kept.
- **Marquee pack** (Art tab): a folder of rom- or title-named marquees read in place, or imported from a download link (progress, Cancel, imported folders with Delete) (docs/CONFIG.md "Marquee pack"): on/off,
  which systems, *Rescan folder*; every game the cabinet sent a title for with the file it matched and how sure.
  Tabs *To check* (sure under 95 %, or no match), *All games*, *No match*, *Picked by hand*. Per game: *Look* (a
  thumbnail), *On the marquee* (shows it now, not listed as missing), *Change* (search the pack, pick a file, *No pack
  picture* or back to the *Automatic match*). Picks are saved at once ([pack.matches]).
- **Holidays** (Settings tab): holiday versions on/off, a row per holiday (on/off, its next dates, how many scenes it
  changes, *Dates* to move it, *Preview* for 10 minutes); *Your own holiday*: a name + from/to adds one (no pictures
  come with it: upload them on the Art card with *For a holiday* set); your own ones have *Delete*.
- **Settings:** one form per config section (panel, output, games + aliases, Pixelcade URLs, shutdown screen,
  fallback card), built from the server's list of what the page may set. Each changed field shows config.toml's
  value and *use config.toml* drops the page's change. `compat.port` needs a restart (the page says so). The time
  zone, idle scene and overlays have their own cards.
- **Log:** the last 50 lines of the service's own log (kept in memory; the service can't read the journal).

## Password

Anyone on the network can look. Changes need a password:

```sh
cd /opt/mara-key && sudo python3 -m marakey --set-password       # asks twice; or pipe one line on stdin
```

Stored as an scrypt hash in `web.password_file` (default `/var/lib/mara-key/state/password`, mode 0600, owned by
the service user). No password = the page is look-only and says how to set one. A login lasts `web.session_hours`
(default 12) or until the service restarts. Five wrong passwords from one address = a 5 minute wait.

`api.token` keeps working for scripts (`Authorization: Bearer ...`). With a token set, a logged-in page may use the
`/v1` actions too. Without a token, the `/v1` actions stay open on the LAN as before (cabinet hooks rely on that):
set `api.token` if you want everything locked.

## Where changes go

The page never rewrites `/etc/mara-key/config.toml` (hand-owned, and the service can't write `/etc`). Its changes go
to `web.settings` (default `/var/lib/mara-key/state/settings.toml`), read **on top of** config.toml at start and on
every reload. Same checks as config.toml: an unknown key or bad value refuses the whole file, config.toml alone is
used, and the page shows why. `[api]`, `[web]`, `[state]` and `[art]` can only be set in config.toml, and in the
form sections only the forms' keys: never `output.ffmpeg` (a program) or `panel.device` (a device), even in a
hand-edited settings file.

Overlay edits are stored by overlay id, on top of that overlay's `[[overlay]]` table in config.toml:

```toml
[overlays.clock]            # settings file only: look + place of a config overlay
pos = "top-left"            # pos (+ margin) replaces the overlay's x/y; x/y (whole pixels) replaces its pos
# align = "center"          # with x/y: x is the text's left edge / middle / right edge (left, center, right)
margin = 24
size = 50
color = "#F3EAD3"
font = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"   # under /usr/share/fonts or /usr/local/share/fonts
shadow = "#000000@0.60"     # "" = off
box = ""                    # "" = off
on = ["idle", "game", "cue"] # where it shows: idle, game, system, cue, alert (the editor's "Shows on")
```

Only those keys (plus each kind's format keys); what an overlay shows (`clock`, `text`, `file`) and presets stay in
config.toml.
An id that isn't in config.toml, a bad colour or a font outside the font folders refuses the file like any other
bad setting. A preset that moves an overlay (`place.<id>`) still wins while it is picked.

*Reset page changes* (Now tab) removes settings.toml and reloads: back to config.toml alone. A broken settings.toml
is never overwritten by a save: fix it by hand or use Reset.

## Start over (Settings tab)

**Reset to defaults** shows the box as a fresh install would: the stock look (the island idle scene, the example
config's overlays, presets and widgets, the first preset picked, nothing shown or hidden by hand) with Mara Key's
default art ahead of your files of the same name. Tick **hide my own art too** for exactly a fresh install's look:
only Mara Key's art (your game marquees, scenes and uploads are left out, not deleted). Kept: the machine settings (panel, output, art folders, password
and api token, web, compat, time zone, weather location, game aliases). config.toml itself is never changed; see
docs/CONFIG.md "Defaults mode".

Every Reset (and Reset page changes, and Restore) first saves a **snapshot**: a copy of settings.toml + the overlay
picks, in `snapshots/` next to it (newest 30 kept). The list under the button shows each one (when, why, what it
held); **Restore** puts one back, after taking a snapshot of what it replaces, so every step can be undone. A
snapshot that no longer fits config.toml (say an overlay it names was deleted) is refused with the reason.

## Security notes

- The setup page's *Install* sends the cabinet's password to the marquee over plain HTTP (like the page login). It is
  handed to ssh for that one login and dropped. Batocera's default root password is `linux`: change it on the
  cabinet if your network isn't just yours.

- Login cookie: random, `HttpOnly`, `SameSite=Strict`; changes from the page also need the `X-Mara-Key: page`
  header, which a form on another site can't send.
- The page's files come from a fixed list of names (no paths). Strict Content-Security-Policy, no framing.
- Everything the page can do is an API call that picks from what's already in the art folder, except uploads: those
  are written only into `art.uploads` (plain names, no paths; streamed to a hidden temp file, size-capped, decoded
  by ffmpeg before they count; one at a time). The service can't write anywhere else but its state folder.
- `web.enabled = false` turns the page and its routes off (the API stays as it was).
