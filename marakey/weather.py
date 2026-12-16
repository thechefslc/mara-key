"""Built-in weather source: Mara Key fetches the weather itself and feeds it into a fed overlay, through the
same path as PUT /v1/overlay/<id> (so max_age, icons and stale-hiding work unchanged). Docs: docs/weather.md.

Off by default: with weather.provider = "" nothing is ever sent anywhere. Providers:
  open-meteo  https://api.open-meteo.com  (open source, no key; free tier is for non-commercial use)
  met-norway  https://api.met.no          (any use; needs a contact in the User-Agent + its terms accepted)
Hosts are fixed, HTTPS only, no redirects followed, the answer is read as numbers + a known code (never shown raw).
Condition -> the Home Assistant weather state names, mapped the way HA's own integrations do, so the `icons` tables
made for HA keep working and both sources show the same symbol.

Stdlib only. One thread, one request per refresh, backoff on errors; it sleeps when the source is off.
"""

import email.utils
import json
import logging
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import __version__

log = logging.getLogger("marakey.weather")

PROVIDERS = ("open-meteo", "met-norway")
CREDIT = {"open-meteo": "Weather data by Open-Meteo.com (CC BY 4.0)",
          "met-norway": "Weather data from MET Norway, met.no (CC BY 4.0)"}
OPEN_METEO = "https://api.open-meteo.com/v1/forecast"
MET_NORWAY = "https://api.met.no/weatherapi/locationforecast/2.0/compact"
TIMEOUT = 10
MAX_BYTES = 2 * 1024 * 1024
BACKOFF_FIRST = 60          # s after the first failure, doubling, capped at the refresh time

# WMO weather code -> HA state, as HA's open_meteo integration (2026.11) maps it; 0/1 at night -> clear-night (ours)
WMO = {0: "sunny", 1: "sunny", 2: "partlycloudy", 3: "cloudy", 45: "fog", 48: "fog",
       51: "rainy", 53: "rainy", 55: "rainy", 56: "rainy", 57: "rainy", 61: "rainy", 63: "rainy", 65: "pouring",
       66: "rainy", 67: "pouring", 71: "snowy", 73: "snowy", 75: "snowy", 77: "snowy", 80: "rainy", 81: "rainy",
       82: "pouring", 85: "snowy", 86: "snowy", 95: "lightning", 96: "lightning", 99: "lightning"}
SYMBOL = re.compile(r"[a-z]{2,40}(_(day|night|polartwilight))?")


class WeatherError(Exception):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None   # a redirect is an error: the host is fixed


_opener = urllib.request.build_opener(NoRedirect)


def http_get(url, headers, timeout=TIMEOUT):
    """(status, headers, body bytes). 304 comes back as a status, everything else not 200 raises WeatherError.
    Messages never contain the URL (it holds the location)."""
    if not url.startswith("https://"):
        raise WeatherError("refusing a non-HTTPS URL")
    req = urllib.request.Request(url, headers=headers)
    try:
        with _opener.open(req, timeout=timeout) as r:
            body = r.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES:
                raise WeatherError("answer too big")
            return r.status, r.headers, body
    except urllib.error.HTTPError as e:
        if e.code == 304:
            return 304, e.headers, b""
        raise WeatherError(f"HTTP {e.code}") from None
    except (urllib.error.URLError, OSError) as e:
        reason = getattr(e, "reason", e)
        raise WeatherError(f"network: {reason}") from None


def _num(v, lo, hi, what):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
        raise WeatherError(f"bad {what} in the answer")
    return float(v)


def wmo_icon(code, day):
    icon = WMO.get(code)
    if icon == "sunny" and not day:
        return "clear-night"
    return icon


def met_icon(symbol):
    """MET Norway symbol_code -> (HA state, day). Same result as HA's met integration's CONDITIONS_MAP."""
    if not isinstance(symbol, str) or not SYMBOL.fullmatch(symbol):
        return None, True
    base, _, part = symbol.partition("_")
    day = part != "night"
    if "thunder" in base:
        return "lightning-rainy", day
    if base == "clearsky":
        return ("sunny" if day else "clear-night"), day
    if base in ("fair", "partlycloudy"):
        return "partlycloudy", day
    if base in ("cloudy", "fog"):
        return base, day
    if "sleet" in base:
        return "snowy-rainy", day
    if "snow" in base:
        return "snowy", day
    if base.startswith("heavyrain"):
        return "pouring", day
    if "rain" in base:
        return "rainy", day
    return None, day


