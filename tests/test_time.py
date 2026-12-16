"""Clock formats, time zone, unsynced clocks, countdowns."""

import json
import os
import tempfile
import time
import unittest

from marakey import clock, config
from marakey.api import App, ApiError
from marakey.director import Director, next_tick
from marakey.overlays import OverlayState
from tests.test_api import FakeRenderer, touch

CONF = '''
[[overlay]]
id = "clock"
clock = "%H:%M"
on = ["idle", "game"]
[[overlay]]
id = "party"
countdown = "2030-06-01 20:00"
template = "Party in {left}"
end_text = "PARTY!"
end_hold = 5
on = ["idle"]
[[overlay]]
id = "timer"
countdown = "timer"
template = "back in {left}"
end_text = "back!"
end_hold = 2
end_alert = "ding"
on = ["idle", "game"]
'''


def read(root, oid):
    with open(os.path.join(root, f"overlay-{oid}.txt")) as f:
        return f.read()


class Sync:
    def __init__(self, v=True):
        self.v = v

    def __call__(self):
        return self.v


class FormatTests(unittest.TestCase):
    def test_left_text(self):
        L = clock.left_text
        self.assertEqual(L(18 * 86400 + 4 * 3600 + 5), "18 d 4 h")
        self.assertEqual(L(2 * 3600 + 14 * 60 + 5), "2:14:05")
        self.assertEqual(L(5 * 60), "5:00")
        self.assertEqual(L(0.2), "0:01")              # rounded up: the last second still shows 0:01
        self.assertEqual(L(0), "0:00")
        self.assertEqual(L(86400 + 61, "hms"), "24:01:01")
        self.assertEqual(L(86400 + 3600 + 61, "dhm"), "1 d 1 h 1 min")
        self.assertEqual(L(30, "dhm"), "30 s")
        self.assertEqual(L(3600, "days"), "1 day")
        self.assertEqual(L(3 * 86400 + 1, "days"), "4 days")

    def test_formats(self):
        for ok in ("%H:%M", "%I:%M %p", "%-I:%M %p", "%a %d %b", "%Y-%m-%d", "%%"):
            clock.check_format(ok)
        for bad in ("", "%H'%M", "%{x}", "a\\b", "x" * 65, "%H %", "a\nb"):
            with self.assertRaises(ValueError, msg=bad):
                clock.check_format(bad)
        self.assertEqual(clock.sample("%Y", 0 + 400 * 86400), "1971")

    def test_targets(self):
        for ok in ("timer", "2030-01-01 00:00", "2030-01-01T00:00:30", "01-01 00:00", "02-29 12:00"):
            clock.check_target(ok)
        for bad in ("", "tomorrow", "2030-13-01 00:00", "2030-01-01", "1-1 0:0"):
            with self.assertRaises(ValueError, msg=bad):
                clock.check_target(bad)

    def test_yearly_moves_on_after_the_hold(self):
        t = clock.target_time("01-01 00:00", time.mktime((2026, 12, 13, 12, 0, 0, 0, 0, -1)))
        self.assertEqual(time.localtime(t)[:3], (2027, 1, 1))
        new_year = time.mktime((2027, 1, 1, 0, 0, 0, 0, 0, -1))
        self.assertEqual(clock.target_time("01-01 00:00", new_year + 3, hold=10), new_year)   # still in its end hold
        self.assertEqual(time.localtime(clock.target_time("01-01 00:00", new_year + 11, hold=10))[0], 2028)

    def test_leap_day_waits_for_a_leap_year(self):
        for year, want in ((2026, 2028), (2029, 2032), (2028, 2028)):
            t = clock.target_time("02-29 12:00", time.mktime((year, 1, 5, 12, 0, 0, 0, 0, -1)))
            self.assertEqual(time.localtime(t)[:3], (want, 2, 29))

    def test_zone(self):
        clock.check_zone("")
        clock.check_zone("America/New_York")
        for bad in ("Mars/Olympus", "../etc/passwd", "/etc/localtime"):
            with self.assertRaises(ValueError):
                clock.check_zone(bad)
        old = os.environ.get("TZ")
        try:
            clock.apply_zone("Asia/Tokyo")
            self.assertEqual(time.strftime("%Z"), "JST")
            self.assertEqual(clock.zone_now()[0], "Asia/Tokyo")
        finally:
            clock.apply_zone(old or "")

    def test_next_tick_is_just_after_the_second(self):
        self.assertAlmostEqual(next_tick(100.0, 5000.25), 100.77, places=6)
        self.assertAlmostEqual(next_tick(100.0, 5000.99), 100.03, places=6)

    def test_sync_check_answers(self):
        self.assertIn(clock.SyncCheck().synced(), (True, False, None))


