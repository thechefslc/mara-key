"""Built-in widget designs: ready-made widget tables (docs/CONFIG.md "Widgets"), picked on the page and then saved
as the user's own widget (a copy: change anything after). Drawn for a 1920x360 panel; positions are formulas of the
panel size (w, h) and the text size (tw, th), so they stay in place on other sizes, but font sizes don't scale.

Clean room: our own looks. Colours: purple first, then lagoon and sand, like the page.
"""

CREAM, GOLD, LILAC, MINT = "#F3EAD3", "#D9AB45", "#CDB8F0", "#BFE6DF"
SHADOW = "#000000@0.45"
PURPLE = ("#2B1B3D", "#5B3A8C")
NIGHT = ("#1E1330", "#4E2F85")
LAGOON = ("#2B1B3D", "#1F5E66")


def _bg(pair, direction="horizontal"):
    return {"color": pair[0], "gradient": pair[1], "direction": direction}


def _clock(fmt, size, x="(w-tw)/2", y="(h-th)/2", color=CREAM, **more):
    return {"clock": fmt, "size": size, "x": x, "y": y, "color": color, "shadow": SHADOW, **more}


def _fc(kind, entry, size, x="(w-tw)/2", y="(h-th)/2", color=CREAM, **more):
    return {"forecast": kind, "entry": entry, "size": size, "x": x, "y": y, "color": color, "shadow": SHADOW, **more}


def _columns(n, kind, label, value, size, start_step=1, left=0.0, icon_size=None, top="30", bottom="h-th-30",
             right=1.0, **more):
    """n forecast columns side by side across [left .. right] of the width, each centred in its own column, each made of
    three items: a label on top (day / hour), the symbol big in the middle, the value under it."""
    items = []
    for k in range(n):
        centre = left + (right - left) * (2 * k + 1) / (2 * n)
        x = f"w*{centre:.4f}-tw/2"
        common = dict(start=k * start_step, **more)
        items += [_fc(kind, label, size, x=x, y=top, color=GOLD, **common),
                  _fc(kind, "{icon}", icon_size or int(size * 1.9), x=x, y="(h-th)/2", **common),
                  _fc(kind, value, size, x=x, y=bottom, **common)]
    return items


