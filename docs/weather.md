# Weather on the marquee

Weather is a **fed overlay** (`file = true`): a line of text with an icon in front. It gets there one of two ways:

- **Built-in**: Mara Key fetches it itself from Open-Meteo or MET Norway. Set it up in `config.toml`,
  nothing else to run. Below.
- **Pushed from outside**: Home Assistant, a script, anything that can send
  `PUT http://<marquee>:8090/v1/overlay/weather {"icon": "snowy", "text": "-3°"}`. Further down.

Either way the same rules apply: `icon` is a name from the overlay's `icons` table (the example config maps all 15
Home Assistant weather states, `sunny`, `clear-night`, `partlycloudy`, `cloudy`, `fog`, `rainy`, `pouring`, `snowy`,
`snowy-rainy`, `hail`, `lightning`, `lightning-rainy`, `windy`, `windy-variant`, `exceptional`, to symbols DejaVu
Sans has: ☀ ☾ ☁ ≋ ☂ ❄ ⚡); `max_age = 3600` hides it when no update came for an hour, so dead weather never stays up;
it shows when the overlay is switched on (example preset `clock-weather`: `POST /v1/overlays/preset?name=clock-weather`).

## Built-in

Off by default: with no `[weather] provider`, Mara Key never contacts anyone. Turn it on in `config.toml`
(the web page can't set it, so your location stays in that one file):

```toml
[weather]
provider = "open-meteo"      # or "met-norway"
overlay = "weather"          # the fed overlay it writes into
latitude = 20.05             # Tortuga: put your own location here (4 decimals are used, ~10 m)
longitude = -72.78
units = "c"                  # c | f
refresh_min = 15             # 5..360
template = "{temp}°"         # {temp} = whole degrees, {unit} = C or F, e.g. "{temp}°{unit}"
```

Then `sudo systemctl reload mara-key` (or `POST /v1/reload`). The page's status card shows the last reading, how
old it is, the last error, and the data credit.

**Which provider:**

| | Open-Meteo | MET Norway |
|---|---|---|
| Who | open-source weather API (server code is AGPL, you can run your own) | Norwegian Meteorological Institute |
| Cost | free for **non-commercial** use (a home arcade is fine); a business needs their paid plan | free for any use |
| You set | nothing extra | `contact` + `terms_accepted` (below) |
| Data | blends national weather models; current values are model output, not a station | its own forecast model (very good in the Nordics, fine worldwide) |

MET Norway asks every program to say who runs it, so set `contact` to your email address or web site (it goes in
the User-Agent of each request, nowhere else), and read their [terms of service](https://api.met.no/doc/TermsOfService)
yourself, then:

```toml
provider = "met-norway"
contact = "you@example.com"
terms_accepted = true        # you read https://api.met.no/doc/TermsOfService
```

Mara Key refuses to start the source until both are set. It also follows their caching rules: it never asks again
before the answer's `Expires` time and sends `If-Modified-Since`.

**How it behaves:**

- One HTTPS request per refresh to a fixed host (`api.open-meteo.com` or `api.met.no`), 10 s timeout, redirects
  refused. The answer is read as a number and a known condition code: nothing from it is shown as-is.
- Conditions are mapped to the Home Assistant names the same way HA's own Open-Meteo and Met.no integrations do, so
  the built-in source and HA show the same symbol. (One difference on purpose: Open-Meteo's clear sky at night is
  `clear-night`, HA shows `sunny`.)
- A failed fetch keeps the last value up (it still hides at `max_age`) and tries again after 1, 2, 4 ... minutes, at
  most `refresh_min` apart.
- While the built-in source owns an overlay, `PUT`/`DELETE /v1/overlay/<id>` on it answers `409`: one overlay, one
  feeder. To compare with Home Assistant, give the built-in source its own overlay (e.g. `weather-builtin`, not in
  any preset) and read both in `GET /v1/status` (`weather.reading`) and `GET /v1/overlays`.
- `/metrics`: `mara_key_weather_fetches_total`, `mara_key_weather_errors_total`, `mara_key_weather_ok_age_seconds`.
- `GET /v1/status` (open to read) has a `weather` block: provider, overlay, reading, ok/error times, credit. Never
  the location or the contact.

**Credit:** both providers publish their data under CC BY 4.0, which asks for a credit where the data is shown. The
web page's status card shows it ("Weather data by Open-Meteo.com" / "from MET Norway, met.no"). The marquee
itself has no room for it; if you show the marquee somewhere public, credit the provider nearby.

### Forecast

The same answer carries the forecast: MET Norway's has hourly steps for about 2.5 days and 6-hourly ones after
(about 9 days), Open-Meteo is asked for 7 days hourly + daily in the same request. Mara Key keeps it in memory (never
on disk, never in status: only counts, `forecast: {days, hours}`) and `forecast` overlays draw from it (CONFIG.md
"Forecast overlays"). Daily highs/lows from MET Norway are the highest/lowest of that day's steps (today: from now
on); the day's symbol is the one for the 6 hours around noon.

## Pushed from outside: Home Assistant

Set no `[weather] provider` (or point it at another overlay), then:

HA already has a forecast (`weather.home` is the default met.no one). Add to a package or `configuration.yaml`,
change the address, restart HA once (new `rest_command`):

```yaml
rest_command:
  marquee_weather:
    url: http://MARQUEE-ADDRESS:8090/v1/overlay/weather
    method: PUT
    content_type: application/json
    timeout: 5
    payload: >-
      {{ {"icon": states('weather.home'),
          "text": (state_attr('weather.home', 'temperature') | float(0) | round(0) | int) ~ "°"} | to_json }}

automation:
  - id: marquee_weather
    alias: Marquee weather
    mode: restart
    triggers:
      - trigger: time_pattern
        minutes: "/15"
      - trigger: state
        entity_id: weather.home
    conditions:
      - "{{ states('weather.home') not in ['unavailable', 'unknown'] }}"
    actions:
      - action: rest_command.marquee_weather
        continue_on_error: true
```

The state names are sent as-is, so they match the example `icons` table. If your marquee is only on now and then,
add a condition on its power switch and a trigger a minute or two after it turns on.
