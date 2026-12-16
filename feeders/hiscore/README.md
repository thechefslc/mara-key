# hiscore: high scores for the game marquee

Reads an arcade game's saved high-score table (the `.hi` file that FBNeo, MAME and mame2003-plus write when their
hiscore option is on) and sends its top entry to Mara Key as one line:

```
HI-SCORE  10,101  EJD
```

Python 3 standard library only. Runs **on the cabinet** (where the `.hi` files are), not on the marquee.

## The decode rules (download them yourself)

A `.hi` file is raw game memory, so every game needs its own rule. The rules come from the
[hi2txt-xml](https://github.com/GreatStoneEx/hi2txt-xml) project (about 3,100 games). They are **GPL-2.0** and are
**not part of Mara Key**. Download them next to this script:

```sh
mkdir -p ~/mara-key/hi2txt-xml
curl -sL https://github.com/GreatStoneEx/hi2txt-xml/archive/refs/heads/main.tar.gz \
  | tar -xz -C ~/mara-key/hi2txt-xml --strip-components=4 --wildcards '*/src/main/db/*'
# -> ~/mara-key/hi2txt-xml/<game>.xml + hi2txt.dtd
```

`hiscore.py` is our own reader of that rule format (written from the format's public docs, no hi2txt code).

## Use

```sh
python3 hiscore.py --db ~/mara-key/hi2txt-xml --hi /path/to/saves/tempest.hi            # prints the line
python3 hiscore.py --db ~/mara-key/hi2txt-xml --hi /path/to/saves/tempest.hi \
        --put http://marquee:8090 --system fbneo                                       # sends it
```

- `--rom` when the file name isn't the game's name.
- No rule, no file, a file that doesn't fit the rule, or a table that doesn't hold rank 1: prints nothing, exits 0,
  and with `--put` sends nothing (the marquee drops the old game's line by itself when the game changes). **Never a wrong score:** anything the reader doesn't fully understand is skipped.
- `-v` says why a game was skipped.

Call it from the cabinet's hooks after `game/select`, `game/start` and `game/stop`. To find the file, take the newest
match, e.g. `ls -t <saves>/<system>/*/<rom>.hi <saves>/<system>/*/hi/<rom>.hi | head -1` on Batocera.
The marquee side is an overlay with `scope = "game"`: see [CONFIG.md](../../docs/CONFIG.md). A score sent for any
game other than the one on screen (or just asked for) is dropped, so fast scrolling can't show the wrong one.

## Checking the reader

`tools/oracle_check.py <hi2txt-xml checkout>` decodes every test input that ships with hi2txt-xml
(`src/test/input`) and compares the top score with its expected output (`src/test/oracle`). Last run:
471 right, **0 wrong**, 238 skipped (formats the reader refuses on purpose), 3 unreadable oracles.
