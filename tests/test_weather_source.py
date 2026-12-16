"""Built-in weather source: provider parsing, HA icon mapping, config checks, fetch timing, director wiring.
Never touches the network: every test passes its own `get`."""

import json
import os
import tempfile
import time
import unittest

from marakey import config, weather
from marakey.api import App, ApiError
from marakey.director import Director
from tests.test_api import FakeRenderer, touch
from tests.test_overlays import read

OVERLAY = '''
[[overlay]]
id = "weather"
file = true
max_age = 3600
on = ["idle"]
[overlay.icons]
snowy = "❄"
sunny = "☀"
clear-night = "☾"
'''

OM_BODY = json.dumps({"current": {"time": "2030-12-13T18:00", "temperature_2m": -2.6, "weather_code": 73,
                                  "is_day": 1}}).encode()


def met_body(*steps):
    """steps: (iso time, temp, symbol)"""
    return json.dumps({"properties": {"timeseries": [
        {"time": t, "data": {"instant": {"details": {"air_temperature": c}},
                             "next_1_hours": {"summary": {"symbol_code": s}}}} for t, c, s in steps]}}).encode()


def wcfg(**w):
    lines = "\n".join(f"{k} = {json.dumps(v)}" for k, v in w.items())
    return config.load(text=f"[weather]\n{lines}\n" + OVERLAY)


class FakeGet:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def __call__(self, url, headers, timeout=None):
        self.calls.append((url, dict(headers)))
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a


