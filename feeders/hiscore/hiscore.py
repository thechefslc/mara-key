#!/usr/bin/env python3
"""Mara Key high-score feeder: the top entry of an arcade game's saved high-score table, as one marquee line.

Reads a MAME/FBNeo `.hi` file (the raw memory dump the emulators' hiscore support writes) and decodes it with that
game's description from the hi2txt-xml project (https://github.com/GreatStoneEx/hi2txt-xml, GPL-2.0, NOT bundled
here: download it and point --db at its `db` folder). This is our own reader for the common part of that XML format
(docs: https://greatstoneex.github.io/hi2txt-doc/doc/xml.html), written for Mara Key; it shares no code with hi2txt.

Rule of thumb: never a wrong score. Anything this reader doesn't understand, or a file whose size doesn't match the
description exactly, gives no line at all (exit 0, reason on stderr with -v).

  hiscore.py --db DIR --hi FILE.hi [--rom NAME] [--put URL --system SYS] [-v]
  prints e.g. "HI-SCORE  1,204,330  AAA"; with --put it also sends it to Mara Key
  (PUT URL/v1/overlay/hiscore {"system", "rom", "text"}); nothing is sent when there is nothing to show.
"""

import argparse
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET

__version__ = "0.1"
MAX_SAMEAS = 5


class Unsupported(Exception):
    """The description uses something this reader doesn't do, or the file doesn't fit it: show nothing."""


# -- loading -----------------------------------------------------------------------------------------------------------

_ENTITIES = {}
XML_BUILTIN = {"amp", "lt", "gt", "apos", "quot"}


def entities(db):
    """Named symbols (&copyright; &black-heart; ...) from the db's hi2txt.dtd: the XML parser doesn't read it."""
    if db not in _ENTITIES:
        table = {}
        try:
            with open(os.path.join(db, "hi2txt.dtd"), encoding="utf-8", errors="replace") as f:
                for m in re.finditer(r'<!ENTITY\s+([A-Za-z][\w.-]*)\s+"([^"]*)"', f.read()):
                    table.setdefault(m.group(1), m.group(2))
        except OSError:
            pass
        _ENTITIES[db] = table
    return _ENTITIES[db]


def parse_xml(db, path):
    ents = entities(db)
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    text = re.sub(r"<!DOCTYPE[^>]*>", "", text, count=1)

    def sub(m):
        name = m.group(1)
        if name in XML_BUILTIN:
            return m.group(0)
        if name not in ents:
            raise Unsupported(f"unknown entity &{name};")
        return ents[name]
    text = re.sub(r"&([A-Za-z][\w.-]*);", sub, text)
    try:
        return ET.fromstring(text)
    except ET.ParseError as e:
        raise Unsupported(f"{os.path.basename(path)}: {e}")


def load_description(db, rom):
    """The <hi2txt> root for rom, following <sameas id="..."/> links. None if the game has no description."""
    seen = []
    name = rom
    for _ in range(MAX_SAMEAS):
        if not re.fullmatch(r"[A-Za-z0-9_+-]{1,40}", name):
            raise Unsupported(f"odd game name {name!r}")
        path = os.path.join(db, name + ".xml")
        if not os.path.exists(path):
            return None
        root = parse_xml(db, path)
        same = root.find("sameas")
        if same is None or root.find("structure") is not None:
            return root
        seen.append(name)
        name = same.get("id", "")
        if name in seen:
            raise Unsupported("sameas loop")
    raise Unsupported("sameas chain too long")


# -- structure: bytes -> elements ---------------------------------------------------------------------------------------

def _num(s):
    s = str(s).strip()
    try:
        return int(s, 16) if s.lower().startswith("0x") else int(s)
    except ValueError:
        raise Unsupported(f"not a number: {s!r}")


def structure_size(st):
    total = 0
    for node in st:
        if node.tag == "elt":
            total += int(node.get("size"))
        elif node.tag == "loop":
            per = sum(int(e.get("size")) for e in node if e.tag == "elt")
            if any(e.tag != "elt" for e in node):
                raise Unsupported("nested loop")
            total += per * int(node.get("count")) - int(node.get("skip-first-bytes", 0)) - int(node.get("skip-last-bytes", 0))
        elif node.tag == "check":
            continue
        else:
            raise Unsupported(f"structure element <{node.tag}>")
    return total


