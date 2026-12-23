#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run stock's button chords and its scan step in the Thumb-1 interpreter of test_longrumble.py, on the image the app
builds, and check that star and square are only paddles with SInput over Bluetooth (sinputkeys.s) and keep their stock
functions without it.

    PYTHONPATH=. python3 firmware-src/test_sinput_keys.py ultimate-2c-controller-v1.09.dat

The scan task (0xd234) runs as built, every 40 ms of the modelled timer, with the matrix scan (0xc7a4) left out: each pass
reads the raw button word as set here and hands it to the turbo chord (star, 0xcca0) and the paddle-mapping chord
(square, 0xccc4). The turbo table (0x843874, 13 bytes a button) shows what the turbo chord set; stock's per-mode save of
a mapping (0xd880) is modelled and only counted. The scan step (0xc3a8), which the matrix scan calls every 5 ms with the
button word the report reads (0x84342c), applies the paddle mappings and fires turbo: it runs as built, its LED call
(0xd3d8) modelled.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_longrumble import Controller, check, FAILS   # noqa: E402
from u2c_customfw.firmware import image, recipes       # noqa: E402

SCAN_TASK, MATRIX_SCAN, MAP_SAVE, SCAN_STEP, LED = 0xD234, 0xC7A4, 0xD880, 0xC3A8, 0xD3D8
TIMER, RAW, BTN, CABLE = 0x800740, 0x84344C, 0x84342C, 0x843468
TABLE, RECORD, BOOT_TABLES, MEMSET = 0x843874, 0x843910, 0xC0D0, 0x103F8
LT_IN, RT_IN = 0x846F00, 0x846F01                      # the scan step's trigger bytes (the matrix scan's stack)
STAR, SQUARE, R4, L4, A = 1 << 16, 1 << 27, 1 << 25, 1 << 26, 1 << 13
PADDLES = R4 | STAR | L4 | SQUARE
BT_POSITION = 1 << 28                                   # the mode switch at Bluetooth, in the button word
PASS_TICKS = 0x9C400 + 1                                # the task's 40 ms, in 16 MHz ticks
SINPUT = ["bt_sinput"]
XBOX = ["bt_xbox"]


