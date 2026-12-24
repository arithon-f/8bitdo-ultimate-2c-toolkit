#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the sticks' path with Finer and Unfiltered stick movement, on the images the app builds, and check what they report.

    PYTHONPATH=. python3 firmware-src/test_stick_filter.py ultimate-2c-controller-v1.09.dat [v1.06.dat]

With 8BitDo's 1.06 file it also checks that Unfiltered gives what 1.06 gives, count by count.
"""
import random
import struct
import sys
from pathlib import Path

from test_sticks import C, CAL, CENTRES, COUNT, OUT, SUMS
from u2c_customfw.firmware import recipes
from u2c_customfw.ops import with_hidden

MARGIN = 12
TRIG_SUMS = (0x8433f0, 0x8433f8)
LAST = (0x843400, 0x8433F4, 0x8433FC, 0x8433EE)
V109 = dict(entry=0xB14C, sums=SUMS, count=COUNT, out=[a for _, a in OUT], cal=0x8437EC, centres=0x843854, loaded=0x8433D7, motors=0x8439E0, level=0x843417)
V106 = dict(entry=0xB1F4, sums=(0x843410, 0x8433E4, 0x843414, 0x8433E8), count=0x84340A, out=(0x8433F6, 0x8433F8, 0x8433EE, 0x8433F0), cal=0x8437F8,
            centres=0x843860, loaded=0x8433DF, motors=0x8439EC, level=0x843423)
LOWS, HIGHS, MID = struct.unpack("<4H", CAL[:8]), struct.unpack("<4H", CAL[8:16]), struct.unpack("<4H", CENTRES)


class Sticks:
    """A controller left running: each call is one report, from four ADC values to the four it sends."""
    def __init__(self, img, at=V109):
        self.c, self.at = C(img), at
        for base, data in ((at["cal"], CAL), (at["centres"], CENTRES)):
            for k, v in enumerate(data):
                self.c.wr(base + k, v, 1)
        self.c.wr(at["loaded"], 7, 1)
        self.c.wr(at["motors"], 0x0303, 2)
        self.c.wr(at["level"], 50, 1)

    def __call__(self, raw):
        for i, (a, v) in enumerate(zip(self.at["sums"], raw)):
            self.c.wr(a, (0xFFF - v if i == 1 else v) * 4, 4)   # two passes, each twice the value; LY comes the other way round
        self.c.wr(self.at["count"], 2, 2)
        self.c.call(self.at["entry"])
        return tuple(self.c.rd(a, 2) for a in self.at["out"])


def follow(v, last):   # the filter as meant; 0 is "none yet"
    return v if not last else v - MARGIN if v - last > MARGIN else v + MARGIN if last - v > MARGIN else last


def main():
    stock = Path(sys.argv[1]).read_bytes()[0x1C:]
    build = lambda *keys: recipes.build(stock, with_hidden(keys))
    finer, raw, fails = build("ring_normal", "stick_precision"), build("stick_raw"), 0

    def check(name, ok, detail=""):
        nonlocal fails
        fails += not ok
        print(("ok   " if ok else "FAIL ") + name + (f"  ({detail})" if detail else ""))

    rnd = random.Random(6)
    # each axis on its own path: jumps, slow and fast stretches, reversals, both ends of the ADC
    path, pos = [], [float(m) for m in MID]
    speed = [0.0] * 4
    for n in range(1200):
        for i in range(4):
            if rnd.random() < 0.03:
                speed[i] = rnd.choice((0, 0, 0.5, 2, 15, 80)) * rnd.choice((-1, 1))
            if rnd.random() < 0.004:
                pos[i] = rnd.choice((0, 1, 5, 4090, 4095, MID[i]))
            pos[i] = min(4095, max(0, pos[i] + speed[i]))
        path.append(tuple(min(4095, max(0, round(p + rnd.gauss(0, 3)))) for p in pos))
    a, b, last, same, kept = Sticks(finer), Sticks(raw), [0] * 4, True, True
    for v in path:
        want = [follow(x, l) for x, l in zip(v, last)]
        same &= a(v) == b(want)
        got = [a.c.rd(x, 2) for x in LAST]
        kept &= got == want
        last = want
    check("Finer: every axis follows its stick by the margin, whatever the others do", same and kept, f"{len(path)} reports")

    trig = (0x843410, 0x84340C, 0x8433EA, 0x8433D8)   # both triggers, scaled and as read; they cross the filter in r0 and ip
    seen, same = set(), True
    three = [Sticks(img) for img in (stock, finer, raw)]
    for _ in range(300):
        pulls = [rnd.randrange(1500, 3500) for _ in TRIG_SUMS]
        v = [rnd.randrange(600, 3500) for _ in range(4)]
        got = []
        for s in three:
            for a, p in zip(TRIG_SUMS, pulls):
                s.c.wr(a, p * 4, 4)
            s(v)
            got.append(tuple(s.c.rd(a, 2) for a in trig))
        seen.add(got[0])
        same &= got[0] == got[1] == got[2]
    check("the triggers read the same as on stock", same and len(seen) > 100, f"{len(seen)} different readings")

    def sweep(img):
        s = Sticks(img)
        return [s([x if i == 0 else m for i, m in enumerate(MID)])[0] for x in range(LOWS[0], HIGHS[0] + 1)]
    count = {name: len(set(sweep(img))) for name, img in (("stock", stock), ("finer", finer), ("raw", raw))}
    check("Finer has more than ten times stock's positions, and nearly all of Unfiltered's",
          count["finer"] > 10 * count["stock"] and count["finer"] > 0.95 * count["raw"], str(count))

    held = [(3000 + round(rnd.gauss(0, 3)),) + MID[1:] for _ in range(900)]
    moves = {}
    for name, img in (("finer", finer), ("raw", raw)):
        s = Sticks(img)
        o = [s(v)[0] for v in held][200:]
        moves[name] = sum(x != y for x, y in zip(o, o[1:]))
    check("held still with the noise measured, Finer stays still and Unfiltered doesn't", moves["finer"] <= 2 and moves["raw"] > 300, str(moves))

    s = Sticks(finer)
    ends = [s([x] + list(MID[1:]))[0] for x in (MID[0], HIGHS[0], MID[0], LOWS[0], MID[0])]
    check("Finer reaches both ends within 1 % and comes back to the centre within 1 %",
          min(ends[1], ends[3]) < 656 and max(ends[1], ends[3]) > 64879 and all(abs(x - 0x8000) < 656 for x in (ends[2], ends[4])), str(ends))

    if len(sys.argv) > 2:
        a, b = Sticks(Path(sys.argv[2]).read_bytes()[0x1C:], V106), Sticks(raw)
        check("Unfiltered gives what 1.06 gives", all(a(v) == b(v) for v in path), f"{len(path)} reports")
    print(f"{fails} failed" if fails else "all passed")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