DESIGNS = [
    # -- clocks ---------------------------------------------------------------------------------------------------
    ("clock-big", "clock", "Big clock", "Hours and minutes, as big as the screen allows.",
     {**_bg(PURPLE), "items": [_clock("%H:%M", 220)]}),
    ("clock-date", "clock", "Clock + date", "The time with the day and date under it.",
     {**_bg(PURPLE), "items": [_clock("%H:%M", 180, y="34"),
                               _clock("%A %-d %B", 54, y="h-th-42", color=LILAC)]}),
    ("clock-12h", "clock", "12-hour clock", "1:05 PM style.",
     {**_bg(NIGHT), "items": [_clock("%-I:%M %p", 180)]}),
    ("clock-seconds", "clock", "Clock with seconds", "Ticks every second.",
     {**_bg(NIGHT), "items": [_clock("%H:%M:%S", 170)]}),
    ("clock-side", "clock", "Clock + day beside it", "Time on the left, the day and date on the right.",
     {**_bg(PURPLE), "items": [_clock("%H:%M", 200, x="90"),
                               _clock("%A", 76, x="w-tw-90", y="h/2-th-8", color=GOLD),
                               _clock("%-d %B %Y", 50, x="w-tw-90", y="h/2+14", color=LILAC)]}),
    # -- weather --------------------------------------------------------------------------------------------------
    ("weather-now", "weather", "Weather now", "Big temperature and symbol, today's high and low under it.",
     {**_bg(LAGOON), "items": [_fc("now", "{icon} {temp}°", 170, y="30"),
                               _fc("now", "{cond}   H {hi}°  L {lo}°", 50, y="h-th-40", color=MINT)]}),
    ("forecast-3day", "weather", "3-day forecast", "Today and the next two days.",
     {**_bg(LAGOON), "items": _columns(3, "daily", "{day}", "{hi}° / {lo}°", 58, left=0.2, right=0.8)}),   # closer
    ("forecast-5day", "weather", "5-day forecast", "Today and the next four days.",
     {**_bg(LAGOON), "items": _columns(5, "daily", "{day}", "{hi}° / {lo}°", 48)}),
    ("forecast-hourly", "weather", "Next 18 hours", "Every 3 hours, six steps.",
     {**_bg(LAGOON), "items": _columns(6, "hourly", "{time}", "{temp}°", 50, start_step=3)}),
    ("forecast-12h", "weather", "Next 12 hours", "Every hour, twelve steps.",
     {**_bg(LAGOON), "items": _columns(12, "hourly", "{time}", "{temp}°", 40, icon_size=64, hour_format="%H")}),
    # -- both -----------------------------------------------------------------------------------------------------
    ("clock-weather", "both", "Clock + weather", "The time on the left, the weather now on the right.",
     {**_bg(NIGHT), "items": [_clock("%H:%M", 200, x="90"),
                              _fc("now", "{icon} {temp}°", 120, x="w-tw-90", y="50"),
                              _fc("now", "{cond}   H {hi}°  L {lo}°", 44, x="w-tw-90", y="h-th-60", color=MINT)]}),
    # -- countdowns (each one is its own countdown: Start / Reset / Stop on the page's Time card) ------------------
    ("countdown-day", "countdown", "Countdown to a day", "A big time left with what it counts to above it; change both.",
     {**_bg(PURPLE), "items": [{"text": "Christmas", "size": 64, "x": "(w-tw)/2", "y": "36", "color": GOLD,
                                "shadow": SHADOW},
                               {"countdown": "12-25 00:00", "template": "{left}", "style": "auto",
                                "end_text": "Merry Christmas!", "end_hold": 3600, "size": 150, "x": "(w-tw)/2",
                                "y": "h-th-50", "color": CREAM, "shadow": SHADOW}]}),
    ("countdown-timer", "countdown", "Timer", "Start it on the Time card (for minutes, or until a time); the clock in the corner.",
     {**_bg(NIGHT), "items": [{"countdown": "timer", "template": "Back in {left}", "end_text": "Back!",
                               "end_hold": 30, "size": 140, "x": "(w-tw)/2", "y": "(h-th)/2", "color": CREAM,
                               "shadow": SHADOW},
                              _clock("%H:%M", 44, x="w-tw-30", y="24", color=LILAC)]}),
    ("clock-3day", "both", "Clock + 3 days", "The time on the left, a 3-day forecast beside it.",
     {**_bg(NIGHT), "items": [_clock("%H:%M", 150, x="w*0.1667-tw/2"),
                              _clock("%a %-d %b", 40, x="w*0.1667-tw/2", y="h-th-48", color=LILAC),
                              *_columns(3, "daily", "{day}", "{hi}° / {lo}°", 46, left=0.3333)]}),
]

# -- on the island backgrounds (default art: scenes/bg-lagoon, bg-night, bg-chart; plain middle for the text) ------
DESIGNS += [
    ("island-clock", "island", "Island clock", "Clock and date between two palm keys (background bg-lagoon).",
     {"scene": "bg-lagoon", "items": [_clock("%H:%M", 180, y="30"),
                                      _clock("%A %-d %B", 50, y="h-th-34", color=CREAM)]}),
    ("island-night-weather", "island", "Night clock + weather", "The time and the weather now under the stars "
     "(background bg-night).",
     {"scene": "bg-night", "items": [_clock("%H:%M", 190, x="w*0.36-tw/2"),
                                     _fc("now", "{icon} {temp}°", 110, x="w*0.68-tw/2", y="60"),
                                     _fc("now", "{cond}", 44, x="w*0.68-tw/2", y="h-th-70", color=LILAC)]}),
    ("island-chart-forecast", "island", "Sea chart forecast", "A 3-day forecast on the sea chart (background bg-chart).",
     {"scene": "bg-chart", "items": _columns(3, "daily", "{day}", "{hi}° / {lo}°", 54, left=0.2, right=0.8)}),
]

GROUPS = {"clock": "Clocks", "weather": "Weather", "both": "Clock + weather", "countdown": "Countdowns",
          "island": "On the island backgrounds"}


def listing(has_scene=None):
    """The designs for the page; has_scene(name) -> bool marks designs whose background scene isn't installed."""
    out = []
    for n, g, t, a, w in DESIGNS:
        item = {"name": n, "group": g, "group_title": GROUPS[g], "title": t, "about": a, "widget": dict(w, design=n),
                "needs_weather": any(i.get("forecast") for i in w.get("items", []))}
        if w.get("scene"):
            item["needs_scene"] = w["scene"]
            item["scene_missing"] = bool(has_scene) and not has_scene(w["scene"])
        out.append(item)
    return out