class Chords(Controller):
    def __init__(self, img, bluetooth=True, cable=False, l4_bluetooth=L4):
        super().__init__(img)
        self.saves, self.now_ticks = 0, 0
        self.stubs.update({MATRIX_SCAN: lambda r: None, MAP_SAVE: self.save, LED: lambda r: None, MEMSET: self.memset})
        for at, paddle in ((9, R4), (13, L4), (17, R4), (21, l4_bluetooth)):   # stock's record: each paddle presses
            self.wr(RECORD + at, paddle, 4)                                      # itself, unless saved otherwise
        self.switch(bluetooth, cable)                   # at boot the matrix scan has read the switch (0xa3c2) before
        self.call(BOOT_TABLES)                          # the turbo table and the paddles' mapping from the record

    def memset(self, r):
        for i in range(r[2]):
            self.wr8(r[0] + i, r[1])

    def switch(self, bluetooth=True, cable=False):
        """the cable plugged in or out, the mode switch moved: the controller keeps running, its RAM as it was"""
        self.wr8(CABLE, 1 if cable else 0)
        self.bluetooth = bluetooth
        self.wr(BTN, BT_POSITION if bluetooth else 0, 4)

    def wr8(self, a, v):                                # any RAM; the interpreter's own checks are for its test
        if not 0x840000 <= a < 0x848000:
            raise AssertionError(f"unexpected write to {a:#x}")
        self.ram[a] = v & 0xFF

    def save(self, r):
        self.saves += 1

    def turbo(self):
        return bytes(self.rd8(TABLE + 13 * i + k) for i in range(12) for k in range(8, 12))

    def hold(self, buttons, ms):
        """buttons held for ms: the raw word as pressed, the button word with the mode switch's position too"""
        self.wr(RAW, buttons, 4)
        self.wr(BTN, buttons | (BT_POSITION if self.bluetooth else 0), 4)
        for _ in range(ms // 40):
            self.now_ticks += PASS_TICKS
            self.ram.update({TIMER + i: self.now_ticks >> 8 * i & 0xFF for i in range(4)})
            self.call(SCAN_TASK)
        self.wr(RAW, 0, 4)
        self.wr(BTN, BT_POSITION if self.bluetooth else 0, 4)

    def scan(self, buttons, n=60, lt=0, rt=0):
        """n matrix scans (5 ms each) with buttons held: the word as pressed handed to the scan step, as the matrix scan
        does; what the report then reads (0x84342c) after each, without the mode switch's bit"""
        word = buttons | (BT_POSITION if self.bluetooth else 0)
        out = []
        for _ in range(n):
            self.wr(RAW, word, 4)
            self.wr(BTN, word, 4)
            self.wr8(LT_IN, lt)
            self.wr8(RT_IN, rt)
            self.call(SCAN_STEP, BTN, LT_IN, RT_IN)
            out.append(self.rd(BTN, 4) & ~BT_POSITION)
        self.wr(RAW, 0, 4)
        self.wr(BTN, BT_POSITION if self.bluetooth else 0, 4)
        return out


def rapid(out, bit):
    """the bit goes on and off while held: turbo"""
    return {w & bit for w in out} == {0, bit}


def carried_over(name, img):
    """Turbo on A and L4 mapped to A, both set by cable (Xbox 360, as stock), then Bluetooth, then the cable again."""
    sinput = name == "sinput"
    c = Chords(img, cable=True)
    c.hold(STAR | A, 5000)                            # star + A: turbo on A
    c.hold(0, 200)
    c.hold(SQUARE | L4 | A, 5000)                     # square + L4 + A: L4 presses A
    c.hold(0, 200)
    turbo = c.turbo()
    check(f"{name}, cable: A rapid-fires after star + A", rapid(c.scan(A), A))
    check(f"{name}, cable: L4 presses A after square + L4 + A", c.scan(L4)[-1] & (A | L4) == A)
    c.switch(bluetooth=True)
    a, l4, paddles = c.scan(A), c.scan(L4), c.scan(PADDLES)
    if sinput:
        check(f"{name}, Bluetooth: A held reports A, no turbo", set(a) == {A}, {hex(w) for w in a})
        check(f"{name}, Bluetooth: L4 reports L4, not the mapping", set(l4) == {L4}, {hex(w) for w in l4})
        check(f"{name}, Bluetooth: the four paddles report as pressed", set(paddles) == {PADDLES}, {hex(w) for w in paddles})
        saves = c.saves
        c.hold(STAR | A, 5000)                        # star + A again: in stock this changes A's turbo
        c.hold(0, 200)
        c.hold(SQUARE | R4 | A, 5000)                 # square + R4 + A: in stock R4 presses A from then on
        c.hold(0, 200)
        check(f"{name}, Bluetooth: star + A and square + R4 + A change no setting",
              c.turbo() == turbo and c.saves == saves and set(c.scan(R4)) == {R4}, f"{c.saves - saves} saves")
    else:
        check(f"{name}, Bluetooth: A rapid-fires, as stock", rapid(a, A))
        check(f"{name}, Bluetooth: L4 presses A, as stock", l4[-1] & (A | L4) == A)
    c.switch(bluetooth=True, cable=True)
    check(f"{name}, cable again: A still rapid-fires", rapid(c.scan(A), A))
    check(f"{name}, cable again: L4 still presses A", c.scan(L4)[-1] & (A | L4) == A)
    check(f"{name}, cable again: the turbo settings are as set", c.turbo() == turbo)
    c.switch(bluetooth=False)
    check(f"{name}, 2.4 GHz: A rapid-fires, as stock", rapid(c.scan(A), A))
    # L4 mapped to A over Bluetooth before (Xbox mode, saved in the record for the Bluetooth position), then this firmware
    c = Chords(img, l4_bluetooth=A)
    l4 = c.scan(L4)
    if sinput:
        check(f"{name}, Bluetooth: an L4 mapping saved before doesn't act", set(l4) == {L4}, {hex(w) for w in l4})
    else:
        check(f"{name}, Bluetooth: an L4 mapping saved before acts, as stock", set(l4) == {A}, {hex(w) for w in l4})
    trig = c.scan(0, lt=200, rt=40)
    check(f"{name}, Bluetooth: both triggers past 32 set their digital bits, as stock", set(trig) == {1 << 14 | 1 << 15},
          {hex(w) for w in trig})


def main():
    stock = Path(sys.argv[1]).read_bytes()[0x1C:]
    imgs = {"sinput": recipes.build(stock, SINPUT), "xbox": recipes.build(stock, XBOX)}
    check("the app recognises the SInput build", "bt_sinput" in recipes.identify(imgs["sinput"]).recipes)
    for name, img in imgs.items():
        sinput = name == "sinput"
        for where, kw in (("Bluetooth", {}), ("cable", {"cable": True}), ("2.4 GHz", {"bluetooth": False})):
            only_paddles = sinput and where == "Bluetooth"
            c = Chords(img, **kw)
            before = c.turbo()
            c.hold(STAR | A, 5000)                    # star + A for 5 s: stock's turbo setup
            c.hold(0, 200)
            c.hold(A, 200)
            got = c.turbo() != before
            check(f"{name}, {where}: star + A held 5 s {'sets no turbo' if only_paddles else 'sets turbo, as stock'}",
                  got != only_paddles, c.turbo().hex())
            c = Chords(img, **kw)
            before = c.turbo()
            c.hold(STAR, 5000)                        # star alone, then A: still no turbo state where it's a paddle
            c.hold(A, 200)
            if only_paddles:
                check(f"{name}, {where}: star held 5 s, then A: no turbo", c.turbo() == before, c.turbo().hex())
            c = Chords(img, **kw)
            c.hold(SQUARE, 5000)                      # square alone: nothing to map, nothing saved
            c.hold(SQUARE | R4 | A, 5000)             # square + R4 + A: stock maps R4 to A and saves it for the mode
            check(f"{name}, {where}: square + R4 + A {'maps nothing' if only_paddles else 'maps R4, as stock'}",
                  (c.saves == 0) == only_paddles, f"{c.saves} saves")
        carried_over(name, img)
    plain = recipes.build(stock, XBOX)
    for at in (0xD266, 0xD270, 0xC3E2):
        check(f"without SInput the code at {at:#x} is stock's",
              plain[at - image.BASE:at - image.BASE + 4] == stock[at - image.BASE:at - image.BASE + 4])
    print(f"{len(FAILS)} failed" if FAILS else "all passed")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