def pick_structure(root, size):
    """The .hi structure whose check size (or computed size) equals the file size. Exact fit or nothing."""
    cands = [s for s in root.findall("structure") if s.get("file", ".hi") == ".hi"]
    if not cands:
        raise Unsupported("no .hi structure (nvram-only game)")
    for st in cands:
        want = st.findtext("check/size")
        try:
            got = structure_size(st)
        except (TypeError, ValueError) as e:
            raise Unsupported(f"bad structure: {e}")
        if got == size and (want is None or int(want) == size):
            return st
    raise Unsupported(f"no structure fits a {size}-byte file")


PROFILES = {
    "bcd": {"nibble-skip": "odd", "base": "16"},
    "bcd-le": {"endianness": "little_endian", "nibble-skip": "odd", "base": "16"},
    "base-40": {"src-unit-size": "16", "base": "40", "dst-unit-size": "3", "ascii-offset": "64"},
    "base-32": {"src-unit-size": "16", "base": "32", "dst-unit-size": "3", "ascii-offset": "64"},
}
KNOWN_ATTRS = {"size", "type", "id", "base", "charset", "endianness", "ascii-offset", "ascii-step", "nibble-skip",
               "table-index", "byte-skip", "byte-trim", "byte-trunc", "byte-swap", "decoding-profile", "src-unit-size",
               "dst-unit-size", "nibble-trim", "format", "table-index-format"}


def elt_attrs(e):
    a = dict(e.attrib)
    prof = a.pop("decoding-profile", None)
    if prof:
        if prof not in PROFILES:
            raise Unsupported(f"decoding-profile {prof}")
        a = {**PROFILES[prof], **a}
    bad = set(a) - KNOWN_ATTRS
    if bad:
        raise Unsupported("elt attributes " + ", ".join(sorted(bad)))
    return a


def bytes_ops(data, a):
    """Default order (hi2txt doc): byte-swap, byte-skip, endian, byte-trunc, byte-trim, nibble-skip, nibble-trim.
    Returns a hex string (nibbles), since nibble ops can leave an odd count."""
    if "byte-swap" in a:
        n = int(a["byte-swap"])
        data = b"".join(data[i:i + n][::-1] for i in range(0, len(data), n))
    skip = a.get("byte-skip")
    if skip:
        if skip == "odd":
            data = data[1::2]
        elif skip == "even":
            data = data[0::2]
        elif re.fullmatch(r"[01]{4}", skip):
            keep = skip.index("1") if skip.count("1") == 1 else None
            if keep is None:
                raise Unsupported(f"byte-skip {skip}")
            data = data[keep::4]
        elif skip.lower().startswith("0x"):
            data = bytes(b for b in data if b != _num(skip))
        else:
            raise Unsupported(f"byte-skip {skip}")
    if a.get("endianness", "big_endian") == "little_endian":
        data = data[::-1]
    elif a.get("endianness", "big_endian") != "big_endian":
        raise Unsupported("endianness " + a["endianness"])
    if "byte-trunc" in a:
        t = _num(a["byte-trunc"])
        if t in data:
            data = data[:data.index(t)]
    if "byte-trim" in a:
        t = _num(a["byte-trim"])
        i = 0
        while i < len(data) and data[i] == t:
            i += 1
        data = data[i:]
    hx = data.hex().upper()
    ns = a.get("nibble-skip")
    if ns == "odd":
        hx = hx[1::2]
    elif ns == "even":
        hx = hx[0::2]
    elif ns:
        raise Unsupported(f"nibble-skip {ns}")
    if "nibble-trim" in a:
        hx = hx.lstrip(a["nibble-trim"][2:].upper())
    return hx


def charsets(root):
    out = {}
    for cs in root.findall("charset"):
        table, default = {}, None
        for ch in cs.findall("char"):
            if ch.get("src") is None:
                raise Unsupported("char without src")
            table[_num(ch.get("src"))] = ch.get("dst", "")
            if ch.get("default") in ("yes", "true"):
                default = ch.get("dst", "")
        out[cs.get("id")] = (table, default)
    return out


