"""Holiday calendar: which holiday is on today, so scene X plays its variant X@<holiday> when one exists.

Dates are the box's local date. Fixed holidays are "MM-DD..MM-DD" (inclusive; a range may wrap past New Year);
Easter (Good Friday .. Easter Monday) and Thanksgiving (4th Thursday of November .. that Sunday) are computed.
Config ([holidays]): on = true|false, skip = ["easter", ...], [holidays.dates] christmas = "12-10..12-26" to move one.
Your own holidays: [holidays.custom.<id>] title = "Game day", dates = "03-04..03-04". They work like the
built-in ones (scene X plays X@<id>), ship no art, and win over a built-in one on the same day.
"""
import datetime
import re

ORDER = ("newyear", "valentines", "stpatricks", "easter", "july4", "halloween", "thanksgiving", "christmas")
NAMES = {"newyear": "New Year", "valentines": "Valentine's Day", "stpatricks": "St Patrick's Day", "easter": "Easter",
         "july4": "July 4", "halloween": "Halloween", "thanksgiving": "Thanksgiving", "christmas": "Christmas"}
FIXED = {"newyear": "12-31..01-01", "valentines": "02-12..02-14", "stpatricks": "03-15..03-17", "july4": "07-02..07-04",
         "halloween": "10-24..10-31", "christmas": "12-01..12-26"}
COMPUTED = ("easter", "thanksgiving")
CUSTOM_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
MAX_CUSTOM = 50


def custom(cfg):
    """{id: {"title", "dates"}} of the user's own holidays."""
    c = (cfg or {}).get("custom") or {}
    return c if isinstance(c, dict) else {}


def names(cfg=None):
    """Every holiday id, the user's own first (they win on a shared day), then the built-in ones."""
    return tuple(custom(cfg)) + ORDER


def title(name, cfg=None):
    c = custom(cfg).get(name)
    return c["title"] if c else NAMES.get(name, name)


def easter_sunday(year):
    """Gregorian Easter (anonymous Gregorian algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    month = (h + l_ - 7 * m + 114) // 31
    day = (h + l_ - 7 * m + 114) % 31 + 1
    return datetime.date(year, month, day)


def thanksgiving(year):
    """US Thanksgiving: the 4th Thursday of November."""
    first = datetime.date(year, 11, 1)
    return first + datetime.timedelta(days=(3 - first.weekday()) % 7 + 21)


def parse_range(text):
    """'MM-DD..MM-DD' -> ((m, d), (m, d)); ValueError when it isn't one."""
    try:
        a, b = str(text).split("..")
        (am, ad), (bm, bd) = (map(int, a.split("-")), map(int, b.split("-")))
        for m, d in ((am, ad), (bm, bd)):
            datetime.date(2024, m, d)              # a leap year: 02-29 is allowed
    except (ValueError, TypeError) as e:
        raise ValueError(f"not a MM-DD..MM-DD range: {text!r}") from e
    return (am, ad), (bm, bd)


def _in_fixed(day, rng):
    (am, ad), (bm, bd) = rng
    t = (day.month, day.day)
    if (am, ad) <= (bm, bd):
        return (am, ad) <= t <= (bm, bd)
    return t >= (am, ad) or t <= (bm, bd)           # wraps past New Year


def _end_fixed(day, rng):
    (_, _), (bm, bd) = rng
    year = day.year if (day.month, day.day) <= (bm, bd) else day.year + 1
    try:
        return datetime.date(year, bm, bd)
    except ValueError:                             # 02-29 in a common year
        return datetime.date(year, bm, bd - 1)


def window(name, day, cfg=None):
    """(start, end) dates of holiday `name` around `day` if day is inside it, else None."""
    over = ((cfg or {}).get("dates") or {}).get(name)
    own = custom(cfg).get(name)
    if own:
        over = own["dates"]
    if isinstance(over, str):
        rng = parse_range(over)
        return (day, _end_fixed(day, rng)) if _in_fixed(day, rng) else None
    if name == "easter":
        e = easter_sunday(day.year)
        start, end = e - datetime.timedelta(days=2), e + datetime.timedelta(days=1)
    elif name == "thanksgiving":
        t = thanksgiving(day.year)
        start, end = t, t + datetime.timedelta(days=3)
    else:
        rng = parse_range(FIXED[name])
        return (day, _end_fixed(day, rng)) if _in_fixed(day, rng) else None
    return (start, end) if start <= day <= end else None


