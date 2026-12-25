#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the Home hold time tweak in the Thumb-1 interpreter of test_longrumble.py, on the image the app builds, and check it.
The hold time and restart are one byte of the image (recipes.HOME_CFG), chosen at install; each case writes it there.

    PYTHONPATH=. python3 firmware-src/test_home.py ultimate-2c-controller-v1.09.dat

home_task (hook.s) runs as built from RAM code (run 0x1764, image 0x7764), and calls stock's own Home check at 0xd0b0, which
also runs as built. Only what that check calls when it acts is modelled: 0xd8e8 (turn off on battery, or switch the input
mode with B or X) and 0xae40 (what it does with a cable instead, once). Each pass is one call of home_task, as the main loop
makes every 100 ms.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_longrumble import Controller, check, FAILS   # noqa: E402
from u2c_customfw.firmware import image, recipes        # noqa: E402

HOME_TASK, OFF, CABLE_ACT = 0x1764, 0xD8E8, 0xAE40
BUZZ, COUNT = 0x841680 + 18, 0x841680 + 46               # S.f[F_BUZZ], S.home_count (settings.h)
CFG = recipes.HOME_CFG                                     # the install-time byte: the immediate of home_task's first load
RAW, STOCK_COUNT, CABLE, CABLE_DONE = 0x84344C, 0x84342A, 0x843468, 0x843443
RX, RY, LX, LY, RT, LT = 0x8433E4, 0x8433E6, 0x8433EC, 0x8433F6, 0x8433E8, 0x84340E
HOME, B, X, A, RB = 1 << 17, 1 << 12, 1 << 4, 1 << 13, 1 << 11
KEYS = ["ring_normal", "settings", "home_hold"]


class Pad(Controller):
    def __init__(self, img, byte, cable=False, buzz=1):
        img = bytearray(img)
        img[CFG - image.BASE] = byte                           # as the install writes it
        super().__init__(bytes(img))
        self.offs, self.cable_acts = [], 0
        self.stubs.update({OFF: self.off, CABLE_ACT: self.cable_act})
        for a, v in ((RX, 0x8000), (RY, 0x8000), (LX, 0x8000), (LY, 0x8000)):
            self.wr(a, v, 2)
        self.wr8(BUZZ, buzz)                                   # the buzz setting: home_task must not read it
        self.wr8(CABLE, 1 if cable else 0)
        self.passes = 0

    def rd8(self, a):
        if a < 0x2500 and a not in self.ram:                   # RAM code, copied from the image at boot
            return self.img[0x6000 + a - image.BASE]
        return super().rd8(a)

    def wr8(self, a, v):                                       # any RAM; the interpreter's own checks are for its test
        if not 0x840000 <= a < 0x848000:
            raise AssertionError(f"unexpected write to {a:#x}")
        self.ram[a] = v & 0xFF

    def off(self, r):
        self.offs.append(self.passes)

    def cable_act(self, r):
        self.cable_acts += 1

    def tick(self, buttons=0, **analog):
        self.passes += 1
        self.wr32(RAW, buttons | 1 << 28)                      # bit 28: the Bluetooth position, always set there
        for name, v in analog.items():
            self.wr({"rx": RX, "ry": RY, "lx": LX, "ly": LY}[name], v, 2) if name in ("rx", "ry", "lx", "ly") \
                else self.wr8({"rt": RT, "lt": LT}[name], v)
        self.call(HOME_TASK)

    def hold(self, n, buttons=HOME, **analog):
        for _ in range(n):
            self.tick(buttons, **analog)
        return self.offs


def setting(hold=0, reset=False):
    return hold << 2 | reset << 1


def main():
    stock = Path(sys.argv[1]).read_bytes()[0x1C:]
    img = recipes.build(stock, KEYS)
    check("the app recognises the result", set(recipes.identify(img).recipes) >= set(KEYS), recipes.identify(img).recipes)

    check("the build leaves stock's time", img[CFG - image.BASE] == 0, img[CFG - image.BASE])
    chosen = recipes.build(stock, KEYS, names={"home_hold": "6.0 s, restart"})
    check("the chosen value is the byte home_task loads", chosen[CFG - image.BASE] == setting(60, reset=True), chosen[CFG - image.BASE])
    for byte, buzz, what in ((0, 1, "as built"), (0, 0, "buzz off"), (0, 0xFF, "any settings byte 13"),
                             (setting(25), 1, "2.5 s chosen"), (setting(1), 1, "100 ms, which the install never writes"),
                             (setting(9), 1, "900 ms, the same"), (1, 1, "bit 0, never written")):
        p = Pad(img, byte, buzz=buzz)
        check(f"stock's 2.5 s: {what}", p.hold(24) == [] and p.hold(1) == [25], p.offs)
    for hold in (10, 40, 63):
        p = Pad(img, setting(hold))
        check(f"turns off after exactly {hold / 10} s", p.hold(hold - 1) == [] and p.hold(1) == [hold], p.offs)

    p = Pad(img, setting(40))
    p.hold(30)
    p.tick(0)
    check("letting go of Home starts the count again", p.hold(39) == [] and p.hold(1) == [71], p.offs)

    p = Pad(img, setting(30))
    check("without the reset, other input doesn't matter", p.hold(30, HOME | A, rx=0xFFFF, rt=255) == [30], p.offs)

    p = Pad(img, setting(30, reset=True))
    p.hold(100, HOME, rx=0xC000)
    check("with the reset, Home + right stick held for 10 s stays on", p.offs == [], p.offs)
    p.hold(29, HOME, rx=0x8000)
    check("... and the stick back at the centre counts from there", p.offs == [] and p.hold(1) == [130], p.offs)

    for name, kw, buttons in (("A", {}, HOME | A), ("RB", {}, HOME | RB), ("star", {}, HOME | 1 << 16), ("square", {}, HOME | 1 << 27), ("RT past 32", {"rt": 33}, HOME),
                              ("LT past 32", {"lt": 200}, HOME), ("LX at 0x6fff", {"lx": 0x6FFF}, HOME),
                              ("LY at 0x9000", {"ly": 0x9000}, HOME), ("RY at 0", {"ry": 0}, HOME)):
        p = Pad(img, setting(20, reset=True))
        check(f"{name} with Home starts the count again", p.hold(50, buttons, **kw) == [], p.offs)
    for name, kw in (("RT at 32", {"rt": 32}), ("sticks at 0x7000 and 0x8fff", {"lx": 0x7000, "ly": 0x8FFF, "rx": 0x8FFF, "ry": 0x7000})):
        p = Pad(img, setting(20, reset=True))
        check(f"{name} isn't other input", p.hold(20, HOME, **kw) == [20], p.offs)
    for name, b in (("B", B), ("X", X)):
        p = Pad(img, setting(20, reset=True))
        check(f"{name} + Home still reaches the mode switch", p.hold(20, HOME | b) == [20], p.offs)

    p = Pad(img, setting(15), cable=True)
    p.hold(80)
    check("with a cable, stock's other action happens once", p.offs == [] and p.cable_acts == 1, (p.offs, p.cable_acts))
    check("home_task leaves stock's count as stock would at that point", p.rd8(STOCK_COUNT) == 25, p.rd8(STOCK_COUNT))

    plain = recipes.build(stock, ["ring_normal", "settings"])
    check("without the tweak the main loop still calls stock's check", plain[0xA478 - image.BASE:0xA47C - image.BASE] == stock[0xA478 - image.BASE:0xA47C - image.BASE])

    print(f"{len(FAILS)} failed" if FAILS else "all passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