def parse_open_meteo(body):
    try:
        cur = json.loads(body)["current"]
    except (ValueError, KeyError, TypeError):
        raise WeatherError("unexpected answer") from None
    if not isinstance(cur, dict):
        raise WeatherError("unexpected answer")
    temp = _num(cur.get("temperature_2m"), -100, 70, "temperature")
    code, day = cur.get("weather_code"), cur.get("is_day")
    day = day != 0
    icon = wmo_icon(code, day) if isinstance(code, int) and not isinstance(code, bool) else None
    return {"temp_c": temp, "icon": icon, "day": day}


def parse_met(body, now=None):
    now = time.time() if now is None else now
    try:
        series = json.loads(body)["properties"]["timeseries"]
    except (ValueError, KeyError, TypeError):
        raise WeatherError("unexpected answer") from None
    if not isinstance(series, list) or not series:
        raise WeatherError("unexpected answer")
    pick = series[0]
    for entry in series:   # the latest step that has started (the list starts at the current hour)
        try:
            t = email.utils.parsedate_to_datetime(_rfc(entry["time"])).timestamp()
        except (KeyError, TypeError, ValueError):
            continue
        if t > now:
            break
        pick = entry
    try:
        data = pick["data"]
        temp = _num(data["instant"]["details"]["air_temperature"], -100, 70, "temperature")
    except (KeyError, TypeError):
        raise WeatherError("unexpected answer") from None
    symbol = None
    for k in ("next_1_hours", "next_6_hours"):
        s = (data.get(k) or {}).get("summary") or {}
        if isinstance(s, dict) and s.get("symbol_code"):
            symbol = s["symbol_code"]
            break
    icon, day = met_icon(symbol)
    return {"temp_c": temp, "icon": icon, "day": day}


def _day(t, offset=None):
    """'YYYY-MM-DD' of a Unix time: in the box's own time zone, or at a fixed UTC offset (Open-Meteo's)."""
    tm = time.gmtime(t + offset) if offset is not None else time.localtime(t)
    return time.strftime("%Y-%m-%d", tm)


def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def forecast_open_meteo(body):
    """{"hourly": [{t, temp_c, icon}], "daily": [{date, hi_c, lo_c, icon}]} from an Open-Meteo answer (asked with
    timeformat=unixtime, timezone=auto: daily rows are the location's own days). Bad rows are skipped."""
    try:
        d = json.loads(body)
        h, dl = d.get("hourly") or {}, d.get("daily") or {}
        off = d.get("utc_offset_seconds", 0)
        off = off if _int(off) and abs(off) <= 14 * 3600 else 0
    except (ValueError, AttributeError):
        raise WeatherError("unexpected answer") from None
    hourly, daily = [], []
    for t, temp, code, isday in zip(h.get("time") or [], h.get("temperature_2m") or [], h.get("weather_code") or [],
                                    h.get("is_day") or []):
        try:
            if _int(t) and _int(code):
                hourly.append({"t": t, "temp_c": _num(temp, -100, 70, "temperature"), "icon": wmo_icon(code, isday != 0)})
        except WeatherError:
            continue
    for t, code, hi, lo in zip(dl.get("time") or [], dl.get("weather_code") or [], dl.get("temperature_2m_max") or [],
                               dl.get("temperature_2m_min") or []):
        try:
            if _int(t) and _int(code):
                daily.append({"date": _day(t, off), "hi_c": _num(hi, -100, 70, "temperature"),
                              "lo_c": _num(lo, -100, 70, "temperature"), "icon": wmo_icon(code, True)})
        except WeatherError:
            continue
    return {"hourly": hourly, "daily": daily}