class ConfigTests(unittest.TestCase):
    def test_time_section(self):
        c = config.load(text='[time]\nzone = "Europe/Berlin"\nunsynced_text = "--:--"\n')
        self.assertEqual(c["time"]["zone"], "Europe/Berlin")
        self.assertTrue(c["time"]["hide_unsynced"])
        for bad in ('zone = "Nowhere/Land"', 'hide_unsynced = "yes"', 'unsynced_text = "%H"'):
            with self.assertRaises(config.ConfigError, msg=bad):
                config.load(text="[time]\n" + bad + "\n")

    def test_countdown_checks(self):
        base = '[[overlay]]\nid = "c"\n'
        config.load(text=base + 'countdown = "timer"\n')
        for bad in ('countdown = "soon"', 'countdown = "timer"\ntemplate = "no placeholder"',
                    'countdown = "timer"\nstyle = "weeks"', 'countdown = "timer"\nend_hold = -1',
                    'countdown = "timer"\ntext = "x"', 'clock = "%H\'"', 'countdown = "timer"\nend_alert = "../x"'):
            with self.assertRaises(config.ConfigError, msg=bad):
                config.load(text=base + bad + "\n")

    def test_format_edits_only_for_their_kind(self):
        user = CONF + '[[overlay]]\nid = "t"\ntext = "hi"\n'
        c = config.load(text=user, settings={"overlays": {"clock": {"clock": "%I:%M %p"},
                                                            "party": {"template": "Soon: {left}", "style": "dhm"}}})
        ovs = {o["id"]: o for o in c["overlay"]}
        self.assertEqual(ovs["clock"]["clock"], "%I:%M %p")
        self.assertEqual(ovs["party"]["style"], "dhm")
        for edits in ({"t": {"clock": "%H"}}, {"clock": {"template": "{left}"}}, {"clock": {"clock": "%{x}"}},
                      {"party": {"countdown": "never"}}):
            with self.assertRaises(config.SettingsError, msg=edits):
                config.load(text=user, settings={"overlays": edits})

    def test_time_from_the_page_settings(self):
        c = config.load(text=CONF, settings={"time": {"zone": "Asia/Tokyo"}})
        self.assertEqual(c["time"]["zone"], "Asia/Tokyo")
        with self.assertRaises(config.SettingsError):
            config.load(text=CONF, settings={"time": {"zone": "Bad/Zone"}})


class StateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.sync = Sync(True)
        self.cfg = config.load(text=CONF + '[time]\nunsynced_text = "--:--"\n')

    def tearDown(self):
        self.tmp.cleanup()

    def state(self):
        return OverlayState(self.cfg, self.root, os.path.join(self.root, "state.json"), sync=self.sync)

    def test_clock_hidden_until_synced(self):
        self.sync.v = False
        s = self.state()
        self.assertEqual(read(self.root, "clock"), "--:--")
        self.sync.v = True
        s.tick()
        self.assertEqual(read(self.root, "clock"), "%{localtime:%H\\:%M}")
        self.sync.v = None        # can't tell: show it
        s.tick()
        self.assertEqual(read(self.root, "clock"), "%{localtime:%H\\:%M}")

    def test_hide_unsynced_off(self):
        self.cfg = config.load(text=CONF + "[time]\nhide_unsynced = false\n")
        self.sync.v = False
        self.state()
        self.assertEqual(read(self.root, "clock"), "%{localtime:%H\\:%M}")

    def test_dated_countdown(self):
        s = self.state()
        target = clock.target_time("2030-06-01 20:00", 0)
        self.assertEqual(s.countdown_text("party", target - 3725), "Party in 1:02:05")
        self.assertEqual(s.countdown_text("party", target + 1), "PARTY!")
        self.assertEqual(s.countdown_text("party", target + 6), "")
        self.assertTrue(read(self.root, "party").startswith("Party in "))
        self.sync.v = False
        s.tick()
        self.assertEqual(read(self.root, "party"), "")

    def test_timer_end_fires_once_and_survives_a_restart(self):
        s = self.state()
        self.assertEqual(read(self.root, "timer"), "")
        now = time.time()
        s.start_countdown("timer", now + 300, 300)
        self.assertEqual(read(self.root, "timer"), "back in 5:00")
        s2 = self.state()                                           # restart mid-countdown
        self.assertEqual(s2.timers["timer"]["target"], now + 300)
        alerts, _ = s2.tick(now + 300.05)
        self.assertEqual(alerts, [("ding", 2)])
        self.assertEqual(s2.tick(now + 300.5)[0], [])                # once
        self.assertEqual(self.state().tick(now + 301)[0], [])        # not again after a restart either
        self.assertEqual(s2.countdown_text("timer", now + 301), "back!")
        self.assertEqual(s2.countdown_text("timer", now + 303), "")
        s2.tick(now + 303)
        self.assertIn("timer", s2.timers)                            # kept for Reset (it has a length)
        s2.stop_countdown("timer")
        self.assertNotIn("timer", s2.timers)

    def test_timer_on_a_dated_countdown_goes_back_to_its_date(self):
        s = self.state()
        now = time.time()
        s.start_countdown("party", now + 60, 60)                    # a 1 min timer on the party countdown
        self.assertEqual(s.countdown_text("party", now), "Party in 1:00")
        s.tick(now + 60)
        self.assertEqual(s.countdown_text("party", now + 61), "PARTY!")   # its end text, for its end hold
        s.tick(now + 66)
        self.assertNotIn("party", s.timers)                         # then back to 2030
        self.assertTrue(s.countdown_text("party", now + 66).startswith("Party in "))

    def test_came_up_late_no_alert(self):
        s = self.state()
        now = time.time()
        s.start_countdown("timer", now + 1, None)
        self.assertEqual(s.tick(now + 3600)[0], [])
        self.assertNotIn("timer", s.timers)                          # one-off target over: dropped

    def test_still_graph_only_while_counting(self):
        s = self.state()
        ids = lambda: [o["id"] for o in s.for_shot("idle", "still")]
        self.assertNotIn("timer", ids())
        now = time.time()
        s.tick(now)
        s.start_countdown("timer", now + 10, 10)
        self.assertIn("timer", ids())
        self.assertEqual(s.tick(now)[1], True)                       # appeared: a still needs the new graph
        self.assertEqual(s.tick(now + 1)[1], False)
        self.assertEqual(s.tick(now + 13)[1], True)                  # gone after its end hold
        self.assertIn("timer", [o["id"] for o in s.for_shot("idle", "video")])   # videos always have the slot


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = self.root = self.tmp.name
        touch(r, "scenes/lagoon.mp4")
        self.ding = touch(r, "alerts/ding.png")
        self.cfg = config.load(text=f'[art]\nroot = "{r}"\n[idle]\nscene = "lagoon"\n' + CONF)
        self.fr = FakeRenderer()
        self.d = Director(self.cfg, r, renderer=self.fr, state_file=os.path.join(r, "state.json"), sync=Sync(True))
        self.d.start()
        self.app = App(self.d)

    def tearDown(self):
        self.d.stop()
        self.tmp.cleanup()

    def call(self, method, path, **params):
        out = self.app.handle(method, path, params, {})
        return json.loads(out[2]) if out[1] == "application/json" else out[2]

    def test_time_routes(self):
        t = self.call("GET", "/v1/time")
        self.assertIs(t["synced"], True)
        self.assertFalse(t["hidden"])
        self.assertEqual(self.call("GET", "/v1/time/sample", format="%Y")["sample"], time.strftime("%Y"))
        with self.assertRaises(ApiError) as e:
            self.call("GET", "/v1/time/sample", format="%{")
        self.assertEqual(e.exception.status, 400)
        self.assertIn("America/New_York", self.call("GET", "/v1/time/zones")["zones"])
        self.assertIn("time", self.call("GET", "/v1/system"))
        self.assertIn(b"mara_key_clock_synced 1", self.call("GET", "/metrics"))

    def test_countdown_routes_and_end_alert(self):
        self.call("POST", "/v1/countdown/timer", seconds=1.5)
        time.sleep(0.1)
        self.assertIn(read(self.root, "timer"), ("back in 0:02", "back in 0:03"))
        cds = {c["id"]: c for c in self.call("GET", "/v1/countdowns")["countdowns"]}
        self.assertTrue(cds["timer"]["started"])
        self.assertEqual(cds["timer"]["length"], 1.5)
        deadline = time.time() + 4
        while time.time() < deadline and not any(s.layer == "alert" for s in self.fr.shown):
            time.sleep(0.05)
        self.assertEqual(self.fr.shown[-1].path, self.ding)          # end alert on screen
        self.assertEqual(read(self.root, "timer"), "back!")
        self.call("POST", "/v1/countdown/timer/reset")
        self.assertIn(read(self.root, "timer"), ("back in 0:02", "back in 0:03"))
        self.call("DELETE", "/v1/countdown/timer")
        self.assertEqual(read(self.root, "timer"), "")
        for method, path, params, code in [("POST", "/v1/countdown/clock", {"minutes": 1}, 404),
                                           ("POST", "/v1/countdown/timer", {}, 400),
                                           ("POST", "/v1/countdown/timer", {"minutes": 1, "seconds": 2}, 400),
                                           ("POST", "/v1/countdown/timer", {"minutes": "x"}, 400),
                                           ("POST", "/v1/countdown/timer", {"seconds": -5}, 400),
                                           ("POST", "/v1/countdown/timer/reset", {}, 409)]:
            with self.assertRaises(ApiError, msg=(path, params)) as e:
                self.call(method, path, **params)
            self.assertEqual(e.exception.status, code, (path, params))

    def test_until(self):
        target = time.time() + 7200
        self.call("POST", "/v1/countdown/party", until=time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(target)))
        c = next(c for c in self.call("GET", "/v1/countdowns")["countdowns"] if c["id"] == "party")
        self.assertAlmostEqual(c["target"], int(target), delta=1)
        self.call("DELETE", "/v1/countdown/party")                   # back to its config date
        c = next(c for c in self.call("GET", "/v1/countdowns")["countdowns"] if c["id"] == "party")
        self.assertEqual(c["target"], clock.target_time("2030-06-01 20:00", 0))


if __name__ == "__main__":
    unittest.main()
