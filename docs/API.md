# Mara Key: HTTP API v1

Base: `http://<marquee>:8090`. Everything under `/v1/`. Design background: [DESIGN.md](DESIGN.md).

## Conventions

- **Shell-friendly:** every `POST`/`PUT` takes a JSON body, a form body **or** query parameters (a body starting with
  `{` is read as JSON even when labelled as a form, which is what plain `curl -d` does), so a hook can be one line:
  `curl -s -X POST 'http://mara:8090/v1/game/start?system=fbneo&rom=tempest'`.
- Actions answer **`202 Accepted`** right away with `{"ok": true, "id": "<event id>"}`. The switch happens a moment
  later. Hooks never wait on the screen.
- Errors: `400` bad input, `401` token missing/wrong (only when `api.token` is set), `404` unknown route,
  `409` unknown scene/alert name. Body `{"ok": false, "error": "plain words"}`.
- A **missing game marquee is NOT an error** (`202`, falls back, see [CONFIG.md](CONFIG.md#lookup-order)): hooks fire
  for every game, art won't exist for all of them.
- Names (`system`, `rom`, `scene`) are plain names, not paths: `/`, `\`, `..` and leading `.` are refused (`400`).
- Auth: if `api.token` is set, send `Authorization: Bearer <token>`. `GET /v1/status` and `/metrics` stay open.

## Game

| Call | Params | Does |
|---|---|---|
| `POST /v1/game/select` | `system`, `rom`, `title` (opt) | player is resting on a game in a list. **Debounced** (`game.select_delay_ms`): newest wins |
| `POST /v1/game/start` | `system`, `rom`, `title` (opt), `test` (opt) | game launched. Immediate, cancels a pending select. `test=true`: not listed as missing art (the page's Test buttons) |
| `POST /v1/game/stop` | `system` (opt), `rom` (opt) | game quit. Default keeps the marquee (`game.on_stop = "keep"`); `"idle"` drops back |
| `POST /v1/system/select` | `system`, `collection` (opt, bool) | the frontend's carousel is on a system: its `_default` picture, else its name card. `collection=true` = a collection the user made (the card gets the collection picture). Debounced like select; off with `game.system_select = false` |
| `POST /v1/idle` | none | clear the game layer: back to the idle scene |

`rom` = the rom file name without folder or extension (`tempest`, `Duck Hunt (World)`); hooks strip those.
Matching is case-insensitive. `title` = the game's name from the frontend's game list ("Ms. Pac-Man"), one line, up to
200 characters: only used to match a marquee pack (below); kept per system/rom, so a later start needs no title.

## Marquee pack

| Call | Params | Does |
|---|---|---|
| `GET /v1/pack` | none | `on`, `folder`, `found`, `files`, `matchable`, `systems`, `min_score`, `games` (every game with a title or a hand pick: `system`, `rom`, `title`, `covered`, `rel`, `score`, `how` = rom, auto, picked, none, no-match, no-title) |
| `GET /v1/pack/search` | `q` | `files`: pack files whose name has those words (then the closest names), 40 at most |
| `GET /v1/pack/thumb.jpg` | `file` (a path from `/v1/pack` or search) | a 960 px wide JPEG of it; any other path = 404 |
| `GET /v1/pack/import` | none | the running or last import: `state` (idle, starting, looking, choose, downloading, unpacking, done, failed, cancelled), `url`, `done`/`total` (bytes, or zip entries while unpacking), `mbps`, `name`, `files`, `skipped`, `error`, `choices` (with `choose`: `[{name, mb, url}]`), `on`, `folder`, `imported` (`[{name, files, mb}]`) |
| `POST /v1/pack/import` | `url` (https), `name` (opt, the folder name) | download it in the background and unpack the pictures + videos into `<pack folder>/imported/<name>/` (a .zip, zips one level inside it, or one picture/video). An archive.org item page (`/details/<id>`) with one zip takes it, with more answers `state` = `choose`: POST again with one of `choices`' `url`. `202`; `400` bad link or imports off (`pack.import_max_gb = 0`); `409` one is running |
| `DELETE /v1/pack/import` | none | cancel the running import (`ok` false = none running) |
| `DELETE /v1/pack/imported` | `name` | delete one imported folder; `400` unknown name or an import running |
| `POST /v1/pack/rescan` | none | read the folder again now (it is re-read by itself when a folder in it changes, checked once a minute) |
| `PUT /v1/settings/pack` | `on`, `systems`, `min_score`, `matches` (`{"system/rom": "file" or ""}`) | the whole table (the page's Marquee pack card); the folder is config.toml only |

## Scenes

| Call | Params | Does |
|---|---|---|
| `POST /v1/scene` | `name` | set the idle scene (until the next restart or config reload) |
| `GET /v1/scenes` | none | list scene names found in the art folder |

## Holidays

| Call | Params | Does |
|---|---|---|
| `GET /v1/holidays` | none | `on`, `now` (holiday on today, or null), `preview`, `holidays` (one row each: on, dates, next start/end), `variants` (scenes with a version per holiday) |
| `PUT /v1/settings/holidays` | `on`, `skip` (list), `dates` (`{name: "MM-DD..MM-DD"}`), `custom` (`{id: {title, dates}}`) | the whole table (the page's Holidays card); all defaults = nothing saved |
| `POST /v1/holidays/preview` | `name` (`""` = stop) | play that holiday's scene versions for 10 minutes; dates untouched |

While a holiday is on, every scene `X` plays `X@<holiday>` when that file exists (idle, rotation, cues, widget backgrounds).

## Widgets

A widget = a background (colour/fade, a scene, or a list of scenes) + overlays; docs/CONFIG.md "Widgets".

| Call | Params | Does |
|---|---|---|
| `GET /v1/widgets` | none | `{widgets: [{name, source (config.toml \| page), background (color \| scene \| scenes), color, gradient, direction, scene, scenes, shuffle, still_s, overlays, place}], idle: {scene, widget, rotation}, overlays: [{id, kind, pos, size, color}] (the ones a widget may use), scenes, positions}` |
| `GET /v1/widgets/designs` | none | `{designs: [{name, group, group_title, title, about, needs_weather, widget (a widget table)}], weather_on}`: the ready-made designs |
| `POST /v1/widget` | `name` | show the widget as the idle screen (until the next restart or reload; stops a rotation); `409` unknown |
| `POST /v1/rotation` | none | start the configured idle rotation again (after a hand-picked scene/widget); `409` none set |
| `POST /v1/widgets/preview` | `widget` (a widget table, as in the config), `name` (opt) | show it on the cue layer WITHOUT saving; ends after 10 min, on `DELETE /v1/cue` or a reload; `400` with the config error |
| `POST /v1/widgets/texts` | `widget` (a widget table) | the page's drag editor: `{panel: {width, height}, texts: [{id, text, font, size, x, y, align, text_align}]}`, one per ticked overlay then per item, in draw order; text = what it shows now (clock expanded, a stopped timer as 4:05 left, never empty); nothing goes on the marquee; `400` with the config error |
| `GET /v1/scene-still.jpg?name=` | `name` = a scene | one frame of the scene (1 s in for a video), 960 px wide JPEG, cached by file + mtime; the drag editor's background; open like the screenshot; `404` unknown scene |

`/v1/status` `layers.game` = `{system, rom, how, match (exact, alias, system_pick, system_default, default, idle), shows (system, idle, scene:<n>, widget:<n> or null = its own art)}`. `where` = the layer showing, with a game marquee split into `game` / `system` (what overlays' `on` matches).
`layers.idle` = `{scene, widget, jukebox: {i, of, file, rounds} | null, rotation: {i, of, item, left_s,
paused} | null}`; `layers.cue` also has `widget`, `preview` and `jukebox`.

## Alerts (top layer)

| Call | Params | Does |
|---|---|---|
| `POST /v1/alert` | `name`, `hold` (seconds, opt; none = until cleared) | show `alerts/<name>.*` over everything |
| `DELETE /v1/alert` | none | clear it |

The shutdown screen is an alert: `POST /v1/alert?name=shutdown`.

## Cues (sync)

| Call | Params | Does |
|---|---|---|
| `POST /v1/cue` | `scene` or `widget`, `start_at` (Unix seconds, float, opt), `then` (`idle` \| `hold`, opt), `loop` (bool, opt) | play a scene or a widget on the cue layer, at `start_at` if given. A play-once widget cue with a scene list plays the list once (then = idle: back; hold: the last file stays); a colour widget stays until cleared |
| `DELETE /v1/cue` | none | drop the cue layer |

`start_at` in the past by more than 2 s -> played at once and logged as late. More than 1 h ahead -> `400`.

## Overlays

| Call | Params | Does |
|---|---|---|
| `PUT /v1/overlay/<id>` | `text`, `icon` (opt), `system` + `rom` (opt, game-scoped overlays) | set the text of a config overlay that has `file = true`. No ffmpeg restart |
| `DELETE /v1/overlay/<id>` | none | blank it (empty text) |
| `POST /v1/overlay/<id>/show` | none | switch it on by hand (wins over the preset until the next preset pick) |
| `POST /v1/overlay/<id>/hide` | none | switch it off by hand; its text is kept for when it comes back |
| `POST /v1/overlays/preset` | `name` | switch to a preset from config: exactly its overlays are on, hand picks cleared; `409` unknown name |
| `GET /v1/overlays` | none | `{"preset", "presets", "overlays": [{id, on_layers (after the preset's `layers`), switched_on, by_hand, kind, text, icon, age_s, stale, pos, x, y, size}]}` |

Text is shown as-is (`expansion=none`), max 200 characters, newlines allowed. `icon` is a short name (`a-z 0-9 - _`,
`400` otherwise); if the overlay's `icons` table in config has it, that symbol is drawn before the text (an icon alone
with empty text is fine), else the text shows without one (logged). For a game-scoped overlay (`scope = "game"`) the text is only taken if
`system` + `rom` match what's on screen, otherwise `202` with `"dropped": true`. Show/hide/preset never restart
a playing video and survive a reboot (a preset with `place` moves or `layers` = one overlap switch). v1 can't create or move overlays over the API
(only by picking a preset); that's config (keeps the API small and the
layout in the config file).

`PUT`/`DELETE` answer `409` on the overlay the built-in weather source owns while it is on (`[weather]`,
docs/weather.md): one overlay, one feeder.

## Time + countdowns

| Route | What |
|---|---|
| `GET /v1/time` | `{"zone", "abbr", "setting", "local", "now", "synced": true/false/null, "service", "hide_unsynced", "unsynced_text", "hidden"}` (open to read) |
| `GET /v1/time/sample?format=%-I:%M %p` | `{"sample": "1:05 PM"}`: what a clock format shows now (400 = format not allowed) |
| `GET /v1/time/zones` | `{"zones": [...]}` time zone names the box knows |
| `GET /v1/countdowns` | each countdown overlay: `target` (Unix s), `left_s`, `text` (as drawn now), `started`, `length` |
| `POST /v1/countdown/<id>` | start: `minutes=5` or `seconds=90` (a timer, Reset-able) or `until=YYYY-MM-DD HH:MM` (local) / Unix s; at most a year ahead |
| `POST /v1/countdown/<id>/reset` | the last timer again from the top (409 if it wasn't started with minutes/seconds) |
| `DELETE /v1/countdown/<id>` | stop: a `timer` countdown hides, a dated one goes back to its config date |
| `PUT /v1/settings/time` | page: `{"zone", "hide_unsynced", "unsynced_text"}` saved to the settings file (needs a login or the token) |

`/v1/system` carries the same `time` object; `/metrics` adds `mara_key_clock_synced` (1/0/-1 unknown) and
`mara_key_countdown_seconds{id}`.

## Status and checks

| Call | Answer |
|---|---|
| `GET /v1/status` | JSON below |
| `GET /v1/screenshot.jpg` | what the panel shows right now (JPEG, panel size) |
| `GET /metrics` | Prometheus text (incl. `mara_key_overlay_on{id}`, `mara_key_overlay_age_seconds{id}`, `mara_key_preset{name}`, and with built-in weather on `mara_key_weather_fetches_total`, `_errors_total`, `_ok_age_seconds`); ready-made scrape job, alerts + Grafana dashboard in `examples/monitoring/` |
| `POST /v1/reload` | re-read config + art folder caches (same as `SIGHUP`) |
| `GET /v1/system` | `{cpu_pct (whole box), self_pct, ffmpeg_pct (% of one core), temp_c, cores, load, uptime_s, version, settings_error}`; numbers reused for 2 s |
| `GET /v1/log?n=50` | `{"lines": [...]}`: last lines of the service's own log (max 200) |
| `GET /v1/library` | `{"scenes", "alerts", "systems": {system: game count}}` from the art folder |
| `GET /v1/library/games?system=x` | `{"system", "roms": [...]}` (folder and flat names, `_default` left out) |

## Web page (docs/WEB.md)

`GET /` serves the page, `GET /ui/<file>` its files. Off with `web.enabled = false`.

| Call | Params | Does |
|---|---|---|
| `GET /v1/session` | none | `{password_set, logged_in, token_set}` |
| `POST /v1/login` | `password` | sets the session cookie; `401` wrong, `409` no password set, `429` after 5 wrong in 5 min |
| `POST /v1/logout` | none | drops the session |
| `GET /v1/settings` | none | `{"file", "settings" (the page's overrides), "error" (why they were refused, or null)}` |
| `GET /v1/overlays/editor` | none | `{panel, preset, presets, layer (where now: idle, game, system, cue, alert), where (all places), preview, overlays: [{id, kind, on, on_layers, preset_layers (the picked preset's narrowing or null), switched_on, by_hand, sample (text as it shows now), look (font, size, color, pos, margin, x, y, shadow, box, on), moved_by_preset, base (config.toml look), saved (the page's edits)}]}` |
| `GET /v1/fonts` | none | `{"fonts": [{"path", "name"}]}`: fonts the editor may pick |
| `POST /v1/overlays/preview` | `overlays` (`{id: {edits}}`, all of them) | show these overlay edits on the marquee WITHOUT saving; ends after 10 min, on `DELETE`, a save or a reload. Same checks as a save (`400`) |
| `DELETE /v1/overlays/preview` | none | back to the saved look |
| `PUT /v1/settings/overlays` | `overlays` (`{id: {edits}}`) | save: replaces the settings file's `[overlays]` (an id left out or empty = back to config.toml) + reload |
| `PUT /v1/settings/idle` | one of `scene`, `widget`, `rotation` (`[{scene or widget, s}]`) | save the idle screen to settings.toml (survives a restart) + reload; the other two are switched off. `409` unknown scene/widget, `400` bad rotation |
| `PUT /v1/settings/widgets/<name>` | `widget` (a widget table) | save a widget (replaces config.toml's of that name whole) + reload; `400` with the config error |
| `DELETE /v1/settings/widgets/<name>` | none | remove the page's widget (config.toml's of that name comes back); `400` while the idle screen or rotation uses it, `404` not a page widget |
| `GET /v1/settings/forms` | none | the settings forms: `{forms: [{section, title, help, fields: [{key, type (int, bool, choice, color, text, alert, aliases), label, help, min/max/choices, restart, value (in use), base (config.toml), page (the page's, or null)}]}], alerts}` |
| `PUT /v1/settings/form/<section>` | `{key: value}` or `{key: null}` | save one form (panel, output, game, compat, shutdown, fallback): a value = set on the page, `null` = back to config.toml; checked + reload. `400` for a key the page may not set (e.g. `output.ffmpeg`, `panel.device`) or a bad value; `"restart": [keys]` in the answer when one only applies after a restart (`compat.port`) |
| `DELETE /v1/settings` | none | Reset page changes: snapshot, then remove settings.toml + reload. `{ok, id, snapshot}` |
| `POST /v1/settings/reset-defaults` | `own_art` (opt, default true; false = only the default art) | Reset to defaults: snapshot (settings.toml + overlay picks), then settings.toml = `[base] defaults = true` (docs/CONFIG.md "Defaults mode"), reload, first preset, no hand picks. `{ok, id, snapshot}`; `409` when the stock config can't be used |
| `GET /v1/settings/snapshots` | none | `{defaults_mode, own_art, keep (sections kept in defaults mode), snapshots: [{name, time, why, defaults, own_art, sections, ok}]}`, newest first |
| `POST /v1/settings/restore` | `name` (a snapshot) | snapshot what is there now, then put that snapshot's settings + overlay picks back + reload. `400` bad/unknown name, `409` it doesn't fit config.toml now |
| `GET /setup` | none | the setup page (WEB.md "Setup") |
| `GET /v1/setup` | none | `{password_set, logged_in, url (this marquee as the browser reached it), kit, time: {zone, synced}, idle, weather, cabinet: {at, from, what, ago_s} or null}`: `cabinet` = the last hook call from something other than the page (`/v1/game/*`, `/v1/idle`, `/v1/cue`, Pixelcade routes) |
| `GET /setup/batocera.sh` | none | a shell script for the cabinet: fetches the kit and runs its `install.sh` with this marquee's address. `curl -s http://<marquee>:8090/setup/batocera.sh \| sh -s -- [--hiscore] [--islands]`, or `\| sh -s -- uninstall` |
| `GET /setup/batocera.tar` | none | the Batocera kit (`integrations/batocera` + `hiscore.py`), `.tar.gz` |
| `POST /v1/settings/cabinet` | `host`, `user` (default root), `password`, `url` (opt, default the page's address), `hiscore`, `islands` (bool), `action` (`install` \| `uninstall`) | the marquee installs (or removes) the kit on the cabinet over ssh; the password is used for this one login (never stored or logged). `{ok, output}`; `502` with the cabinet's answer when it failed (wrong password, unreachable), `409` while one runs |

**Who may do what:** reading (`GET` status, screenshot, library, system, log, overlays, session, settings) is open on
the LAN whenever the page is on. Settings need a login or `api.token`, never just "no token set". Other changes need
`api.token` when one is set (a login counts too); with no token they stay open, as before. A logged-in page sends
`X-Mara-Key: page` on every change.

```json
{
  "version": "0.1.0",
  "uptime_s": 5231,
  "layer": "game",
  "showing": {"kind": "still", "file": "fbneo/tempest.jpg", "since": 1765500000.1},
  "layers": {
    "alert": null,
    "cue": null,
    "game": {"system": "fbneo", "rom": "tempest", "how": "start", "match": "exact"},
    "idle": {"scene": "default"}
  },
  "pending_select": null,
  "renderer": {"pid": 812, "fps": 1, "restarts": 0},
  "weather": {"provider": "open-meteo", "overlay": "weather", "refresh_min": 15,
              "credit": "Weather data by Open-Meteo.com (CC BY 4.0)",
              "reading": {"temp": -3, "unit": "C", "icon": "snowy", "day": true, "text": "-3°"},
              "ok_at": 1765500000, "error": null, "error_at": null, "next_at": 1765500900,
              "fetches": 12, "errors": 0}
}
```

`weather` is `{"provider": ""}` while the built-in source is off. It never holds the location or the contact.

Metrics (all prefixed `mara_key_`): `up`, `info{version}`, `layer{layer}` (1 for the active one), `switches_total`,
`lookup_total{result="exact|alias|system_default|idle"}`, `renderer_restarts_total`, `renderer_fallback` (1 while on the
built-in card), `cue_late_seconds` (last cue).

## Art (uploads, missing marquees)

Uploads go only to `art.uploads` (docs/CONFIG.md "Art folder"); hand-placed art in `art.root` is read-only here.
Changes need a login or `api.token`, like settings.

| Call | Params | Does |
|---|---|---|
| `GET /v1/art` | none | `{uploads: {folder, enabled, writable, max_mb, free_mb, extensions, fix}, root, items: [{folder (scenes, alerts or a system), name, file, rel, size, kind, uploaded, where (upload, art folder or default), hidden_by ("<where> <rel>" of the file used instead)}], defaults (the default-art folder), defaults_mode}`. Order: uploads, art folder, default art (default art first in defaults mode) |
| `POST /v1/art/upload` | query `folder`, `name`, `ext`, `replace=1`; the body is the file itself (`Content-Length` needed) | stream it to the upload folder; it must decode as a picture or video (one frame through ffmpeg). `201` `{rel, kind, size, replaced}`; `409` name already uploaded (send `replace=1`) or another upload running; `413` over `art.max_upload_mb`; `415` not a picture/video; `507` disk full; `409` folder not writable (run install.sh). One upload at a time. |
| `POST /v1/art/rename` | `file` (`folder/name.ext`), `name`, `folder` (optional: move to another system) | uploads only; `409` the new name is taken |
| `DELETE /v1/art/file` | `file` | delete an upload (`404` for hand-placed art) |
| `GET /v1/art/missing` | none | `{games: [{system, rom, count, first, last, match, now, shows}]}`: games asked for with no own marquee, most asked first; `shows` = the default it falls back to |
| `GET /v1/art/defaults` | none | `{default, page_default, defaults_page, systems: [{id, name, kind, sub, pick, picture (has its own _default)}], scenes, widgets, known}`: the Defaults tab. Save with `PUT /v1/settings/form/game` `{"default": "system"}` / `{"defaults": {"snes": "scene:x"}}` (null = back to config.toml) |
| `DELETE /v1/art/missing` | `system` + `rom`, or none = all | drop from the list |

```sh
curl -X POST -H "Authorization: Bearer $TOKEN" --data-binary @sf2.png \
  "http://marquee:8090/v1/art/upload?folder=fbneo&name=sf2&ext=png"
```

## Hook examples

```bash
M=http://mara:8090
curl -s -m 2 -X POST "$M/v1/game/select?system=fbneo&rom=pbobbl2n"   # list hover (no own debounce needed)
curl -s -m 2 -X POST "$M/v1/game/start?system=nes&rom=Duck%20Hunt%20(World)"
curl -s -m 2 -X POST "$M/v1/idle"                                    # back to the scene
curl -s -m 2 -X POST "$M/v1/alert?name=shutdown"
curl -s -m 2 -X POST "$M/v1/cue" -d '{"scene":"outside-room-3","start_at":1765500001.0}'
curl -s -m 2 -X PUT  "$M/v1/overlay/note" -d '{"text":"Back in 5"}'
curl -s -m 2 -X POST "$M/v1/overlays/preset?name=clock-weather"      # pick what shows
curl -s -m 2 -X POST "$M/v1/overlay/weather/hide"
curl -s -m 2 -X PUT  "$M/v1/overlay/weather" -d '{"icon":"snowy","text":"-3°"}'               # weather feeder (docs/weather.md)
curl -s -m 2 -X PUT  "$M/v1/overlay/hiscore" -d '{"system":"fbneo","rom":"tempest","text":"HI-SCORE  1,204,330  AAA"}'   # feeders/hiscore
```

## Pixelcade-compatible routes

So existing Pixelcade hooks work unchanged. Plain `GET`s, no auth even with a token set (the stock
hooks can't send one; config `compat.enabled = false` turns them off). Served on the native port **and**, when
`compat.port` is set, on a second port: `8080` once the stock player is switched off, because stock hooks have
`:8080` written into them.

| Stock route | Mara Key does |
|---|---|
| `GET /arcade/stream/<system>/<rom>` | `game/start` (same lookup, flat + folder names, aliases) |
| `GET /arcade/stream/<system>/<rom>?novideo` | same, but prefers a still over a video when both exist |
| `GET /arcade/stream/default/<name>` | `scenes/<name>` if it exists, else `alerts/<name>` as an alert (no hold) |
| `GET /slideshow/start` (any params) | `idle` (back to the idle scene) |
| `GET /slideshow/stop` | nothing to stop; answers OK (stock hooks call it before every stream) |
| `GET /slideshow/status` | `{"running": true}` while the idle layer is on screen, else `false` |
| `GET /v2/info` | `{"name": "Mara Key", "version": "..."}` (hooks use it as a ping) |
| anything else from the stock API | `501` with `{"ok": false, "error": "not supported by Mara Key"}`, logged once per route |

Answers are small JSON in the same rough shape hooks check for (`"running":true` etc.); no stock text, art or
settings. The routes above are the ones the stock frontend hooks call (checked against real hooks, route names only).

## Versioning

`/v1` only grows (new optional params, new routes). Anything that would break a hook = `/v2`, with `/v1` kept.