def forecast_met(body):
    """The same from a MET Norway answer (hourly for ~2.5 days, then 6-hourly): hourly = every step with its symbol;
    daily = per day in the box's time zone, high/low of the steps' temperatures, the symbol of the step nearest
    noon (its next 6 hours). A last day with fewer than 3 steps (only its first hours) is left out."""
    try:
        series = json.loads(body)["properties"]["timeseries"]
    except (ValueError, KeyError, TypeError):
        raise WeatherError("unexpected answer") from None
    hourly, days = [], {}
    for entry in series if isinstance(series, list) else []:
        try:
            t = email.utils.parsedate_to_datetime(_rfc(entry["time"])).timestamp()
            data = entry["data"]
            temp = _num(data["instant"]["details"]["air_temperature"], -100, 70, "temperature")
        except (KeyError, TypeError, ValueError, WeatherError):
            continue
        s1 = ((data.get("next_1_hours") or {}).get("summary") or {}).get("symbol_code")
        s6 = ((data.get("next_6_hours") or {}).get("summary") or {}).get("symbol_code")
        icon, _ = met_icon(s1 or s6)
        hourly.append({"t": int(t), "temp_c": temp, "icon": icon})
        day = days.setdefault(_day(t), {"temps": [], "noon": None})
        day["temps"].append(temp)
        hour = time.localtime(t).tm_hour + time.localtime(t).tm_min / 60
        if s6 or s1:
            dist = abs(hour - 12)
            if day["noon"] is None or dist < day["noon"][0]:
                day["noon"] = (dist, met_icon(s6 or s1)[0])
    daily = [{"date": k, "hi_c": max(v["temps"]), "lo_c": min(v["temps"]), "icon": v["noon"][1] if v["noon"] else None}
             for k, v in sorted(days.items())]
    if daily and len(days[daily[-1]["date"]]["temps"]) < 3:
        daily.pop()
    return {"hourly": hourly, "daily": daily}