class Clock:
    def __init__(self, t=1_800_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


class MappingTests(unittest.TestCase):
    def test_wmo_matches_ha_and_night(self):
        self.assertEqual(weather.wmo_icon(0, True), "sunny")
        self.assertEqual(weather.wmo_icon(1, False), "clear-night")
        self.assertEqual(weather.wmo_icon(65, True), "pouring")
        self.assertEqual(weather.wmo_icon(95, False), "lightning")
        self.assertIsNone(weather.wmo_icon(42, True))

    def test_met_symbols_match_ha(self):
        cases = {"clearsky_day": "sunny", "clearsky_night": "clear-night", "fair_night": "partlycloudy",
                 "partlycloudy_day": "partlycloudy", "cloudy": "cloudy", "fog": "fog", "lightrain": "rainy",
                 "rainshowers_day": "rainy", "heavyrain": "pouring", "heavyrainshowers_night": "pouring",
                 "lightsleet": "snowy-rainy", "heavysleetshowers_day": "snowy-rainy", "snow": "snowy",
                 "lightsnowshowers_night": "snowy", "rainandthunder": "lightning-rainy",
                 "lightssnowshowersandthunder_day": "lightning-rainy", "heavysnowandthunder": "lightning-rainy"}
        for sym, want in cases.items():
            self.assertEqual(weather.met_icon(sym)[0], want, sym)
        self.assertEqual(weather.met_icon("clearsky_night")[1], False)
        self.assertEqual(weather.met_icon("../etc")[0], None)
        self.assertEqual(weather.met_icon(None)[0], None)


class ParseTests(unittest.TestCase):
    def test_open_meteo(self):
        r = weather.parse_open_meteo(OM_BODY)
        self.assertEqual(r, {"temp_c": -2.6, "icon": "snowy", "day": True})

    def test_open_meteo_bad(self):
        for body in (b"", b"[]", b'{"current": {"temperature_2m": "hot"}}', b'{"current": {"temperature_2m": 900}}',
                     b'{"current": {"temperature_2m": true}}'):
            with self.assertRaises(weather.WeatherError, msg=body):
                weather.parse_open_meteo(body)

    def test_met_picks_the_step_that_has_started(self):
        now = time.mktime(time.strptime("2030-12-13 18:30", "%Y-%m-%d %H:%M")) - time.timezone
        body = met_body(("2030-12-13T17:00:00Z", 1.0, "cloudy"), ("2030-12-13T18:00:00Z", 2.0, "snow"),
                        ("2030-12-13T19:00:00Z", 3.0, "clearsky_night"))
        self.assertEqual(weather.parse_met(body, now), {"temp_c": 2.0, "icon": "snowy", "day": True})

    def test_met_bad(self):
        for body in (b"{}", b'{"properties": {"timeseries": []}}', met_body(("2030-12-13T18:00:00Z", "x", "snow"))):
            with self.assertRaises(weather.WeatherError):
                weather.parse_met(body)

    def test_render(self):
        w = {"units": "f", "template": "{temp}°{unit}"}
        self.assertEqual(weather.render(w, {"temp_c": -2.6}), "27°F")
        self.assertEqual(weather.render({"units": "c", "template": "{temp}°"}, {"temp_c": -0.4}), "0°")


class ConfigTests(unittest.TestCase):
    def test_off_by_default(self):
        c = config.load(text="")
        self.assertEqual(c["weather"]["provider"], "")

    def test_good(self):
        c = wcfg(provider="open-meteo", latitude=20.05, longitude=-72.78, units="f")
        self.assertEqual(c["weather"]["latitude"], 20.05)
        wcfg(provider="met-norway", latitude=20.05, longitude=-72.78, contact="me@example.com", terms_accepted=True)

    def test_refused(self):
        bad = [dict(provider="dark-sky", latitude=1, longitude=1),
               dict(provider="open-meteo"),                                  # no location
               dict(provider="open-meteo", latitude=91, longitude=1),
               dict(provider="open-meteo", latitude=1, longitude=1, overlay="nope"),
               dict(provider="open-meteo", latitude=1, longitude=1, units="k"),
               dict(provider="open-meteo", latitude=1, longitude=1, refresh_min=1),
               dict(provider="open-meteo", latitude=1, longitude=1, template="no temp"),
               dict(provider="open-meteo", latitude=1, longitude=1, template="{temp} {wind}"),
               dict(provider="open-meteo", latitude=1, longitude=1, template="{0}{temp}"),
               dict(provider="met-norway", latitude=1, longitude=1, terms_accepted=True),       # no contact
               dict(provider="met-norway", latitude=1, longitude=1, contact="a@b.c"),           # terms not accepted
               dict(provider="met-norway", latitude=1, longitude=1, contact="a\nb", terms_accepted=True)]
        for b in bad:
            with self.assertRaises(config.ConfigError, msg=b):
                wcfg(**b)

    def test_not_settable_from_the_page(self):
        with self.assertRaises(config.SettingsError):
            config.load(text=OVERLAY, settings={"weather": {"provider": "open-meteo"}})


class SourceTests(unittest.TestCase):
    def setUp(self):
        self.got = []
        self.clock = Clock()

    def source(self, get, **w):
        base = dict(provider="open-meteo", latitude=20.05004567, longitude=-72.784, units="f")
        base.update(w)
        return weather.WeatherSource(wcfg(**base), lambda *a: self.got.append(a[:3]), get=get, clock=self.clock)

    def test_open_meteo_reading(self):
        get = FakeGet((200, {}, OM_BODY))
        s = self.source(get)
        s.poll()
        self.assertEqual(self.got, [("weather", "27°", "snowy")])
        url, headers = get.calls[0]
        self.assertTrue(url.startswith("https://api.open-meteo.com/v1/forecast?"))
        self.assertIn("latitude=20.0500", url)                 # 4 decimals, not more
        self.assertTrue(headers["User-Agent"].startswith("MaraKey/"))
        self.assertEqual(s.next_at, self.clock.t + 15 * 60)
        st = s.status()
        self.assertEqual(st["reading"]["text"], "27°")
        self.assertNotIn("20.05", json.dumps(st))               # status is public: no location
        self.assertIn("Open-Meteo", st["credit"])

    def test_backoff_then_recover(self):
        get = FakeGet(weather.WeatherError("HTTP 503"), weather.WeatherError("network: timed out"), (200, {}, OM_BODY))
        s = self.source(get)
        s.poll()
        self.assertEqual(s.next_at, self.clock.t + 60)
        s.poll()
        self.assertEqual(s.next_at, self.clock.t + 120)
        self.assertEqual(s.status()["error"], "network: timed out")
        self.assertEqual(self.got, [])                         # nothing written: the last value stays until max_age
        s.poll()
        self.assertEqual(s.status()["error"], None)
        self.assertEqual(len(self.got), 1)

    def test_backoff_capped_at_refresh(self):
        s = self.source(FakeGet(*[weather.WeatherError("x")] * 8), refresh_min=5)
        for _ in range(8):
            s.poll()
        self.assertEqual(s.next_at, self.clock.t + 300)

    def test_met_user_agent_304_and_expires(self):
        exp = "Fri, 13 Dec 2030 19:00:00 GMT"
        body = met_body(("2030-01-01T00:00:00Z", -5.0, "clearsky_night"))
        get = FakeGet((200, {"Last-Modified": "Fri, 13 Dec 2030 18:00:00 GMT", "Expires": exp}, body),
                      (304, {"Expires": exp}, b""))
        self.clock.t = 1_923_413_400.0           # 2030-12-13 17:30 UTC
        s = self.source(get, provider="met-norway", contact="me@example.com", terms_accepted=True, units="c")
        s.poll()
        self.assertEqual(self.got[-1], ("weather", "-5°", "clear-night"))
        url, headers = get.calls[0]
        self.assertTrue(url.startswith("https://api.met.no/weatherapi/locationforecast/2.0/compact?lat=20.0500"))
        self.assertIn("me@example.com", headers["User-Agent"])
        self.assertNotIn("If-Modified-Since", headers)
        self.assertEqual(s.next_at, 1_923_418_800.0)            # Expires (19:00) beats refresh (17:45)
        self.clock.t = s.next_at
        s.poll()
        self.assertEqual(get.calls[1][1]["If-Modified-Since"], "Fri, 13 Dec 2030 18:00:00 GMT")
        self.assertEqual(self.got[-1], ("weather", "-5°", "clear-night"))   # 304 = the saved answer again

    def test_reconfigure_resets_and_off_sends_nothing(self):
        s = self.source(FakeGet((200, {}, OM_BODY)))
        s.poll()
        s.reconfigure(config.load(text=OVERLAY))
        self.assertEqual(s.status(), {"provider": ""})
        self.assertEqual(s.next_at, 0.0)

    def test_redirects_and_http_refused(self):
        with self.assertRaises(weather.WeatherError):
            weather.http_get("http://api.open-meteo.com/v1/forecast", {})


class DirectorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = self.root = self.tmp.name
        touch(r, "scenes/lagoon.mp4")
        self.get = FakeGet(*[(200, {}, OM_BODY)] * 3)
        self.cfg = config.load(text=f'[art]\nroot = "{r}"\n[idle]\nscene = "lagoon"\n'
                                    '[weather]\nprovider = "open-meteo"\nlatitude = 20.05\nlongitude = -72.78\n' + OVERLAY)
        self.d = Director(self.cfg, r, renderer=FakeRenderer(), state_file=os.path.join(r, "state.json"),
                          weather_get=self.get)
        self.d.start()
        self.app = App(self.d)

    def tearDown(self):
        self.d.stop()
        self.tmp.cleanup()

    def test_fetches_on_start_and_draws(self):
        deadline = time.time() + 3
        while read(self.root, "weather") != "❄ -3°" and time.time() < deadline:
            time.sleep(0.02)
        self.assertEqual(read(self.root, "weather"), "❄ -3°")
        st = json.loads(self.app.handle("GET", "/v1/status", {}, {})[2])
        self.assertEqual(st["weather"]["reading"]["icon"], "snowy")
        self.assertNotIn("20.05", json.dumps(st))
        m = self.app.handle("GET", "/metrics", {}, {})[2].decode()
        self.assertIn("mara_key_weather_fetches_total 1", m)

    def test_every_get_route_works_with_weather_on(self):
        for path in ("/v1/status", "/v1/system", "/v1/time", "/v1/overlays", "/metrics", "/v1/library"):
            status = self.app.handle("GET", path, {}, {})[0]
            self.assertEqual(status, 200, path)

    def test_push_refused_while_built_in(self):
        with self.assertRaises(ApiError) as e:
            self.app.handle("PUT", "/v1/overlay/weather", {"text": "1°"}, {})
        self.assertEqual(e.exception.status, 409)


if __name__ == "__main__":
    unittest.main()