def decode_elt(data, a, root, css):
    hx = bytes_ops(data, a)
    typ = a.get("type")
    if typ == "raw":
        return hx
    if typ == "int":
        if a.get("charset"):
            raise Unsupported("charset on int")
        if not hx:
            return 0
        base = int(a.get("base", 10))
        val = int(hx, 16)
        if base == 10:
            return val
        if base == 16:
            if not hx.isdigit():
                raise Unsupported(f"not BCD: {hx}")
            return int(hx, 10)
        raise Unsupported(f"int base {base}")
    if typ == "text":
        offset = int(a.get("ascii-offset", 0))
        step = int(a.get("ascii-step", 1)) or 1
        names = [c for c in (a.get("charset") or "").split(";") if c]
        table, default = {}, None
        for n in names:
            if n.startswith("CS_"):
                raise Unsupported("pre-defined charset " + n)
            if n not in css:
                raise Unsupported("unknown charset " + n)
            t, d = css[n]
            table.update(t)
            default = d if d is not None else default
        if len(hx) % 2:
            raise Unsupported("text with odd nibble count")
        unit = int(a.get("src-unit-size", 8))
        if unit == 8:
            values = list(bytes.fromhex(hx))
        elif unit == 16 and a.get("base") in ("32", "40"):
            base, n = int(a["base"]), int(a.get("dst-unit-size", 3))
            values = []
            for i in range(0, len(hx), 4):
                w = int(hx[i:i + 4], 16)
                digits = []
                for _ in range(n):
                    digits.append(w % base)
                    w //= base
                values += digits[::-1]
        else:
            raise Unsupported(f"text unit {unit}")
        out = []
        for v in values:
            if v in table:
                out.append(table[v])
            elif default is not None and table:
                out.append(default)
            else:
                c = v // step + offset
                out.append(chr(c) if 32 <= c < 127 else "?")
        return "".join(out)
    raise Unsupported(f"type {typ}")


def read_structure(st, data, root):
    """{id: {index: value}} like hi2txt's table memory; plain elts land at index 0."""
    css = charsets(root)
    vals = {}
    pos = 0

    def take(n):
        nonlocal pos
        chunk = data[pos:pos + n]
        if len(chunk) != n:
            raise Unsupported("ran past the end of the file")
        pos += n
        return chunk

    for node in st:
        if node.tag == "check":
            continue
        if node.tag == "elt":
            a = elt_attrs(node)
            if a.get("format") or a.get("table-index-format"):
                raise Unsupported("elt format")
            ti = a.get("table-index", "0")
            if not ti.isdigit():
                raise Unsupported(f"table-index {ti} outside a loop")
            vals.setdefault(a["id"], {})[int(ti)] = decode_elt(take(int(a["size"])), a, root, css)
            continue
        count, start, step = int(node.get("count")), int(node.get("start", 0)), int(node.get("step", 1))
        first_skip, last_skip = int(node.get("skip-first-bytes", 0)), int(node.get("skip-last-bytes", 0))
        elts = [elt_attrs(e) for e in node]
        layout = [(a, int(a["size"])) for a in elts]
        per = sum(s for _, s in layout)
        block = take(per * count - first_skip - last_skip)
        block = b"\x00" * first_skip + block + b"\x00" * last_skip
        for i in range(count):
            loop_idx = start + i * step
            off = i * per
            last = None
            for a, size in layout:
                raw = block[off:off + size]
                off += size
                in_skip = (i == 0 and off - size < first_skip) or (i == count - 1 and off > per * count - last_skip)
                if a.get("format") or a.get("table-index-format"):
                    raise Unsupported("elt format")
                v = decode_elt(raw, a, root, css)
                ti = a.get("table-index", "loop_index")
                if ti == "loop_index":
                    idx = loop_idx
                elif ti == "loop_reverse_index":
                    idx = start + (count - 1 - i) * step
                elif ti == "itself":
                    if not isinstance(v, int):
                        raise Unsupported("table-index itself on text")
                    idx = v
                elif ti == "last":
                    if last is None:
                        raise Unsupported("table-index last first in loop")
                    idx = last
                elif ti.isdigit():
                    idx = int(ti)
                else:
                    raise Unsupported(f"table-index {ti}")
                last = idx
                if not in_skip:
                    vals.setdefault(a["id"], {})[idx] = v
    if pos != len(data):
        raise Unsupported("structure doesn't cover the whole file")
    return vals


# -- output: formats -----------------------------------------------------------------------------------------------------

IMPLICIT = re.compile(r"^([*/dD%+\-])(-?\d+(?:\.\d+)?)$")


def as_number(v):
    if isinstance(v, (int, float)):
        return v
    try:
        return int(str(v).strip())
    except ValueError:
        try:
            return float(str(v).strip())
        except ValueError:
            raise Unsupported(f"not a number: {v!r}")


def apply_formats(v, names, formats, ctx):
    for name in [n for n in (names or "").split(";") if n]:
        v = apply_format(v, name, formats, ctx)
    return v