def _rfc(iso):
    """'2030-12-13T18:00:00Z' -> RFC 2822 for email.utils (stdlib, no fromisoformat 'Z' worries)."""
    if not isinstance(iso, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", iso):
        raise ValueError(iso)
    d, t = iso[:-1].split("T")
    y, m, dd = d.split("-")
    month = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")[int(m) - 1]
    return f"{dd} {month} {y} {t} +0000"


def render(w, reading):
    t = reading["temp_c"] * 9 / 5 + 32 if w["units"] == "f" else reading["temp_c"]
    return w["template"].format(temp=int(round(t)), unit=w["units"].upper())


class WeatherSource:
    """Runs the built-in source. on_reading(overlay_id, text, icon) is called from this thread on each new reading.
    get = http_get by default (tests pass their own)."""

    def __init__(self, cfg, on_reading, get=None, clock=time.time):
        self.on_reading = on_reading
        self.get = get or http_get
        self.clock = clock
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._quit = False
        self._thread = None
        self.w = None
        self._reset(cfg["weather"])

    def _reset(self, w):
        self.w = dict(w)
        self.next_at = 0.0
        self.fails = 0
        self.last = None          # {"temp", "icon", "day", "text"} of the last good reading
        self.forecast = None      # {"hourly": [...], "daily": [...]} from the same answer (temperatures in °C)
        self.ok_at = None
        self.error = None
        self.error_at = None
        self.fetches = 0
        self.errors = 0
        self.not_modified = 0
        self._modified = None     # met-norway: Last-Modified, sent back as If-Modified-Since
        self._body = None         # met-norway: last body (reused on 304)

    # -- other threads ------------------------------------------------------------------------------------------------

    def start(self):
        self._thread = threading.Thread(target=self._run, name="weather", daemon=True)
        self._thread.start()

    def stop(self):
        self._quit = True
        self._wake.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=TIMEOUT + 2)

    def reconfigure(self, cfg):
        with self._lock:
            if cfg["weather"] != self.w:
                self._reset(cfg["weather"])
                self._wake.set()

    def status(self):
        """Public (GET /v1/status): never the location or the contact."""
        with self._lock:
            w = self.w
            if not w["provider"]:
                return {"provider": ""}
            return {"provider": w["provider"], "overlay": w["overlay"], "refresh_min": w["refresh_min"],
                    "credit": CREDIT[w["provider"]], "reading": dict(self.last) if self.last else None,
                    "ok_at": self.ok_at, "error": self.error, "error_at": self.error_at,
                    "next_at": round(self.next_at) if self.next_at else None,
                    "fetches": self.fetches, "errors": self.errors,
                    "forecast": None if not self.forecast else {"days": len(self.forecast["daily"]),
                                                                "hours": len(self.forecast["hourly"])}}

    # -- the thread ---------------------------------------------------------------------------------------------------

    def _run(self):
        while not self._quit:
            with self._lock:
                provider, wait = self.w["provider"], self.next_at - self.clock()
            if not provider:
                self._wake.wait()
            elif wait > 0:
                self._wake.wait(wait)
            else:
                self.poll()
                continue
            self._wake.clear()

    def poll(self):
        """One fetch now (the thread calls it when due; tests call it straight)."""
        with self._lock:
            w, now = dict(self.w), self.clock()
            modified, body = self._modified, self._body
        refresh = w["refresh_min"] * 60
        try:
            if w["provider"] == "open-meteo":
                reading, forecast = self._open_meteo(w)
                expires, new_mod, new_body = None, None, None
            else:
                reading, expires, new_mod, new_body = self._met(w, modified, body, now)
                forecast = forecast_met(new_body if new_body is not None else body)
            text = render(w, reading)
        except WeatherError as e:
            with self._lock:
                if w != self.w:
                    return
                self.fails += 1
                self.errors += 1
                self.fetches += 1
                self.error, self.error_at = str(e), round(now)
                self.next_at = now + min(refresh, BACKOFF_FIRST * 2 ** (self.fails - 1))
            log.warning("weather (%s): %s; next try in %d s", w["provider"], e, self.next_at - now)
            return
        with self._lock:
            if w != self.w:
                return        # config changed while we fetched: drop this one
            self.fails = 0
            self.fetches += 1
            self.ok_at, self.error = round(now), None
            self.next_at = max(now + refresh, expires or 0)
            if new_body is not None:
                self._modified, self._body = new_mod, new_body
            self.last = {"temp": int(round(reading["temp_c"] * 9 / 5 + 32 if w["units"] == "f" else reading["temp_c"])),
                         "unit": w["units"].upper(), "icon": reading["icon"], "day": reading["day"], "text": text}
            self.forecast = dict(forecast, now=dict(reading))
        if not self._quit:
            self.on_reading(w["overlay"], text, reading["icon"], self.forecast)

    def _ua(self, w):
        ua = f"MaraKey/{__version__} (marquee player)"
        return f"{ua} {w['contact']}" if w["contact"] else ua

    def _open_meteo(self, w):
        q = urllib.parse.urlencode({"latitude": f"{w['latitude']:.4f}", "longitude": f"{w['longitude']:.4f}",
                                    "current": "temperature_2m,weather_code,is_day",
                                    "hourly": "temperature_2m,weather_code,is_day",
                                    "daily": "weather_code,temperature_2m_max,temperature_2m_min",
                                    "forecast_days": 7, "temperature_unit": "celsius",
                                    "timeformat": "unixtime", "timezone": "auto"})
        _status, _h, body = self.get(f"{OPEN_METEO}?{q}", {"User-Agent": self._ua(w), "Accept": "application/json"})
        return parse_open_meteo(body), forecast_open_meteo(body)

    def _met(self, w, modified, body, now):
        q = urllib.parse.urlencode({"lat": f"{w['latitude']:.4f}", "lon": f"{w['longitude']:.4f}"})
        headers = {"User-Agent": self._ua(w), "Accept": "application/json"}
        if modified and body:
            headers["If-Modified-Since"] = modified
        status, h, new = self.get(f"{MET_NORWAY}?{q}", headers)
        if status == 304:
            if not body:
                raise WeatherError("304 without a saved answer")
            with self._lock:
                self.not_modified += 1
            new, mod = body, modified
        else:
            mod = h.get("Last-Modified") if h else None
        expires = None
        try:
            if h and h.get("Expires"):
                expires = email.utils.parsedate_to_datetime(h["Expires"]).timestamp()
        except (TypeError, ValueError):
            pass
        if expires is not None and expires > now + 6 * 3600:
            expires = None   # nonsense: don't go quiet for longer than refresh would anyway
        return parse_met(new, now), expires, mod, new
