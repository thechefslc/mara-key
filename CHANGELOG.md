# Changelog

Versions follow [semantic versioning](https://semver.org/): while Mara Key is 0.x, a new feature release bumps the
middle number (0.5.0), a fix-only release the last one (0.4.1). Between releases the code says `X.Y.Z.dev0` (the next
release). The HTTP API has its own version (`/v1`, see docs/API.md): it only grows, nothing a hook uses breaks.

## 0.4.1

- Fix: the text console's cursor could show as a small block on top of still pictures. `install.sh` now switches it off
  (a small service, `mara-key-console`); for the container there's a one-line host setting (docs/CONTAINER.md).
- Fix: a panel setting bigger than the real screen gave a cryptic ffmpeg error instead of the live view. The log and the
  page now say what's wrong and both sizes.
- README: how to install it with Docker, and screenshots.

## 0.4.0

First public release.

- **Player:** idle scenes (video or picture), game and system marquees, alerts and timed cues, straight to the
  framebuffer with ffmpeg. Starts by itself on boot.
- **Overlays and widgets:** clocks, dates, countdowns, weather with forecasts, high scores and your own text; presets,
  14 ready-made widget designs, and an idle rotation that takes turns.
- **Built-in weather** from Open-Meteo or MET Norway. Off until you turn it on.
- **Web page:** live view, drag editors for overlays and widgets, art uploads, a list of games with no marquee, every
  setting as a form, a setup page, and reset to defaults with a way back.
- **Marquee packs:** use a pack you have, matched by game title or rom name; import one from a download link.
- **Holidays:** small seasonal touches on the default art, switched by date, plus your own holidays.
- **Default art:** four animated island scenes, system marquees, alert cards and widget backgrounds.
- **Batocera kit:** one command for the hooks; high-score reader, two EmulationStation themes and matching
  screensaver videos if you want them.
- **Pixelcade URLs** answered, so existing hooks keep working.
- **Install** on Debian-style Linux with systemd, or as a container (arm64 and amd64).
- **Monitoring:** Prometheus metrics, sample alert rules and a Grafana dashboard.

Known limits: made and tested on a 1920x360 panel, and a cabinet PC's own second monitor isn't supported yet
(README, "Will it work on my screen?").
