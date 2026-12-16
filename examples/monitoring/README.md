# Monitoring Mara Key (Prometheus + Grafana)

Mara Key serves Prometheus metrics at `GET /metrics` on its API port (8090). No login is needed for it, even with
`api.token` set. The full list is in [docs/API.md](../../docs/API.md); all names start with `mara_key_`.

| File | What |
|---|---|
| `prometheus-scrape.yml` | scrape job to paste into `prometheus.yml` (change the address) |
| `mara-key-alerts.yml` | alert rules: player down, stuck on the fallback card, renderer restart loop, weather stale, clock not synced |
| `mara-key-dashboard.json` | Grafana dashboard: Dashboards, New, Import, upload the file, pick your Prometheus |

The dashboard has a **Marquee** picker at the top (the `instance` label), so one dashboard covers several boxes.

## What the panels and alerts watch

- **On screen now**: the layer showing (`idle` scenes, `game`, `cue`, `alert`).
- **Fallback card** (`mara_key_renderer_fallback`): 1 while the renderer has given up on a scene and drawn its
  built-in card. Alert after 10 minutes.
- **Restarts** (`mara_key_renderer_restarts_total`): ffmpeg died and was started again. Normally 0; more than 5 in
  30 minutes alerts.
- **Clock synced** (`mara_key_clock_synced`): 1 synced, 0 not, -1 unknown. Boxes with no battery clock show 0 for a
  few minutes after boot; the alert waits 30 minutes.
- **Weather last good** (`mara_key_weather_ok_age_seconds`): only there with the built-in weather source on. Alert
  after 3 hours without a good reading.
- **Switches / game lookups per hour**: how busy the marquee is, and how games found their picture (`exact`,
  `alias`, `system_default`, `idle`). Many `idle` or `system_default` lookups = marquees worth adding (config page,
  Art, Missing).
- **Feed age**: seconds since each fed overlay (one pushed by a script or home automation) got new text.

If you can't scrape the box directly (firewall, or it is only on now and then), you can also copy `/metrics` into
node_exporter's textfile collector with a timer (`curl -sf` it to a temp file, then rename it to `mara_key.prom`, so node_exporter never reads half a file); then
point the dashboard queries at that job instead.
