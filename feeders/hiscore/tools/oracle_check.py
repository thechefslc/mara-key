#!/usr/bin/env python3
"""Check hiscore.py against the hi2txt-xml test oracles (real .hi files + hi2txt's own decoded output).
  oracle_check.py <hi2txt-xml checkout>      -> counts of right / WRONG / skipped, and the wrong ones listed.
The checkout is not part of Mara Key (GPL-2.0, separate project); only its test data is read."""
import collections, glob, os, sys
import xml.etree.ElementTree as ET
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import hiscore

repo = sys.argv[1]
db = os.path.join(repo, "src/main/db")
res, wrong, why = collections.Counter(), [], collections.Counter()
for ofile in sorted(glob.glob(os.path.join(repo, "src/test/oracle/*/*.xml"))):
    run, game = ofile.split(os.sep)[-2], os.path.basename(ofile)[:-4]
    hi = os.path.join(repo, "src/test/input", run, "hi", game + ".hi")
    if not os.path.exists(hi):
        continue
    try:
        t = ET.parse(ofile).getroot().find("table")
    except ET.ParseError:
        res["oracle unreadable"] += 1
        continue
    if t is None:
        res["no oracle table"] += 1
        continue
    head = [c.text or "" for c in t.iter("col")]
    row = t.find("row")
    if row is None:
        res["oracle empty"] += 1
        continue
    cells = dict(zip(head, [c.text or "" for c in row.findall("cell")]))
    sk = next((h for h in head if h.upper() in ("SCORE", "1P SCORE", "HISCORE", "HI SCORE")), None) or \
         next((h for h in head if "SCORE" in h.upper()), None)
    nk = next((h for h in head if h.upper() == "NAME"), None) or next((h for h in head if "NAME" in h.upper()), None)
    try:
        got = hiscore.decode(db, hi, game)
    except hiscore.Unsupported as e:
        res["skipped"] += 1; why[str(e).split(":")[0][:40]] += 1
        continue
    except Exception as e:
        res["CRASH"] += 1; wrong.append((run, game, f"crash {type(e).__name__}: {e}"))
        continue
    if got is None:
        res["no description"] += 1
        continue
    score, name = got
    exp_s, exp_n = (cells.get(sk) or "").strip(), (cells.get(nk) or "").strip() if nk else ""
    try:
        ok_s = float(exp_s.replace(",", "")) == float(score)
    except ValueError:
        ok_s = exp_s == str(score)
    if ok_s and (not nk or exp_n == name):
        res["right"] += 1
    else:
        res["WRONG"] += 1; wrong.append((run, game, f"got {score!r} {name!r}  want {exp_s!r} {exp_n!r}"))
print(dict(res))
print("top skip reasons:", why.most_common(12))
for w in wrong[:40]:
    print("  ", *w)