def current(cfg, day=None):
    """{"name", "title", "until": ISO date} for the holiday on `day` (default today), or None.
    cfg = the [holidays] table; the first holiday in ORDER that matches wins."""
    cfg = cfg or {}
    if not cfg.get("on", True):
        return None
    day = day or datetime.date.today()
    skip = set(cfg.get("skip", []))
    for name in names(cfg):
        if name in skip:
            continue
        w = window(name, day, cfg)
        if w:
            return {"name": name, "title": title(name, cfg), "until": w[1].isoformat()}
    return None


def check(cfg):
    """Validate a [holidays] table (raises ValueError)."""
    if not isinstance(cfg.get("on", True), bool):
        raise ValueError("holidays.on must be true or false")
    own = cfg.get("custom", {})
    if not isinstance(own, dict):
        raise ValueError("holidays.custom must be a table of id = {title, dates}")
    if len(own) > MAX_CUSTOM:
        raise ValueError(f"holidays.custom: {MAX_CUSTOM} at most")
    for k, v in own.items():
        if not isinstance(k, str) or not CUSTOM_ID.fullmatch(k):
            raise ValueError(f"holidays.custom.{k}: the id is lowercase letters, digits and - (32 at most)")
        if k in ORDER:
            raise ValueError(f"holidays.custom.{k}: that is a built-in holiday (move it with holidays.dates)")
        if not isinstance(v, dict) or set(v) - {"title", "dates"} or "dates" not in v:
            raise ValueError(f"holidays.custom.{k}: takes title and dates")
        t = v.get("title", k)
        if not isinstance(t, str) or not t.strip() or len(t) > 40 or any(ord(c) < 32 for c in t):
            raise ValueError(f"holidays.custom.{k}.title: one line, 40 characters at most")
        parse_range(v["dates"])
    skip = cfg.get("skip", [])
    if not isinstance(skip, list) or any(s not in ORDER and s not in own for s in skip):
        raise ValueError(f"holidays.skip: names from {', '.join(ORDER + tuple(own))}")
    dates = cfg.get("dates", {})
    if not isinstance(dates, dict):
        raise ValueError("holidays.dates must be a table")
    for k, v in dates.items():
        if k not in ORDER:
            raise ValueError(f"holidays.dates.{k}: unknown holiday (known: {', '.join(ORDER)})")
        parse_range(v)


def next_window(name, day, cfg=None):
    """(start, end) of the holiday's next run that hasn't ended by `day` (this year's, or next year's)."""
    for k in range(0, 400):
        d = day + datetime.timedelta(days=k)
        w = window(name, d, cfg)
        if w:
            start = d
            while window(name, start - datetime.timedelta(days=1), cfg) and (start - day).days > -40:
                start -= datetime.timedelta(days=1)
            return start, w[1]
    return None


def default_dates(name):
    """The built-in range ("MM-DD..MM-DD") or a word for the computed ones."""
    return FIXED.get(name) or {"easter": "Good Friday .. Easter Monday",
                               "thanksgiving": "4th Thursday of November .. that Sunday"}[name]


def listing(cfg, day=None):
    """The page's Holidays card: one row per holiday, with its next dates and whether it is on."""
    cfg = cfg or {}
    day = day or datetime.date.today()
    skip, dates = set(cfg.get("skip", [])), cfg.get("dates") or {}
    rows = []
    for name, own in custom(cfg).items():
        w = next_window(name, day, cfg)
        rows.append({"name": name, "title": own.get("title") or name, "on": name not in skip, "default": own["dates"],
                     "dates": own["dates"], "computed": False, "custom": True,
                     "start": w[0].isoformat() if w else None, "end": w[1].isoformat() if w else None})
    for name in ORDER:
        w = next_window(name, day, cfg)
        rows.append({"name": name, "title": NAMES[name], "on": name not in skip, "default": default_dates(name),
                     "dates": dates.get(name), "computed": name in COMPUTED and name not in dates,
                     "start": w[0].isoformat() if w else None, "end": w[1].isoformat() if w else None})
    return rows