def apply_format(v, name, formats, ctx):
    if name in formats:
        return run_format(v, formats[name], formats, ctx)
    m = IMPLICIT.match(name)
    if m:
        op, n = m.group(1), as_number(m.group(2))
        x = as_number(v)
        return {"*": lambda: x * n, "/": lambda: x / n, "d": lambda: int(x // n), "D": lambda: int(round(x / n)),
                "%": lambda: x % n, "+": lambda: x + n, "-": lambda: x - n}[op]()
    if name == "0x":
        return v
    for pre, fn in (("Suffix", lambda s, a: s + a if s != "" else s), ("Prefix", lambda s, a: a + s if s != "" else s),
                    ("TrimL", lambda s, a: s.lstrip(a)), ("TrimR", lambda s, a: s.rstrip(a)),
                    ("Trim", lambda s, a: s.strip(a))):
        if name.startswith(pre):
            return fn(str(v), name[len(pre):])
    if name in ("UC", "Uppercase"):
        return str(v).upper()
    if name in ("LC", "Lowercase"):
        return str(v).lower()
    if name in ("Capitalize",):
        return str(v).capitalize()
    if name in ("Trunc", "T"):
        return int(as_number(v))
    if name in ("Round", "R"):
        return int(round(as_number(v)))
    m = re.match(r"^Pad([LR])(\d+)(.)$", name)
    if m:
        s, n, c = str(v), int(m.group(2)), m.group(3)
        return s.rjust(n, c) if m.group(1) == "L" else s.ljust(n, c)
    raise Unsupported(f"format {name}")


def _ref_value(node, ctx, formats, implicit_input=None):
    """Value of a <column>/<field> inside a format: its id/src, or its text, or the caller's input."""
    if node.tag == "txt":
        return node.text or ""
    if (node.text or "").strip() and not node.get("id") and not node.get("src"):
        v = node.text
    elif node.get("src") or node.get("id"):
        v = ctx(node.get("src") or node.get("id"))
    elif implicit_input is not None:
        v = implicit_input
    else:
        raise Unsupported("format column without input")
    return apply_formats(v, node.get("format"), formats, ctx)


def run_format(v, fmt, formats, ctx):
    if fmt.get("apply-to", "value") == "char":
        return "".join(str(run_format(c, _strip_apply(fmt), formats, ctx)) for c in str(v))
    if fmt.get("formatter"):
        raise Unsupported("formatter")
    sub_in = v if fmt.get("input-as-subcolumns-input") in ("yes", "true") else None
    cases = []
    for op in list(fmt) + [None]:
        if op is not None and op.tag == "case":
            cases.append(op)
            continue
        if cases:
            v = run_cases(v, cases, formats, ctx)
            cases = []
        if op is None:
            break
        t, txt = op.tag, (op.text or "").strip()
        if t == "add":
            v = as_number(v) + as_number(txt)
        elif t == "substract":
            v = as_number(v) - as_number(txt)
        elif t == "multiply":
            v = as_number(v) * as_number(txt)
        elif t == "divide":
            v = as_number(v) / as_number(txt)
        elif t == "divide_trunc":
            v = int(as_number(v) // as_number(txt))
        elif t == "divide_round":
            v = int(round(as_number(v) / as_number(txt)))
        elif t == "remainder":
            v = as_number(v) % as_number(txt)
        elif t in ("prefix", "suffix"):
            s, empty = str(v), op.get("empty", "")
            if s == empty or s == "":
                v = "" if op.get("consume") in ("yes", "true") else s
            else:
                v = (op.text or "") + s if t == "prefix" else s + (op.text or "")
        elif t == "sum":
            v = sum(as_number(_ref_value(c, ctx, formats, sub_in)) for c in op)
        elif t in ("max", "min"):
            nums = [as_number(_ref_value(c, ctx, formats, sub_in)) for c in op]
            v = max(nums) if t == "max" else min(nums)
        elif t == "concat":
            v = "".join(str(_ref_value(c, ctx, formats, sub_in)) for c in op)
        elif t == "pad":
            s, n, c = str(v), int(op.get("max")), (op.text or " ")
            v = s.rjust(n, c) if op.get("direction", "left") == "left" else s.ljust(n, c)
        elif t == "trim":
            d, c = op.get("direction", "left"), (op.text or " ")
            s = str(v)
            v = s.lstrip(c) if d == "left" else s.rstrip(c) if d == "right" else s.strip(c)
        elif t == "replace":
            v = str(v).replace(op.get("src", ""), op.get("dst", ""))
        elif t == "trunc":
            v = int(as_number(v))
        elif t == "round":
            v = int(round(as_number(v)))
        elif t in ("uppercase", "lowercase", "capitalize"):
            v = getattr(str(v), {"uppercase": "upper", "lowercase": "lower", "capitalize": "capitalize"}[t])()
        else:
            raise Unsupported(f"format op <{t}>")
    return v


def _strip_apply(fmt):
    f = ET.Element("format", {k: x for k, x in fmt.attrib.items() if k != "apply-to"})
    f.extend(list(fmt))
    return f


OPS = {"==": lambda a, b: a == b, "!=": lambda a, b: a != b, "<": lambda a, b: a < b, ">": lambda a, b: a > b,
       "<=": lambda a, b: a <= b, ">=": lambda a, b: a >= b}


def _cmp_val(x):
    try:
        return _num(str(x))
    except ValueError:
        return str(x)


def run_cases(v, cases, formats, ctx):
    default = None
    for c in cases:
        op = c.get("operator", "==")
        if op not in OPS:
            raise Unsupported(f"case operator {op}")
        probe = apply_formats(v, c.get("operator-format"), formats, ctx)
        a, b = _cmp_val(probe), _cmp_val(c.get("src", ""))
        try:
            hit = OPS[op](a, b)
        except TypeError:
            hit = OPS[op](str(a), str(b))
        if c.get("default") in ("yes", "true"):
            default = c
        if hit:
            return _case_out(v, c, formats, ctx)
    return _case_out(v, default, formats, ctx) if default is not None else v


def _case_out(v, c, formats, ctx):
    if c.get("format"):
        return apply_formats(v, c.get("format"), formats, ctx)
    return c.get("dst", "") if c.get("dst") is not None else v


# -- output: table -> top entry -------------------------------------------------------------------------------------------

def top_entry(root, st, vals):
    """(score, name) of rank 1, as hi2txt would display them. name may be ''."""
    formats = {f.get("id"): f for f in root.findall("format")}
    outs = root.findall("output")
    want = st.get("output")
    out = next((o for o in outs if o.get("id") == want), None) if want else next((o for o in outs if not o.get("id")), None)
    if out is None:
        raise Unsupported("no output")
    tables = [t for t in out.findall("table") if t.get("display", "always") == "always"]
    if not tables:
        # no table: a lone top-score field (e.g. Pac-Man) with no name
        f = next((f for f in out.findall("field") if "SCORE" in (f.get("id") or "").upper()
                  and f.get("display", "always") == "always"), None)
        if f is None:
            raise Unsupported("no table and no score field")
        src = f.get("src") or f.get("id")
        v = (vals.get(src) or {}).get(0)
        if v is None:
            raise Unsupported("score field without data")
        return as_number(apply_formats(v, f.get("format"), formats, lambda k: (vals.get(k) or {}).get(0))), ""
    table = tables[0]
    cols = [c for c in table if c.tag in ("column", "field")]
    score_col = next((c for c in cols if (c.get("id") or "").upper() in ("SCORE", "1P SCORE", "HISCORE", "HI SCORE")), None)
    if score_col is None:
        score_col = next((c for c in cols if "SCORE" in (c.get("id") or "").upper()
                          and c.get("display", "always") == "always"), None)
    if score_col is None:
        raise Unsupported("table without a score column")
    name_col = next((c for c in cols if (c.get("id") or "").upper() == "NAME"), None)
    if name_col is None:
        name_col = next((c for c in cols if "NAME" in (c.get("id") or "").upper()
                         and c.get("display", "always") == "always"), None)

    indexes = sorted(set().union(*[set(vals.get(c.get("src") or c.get("id"), {})) for c in cols
                                  if (c.get("src") or c.get("id")) in vals] or [set()]))
    if not indexes:
        raise Unsupported("empty table")

    def cell(col, i):
        src = col.get("src") or col.get("id")
        if src == "index" or src == "unsorted_index":
            v = i
        elif src in vals:
            v = vals[src].get(i, "")
        elif (col.text or "").strip():
            v = col.text
        elif col.find("*") is None and src and src not in vals:
            # a column that is only a format (e.g. SCORE = sum of two elts)
            v = ""
        else:
            v = ""

        def ctx(k):
            if k in vals:
                return vals[k].get(i, vals[k].get(0, ""))
            if k == "index":
                return i
            other = next((c for c in cols if c.get("id") == k), None)
            if other is not None and other is not col:
                return cell(other, i)
            raise Unsupported(f"format refers to unknown {k}")
        return apply_formats(v, col.get("format"), formats, ctx)

    score_src = score_col.get("src") or score_col.get("id")
    if score_src in vals and min(vals[score_src]) != 0:
        raise Unsupported("the .hi file doesn't hold the top ranks")   # e.g. Centipede keeps its top 3 elsewhere
    # only the columns that matter: score, name, and what line-ignore / sort look at (debug columns can use
    # formats this reader doesn't do, and they never reach the marquee)
    needed = {score_col.get("id") or score_col.get("src")}
    if name_col is not None:
        needed.add(name_col.get("id") or name_col.get("src"))
    if table.get("line-ignore"):
        needed.add(table.get("line-ignore").partition(":")[0])
    if table.get("sort"):
        needed.add(table.get("sort"))
    rows = []
    for i in indexes:
        row = {"_i": i}
        for c in cols:
            key = c.get("id") or c.get("src")
            if key in needed:
                row[key] = cell(c, i)
        rows.append(row)
    ig = table.get("line-ignore")
    if ig:
        col, _, val = ig.partition(":")
        op = OPS.get(table.get("line-ignore-operator", "=="))
        if op is None:
            raise Unsupported("line-ignore operator")

        def ignored(r):
            a, b = r.get(col, ""), val
            try:
                return op(as_number(a), as_number(b))
            except Unsupported:
                return op(str(a), str(b))
        rows = [r for r in rows if not ignored(r)]
    if table.get("sort"):
        key = table["sort"]
        rows.sort(key=lambda r: as_number(apply_formats(r.get(key, 0), table.get("sort-format"), formats, lambda k: r.get(k))),
                  reverse=table.get("sort-order", "asc") == "desc")
    if not rows:
        raise Unsupported("no rows left")
    r = rows[0]
    score = as_number(r[score_col.get("id") or score_col.get("src")])
    name = str(r.get(name_col.get("id") or name_col.get("src"), "")) if name_col is not None else ""
    return score, name.strip()


def decode(db, hi_path, rom=None):
    """(score, name) or raises Unsupported / returns None if the game has no description."""
    rom = rom or os.path.splitext(os.path.basename(hi_path))[0]
    root = load_description(db, rom)
    if root is None:
        return None
    with open(hi_path, "rb") as f:
        data = f.read()
    try:
        st = pick_structure(root, len(data))
        return top_entry(root, st, read_structure(st, data, root))
    except Unsupported:
        raise
    except (ValueError, TypeError, KeyError, IndexError, ZeroDivisionError, AttributeError) as e:
        raise Unsupported(f"{type(e).__name__}: {e}")   # odd description: no line rather than a crash


def line(score, name):
    s = f"{int(score):,}" if float(score) == int(score) else str(score)
    return f"HI-SCORE  {s}  {name}".rstrip()


def send(url, system, rom, text):
    body = json.dumps({"system": system, "rom": rom, "text": text}).encode()
    req = urllib.request.Request(url.rstrip("/") + "/v1/overlay/hiscore", data=body, method="PUT",
                                 headers={"Content-Type": "application/json",
                                          **({"Authorization": "Bearer " + os.environ["MARAKEY_TOKEN"]}
                                             if os.environ.get("MARAKEY_TOKEN") else {})})
    with urllib.request.urlopen(req, timeout=3) as r:
        r.read()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", required=True, help="hi2txt-xml db folder (<game>.xml files)")
    ap.add_argument("--hi", required=True, help="the game's .hi file")
    ap.add_argument("--rom", help="game name if not the .hi file's name")
    ap.add_argument("--put", metavar="URL", help="Mara Key base URL, e.g. http://marquee:8090")
    ap.add_argument("--system", default="", help="system name for --put (as the marquee knows it)")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args(argv)
    rom = a.rom or os.path.splitext(os.path.basename(a.hi))[0]
    text = ""
    try:
        if os.path.exists(a.hi):
            res = decode(a.db, a.hi, rom)
            if res is None:
                a.verbose and print(f"{rom}: no description", file=sys.stderr)
            else:
                text = line(*res)
        else:
            a.verbose and print(f"{rom}: no .hi file", file=sys.stderr)
    except (Unsupported, OSError, ValueError, KeyError, ZeroDivisionError) as e:
        a.verbose and print(f"{rom}: skipped ({e})", file=sys.stderr)
    if text:
        print(text)
    if a.put and text:            # no score = send nothing: the marquee drops the old game's line on a game change
        try:
            send(a.put, a.system, rom, text)
        except OSError as e:
            a.verbose and print(f"send failed: {e}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
