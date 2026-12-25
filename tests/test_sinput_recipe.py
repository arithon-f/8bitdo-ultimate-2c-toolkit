# SPDX-License-Identifier: GPL-3.0-or-later
"""The SInput over Bluetooth recipe (bt_sinput): where it writes, what it goes with, and how it is recognised."""
import itertools
import os
import unittest
from pathlib import Path

from u2c_customfw.firmware import image, recipes
from u2c_customfw.firmware.recipes import RecipeError

from test_firmware import synthetic

XBOX_FAMILY = {"bt_xbox", "bt_rumble", "bt_rumble_long", "bt_plain_icon"}   # what bt_sinput takes the place of
OTHERS = ["cable_360", "dim_leds", "ring_5", "battery_alerts", "settings", "fixes", "stick_precision", "cpu_rest",
          "battery_log", "ble_interval", "battery_table", "fast_scan", "multi_host"]


def spans(key):
    return [(e.addr, e.addr + e.size) for e in recipes.RECIPES[key].edits]


class SinputRecipeTest(unittest.TestCase):
    def setUp(self):
        self.stock, self.k = synthetic()

    def build(self, keys):
        return recipes.build(self.stock, keys, **self.k)

    def test_its_regions_meet_only_the_xbox_familys(self):
        mine = spans("bt_sinput")
        for k in recipes.RECIPES:
            if k in XBOX_FAMILY or k == "bt_sinput":
                continue
            for a, b in spans(k):
                for c, d in mine:
                    self.assertFalse(a < d and c < b, f"{k} {a:#x}-{b:#x} meets bt_sinput {c:#x}-{d:#x}")

    def test_it_builds_and_identifies_with_every_other_tweak(self):
        for n in (0, 1, 2):
            for extra in itertools.combinations(OTHERS, n):
                keys = ["bt_sinput", *extra]
                try:
                    img = self.build(keys)
                except RecipeError:   # a combination the recipes themselves refuse (a ring level missing, ...)
                    continue
                st = recipes.identify(img, **self.k)
                self.assertEqual((st.known, st.recipes), (True, tuple(sorted(keys))), keys)

    def test_with_everything_it_can_go_with(self):
        keys = ["bt_sinput"] + OTHERS
        keys.remove("battery_log")   # multi_host takes over its region
        st = recipes.identify(self.build(keys), **self.k)
        self.assertEqual((st.known, st.recipes), (True, tuple(sorted(keys))))

    def test_a_chosen_name_is_written_everywhere_and_read_back(self):
        keys = ["bt_sinput", "ring_normal", "settings"]
        img = recipes.build(self.stock, keys, names={"bt_sinput": "Steam's 2C"}, **self.k)
        at = lambda a, n: img[a - image.BASE:a - image.BASE + n]
        self.assertEqual(at(0x172DC, 27), b"Steam's 2C".ljust(27, b"\0"))
        self.assertEqual(at(0x17488, 4), (10).to_bytes(4, "little"))
        self.assertEqual(at(0x17254, 29), bytes([11, 9]) + b"Steam's 2C".ljust(27, b"\0"))
        self.assertEqual(at(0xA214, 2), bytes([12, 0xA1]))
        st = recipes.identify(img, **self.k)
        self.assertEqual((st.known, st.recipes, st.names), (True, tuple(sorted(keys)), {"bt_sinput": "Steam's 2C"}))
        self.assertEqual(recipes.identify(self.build(keys), **self.k).names, {"bt_sinput": "8BitDo Ultimate 2C (SInput)"})
        for bad in ("x" * 28, " padded", "Ü" * 14, ""):   # Ü takes two bytes: 28
            if bad:
                with self.assertRaises(RecipeError):
                    recipes.build(self.stock, keys, names={"bt_sinput": bad}, **self.k)

    def test_only_one_bluetooth_mode(self):
        with self.assertRaises(RecipeError) as e:
            self.build(["bt_sinput", "bt_xbox"])
        self.assertIn("Bluetooth mode", str(e.exception))
        with self.assertRaises(RecipeError):
            self.build(["bt_sinput", "bt_rumble"])   # Xbox rumble needs the Xbox identity

    def test_one_changed_byte_makes_the_image_unknown(self):
        for keys in (["bt_sinput"], ["bt_sinput", "dim_leds", "ring_5"], ["bt_xbox", "bt_rumble", "bt_rumble_long"]):
            img = self.build(keys)
            for addr in [e.addr for r in recipes.RECIPES.values() for e in r.edits]:
                bad = bytearray(img)
                bad[addr - image.BASE] ^= 0x40
                self.assertFalse(recipes.identify(bytes(bad), **self.k).known, (keys, hex(addr)))

    def test_its_regions_left_stock_beside_the_xbox_mode_and_the_reverse(self):
        xbox, sinput = self.build(["bt_xbox", "bt_rumble"]), self.build(["bt_sinput"])
        for e in recipes.RECIPES["bt_sinput"].edits:   # only bt_sinput's own regions: they must read stock with bt_xbox
            if any(a < e.addr + e.size and e.addr < b for k in ("bt_xbox", "bt_rumble") for a, b in spans(k)):
                continue
            self.assertEqual(xbox[e.addr - image.BASE:e.addr - image.BASE + e.size],
                             recipes.whole(self.stock)[e.addr - image.BASE:e.addr - image.BASE + e.size], hex(e.addr))
        self.assertEqual(recipes.identify(sinput, **self.k).recipes, ("bt_sinput",))

    def test_it_writes_what_the_firmware_needs(self):
        img = self.build(["bt_sinput"])
        at = lambda a, n: img[a - image.BASE:a - image.BASE + n]
        u32 = lambda a: int.from_bytes(at(a, 4), "little")
        code = (recipes.BLOBS / "sinput.bin").read_bytes()
        self.assertEqual(at(recipes.PACKER_SLOT[0], len(code)), code)
        self.assertEqual(at(0x173C0, 7), bytes.fromhex("028a2ec6100100"))            # PnP ID 2e8a:10c6
        self.assertEqual(u32(0x17764), recipes.SINPUT_WRITE | 1)                     # the write callback, in the slot
        self.assertTrue(recipes.PACKER_SLOT[0] <= recipes.SINPUT_WRITE < recipes.PACKER_SLOT[0] + len(code))
        n = u32(0x177A0)
        self.assertEqual((u32(0x177A8), at(0x18274, n)), (0x18274, (recipes.BLOBS / "sinput-map.bin").read_bytes()))
        tables = (recipes.BLOBS / "sinputdata.bin").read_bytes()   # the tables, then sinput_link (the reply burst)
        self.assertEqual(at(recipes.SINPUT_TABLES, len(tables)), tables)
        self.assertLessEqual(0x18274 + n, recipes.SINPUT_TABLES)
        self.assertEqual(at(0x181A4, 2), (72).to_bytes(2, "little"))                 # ATT MTU
        self.assertEqual(at(0xA17A, 2), bytes([0x50, 0xA1]))                         # tmovs r1, #80
        self.assertEqual(u32(0xA264), 0x84131C)                                      # the buffer, in RAM ...
        self.assertEqual(at(0x731C, 92), bytes(92))                                  # ... over the dead RAM code it zeroes
        for addr, blob in ((0xD266, "sinputhooka.bin"), (0xD270, "sinputhookb.bin"),    # the scan task's chords and the scan
                           (0xC3E2, "sinputhookc.bin"), (0x18390, "sinputkeys.bin")):  # step: star and square are only paddles
            blob = (recipes.BLOBS / blob).read_bytes()                                  # (sinputkeys.s)
            self.assertEqual(at(addr, len(blob)), blob)
        self.assertEqual(at(0x172DC, 27), recipes.SINPUT_NAME)
        self.assertEqual(at(0x17254, 29), bytes([28, 9]) + recipes.SINPUT_NAME)

    def test_its_earlier_forms_say_an_update_exists(self):
        # the sinput branch's code before the Vibration strength and the paddles (sinput131s, sinputdata131s, ringtail131s)
        from u2c_customfw.ops import update_available, with_hidden
        keys = with_hidden(["bt_sinput", "settings", "ring_5"])
        fresh = self.build(keys)
        self.assertFalse(recipes.identify(fresh, **self.k).older)
        old = bytearray(fresh)
        for e in [e for k in keys for e in recipes.RECIPES[k].edits if e.accepts and any(b"" != a for a in e.accepts)]:
            if e.addr in (recipes.PACKER_SLOT[0], 0x18274, recipes.RING_CODE[0]):
                old[e.addr - image.BASE:e.addr - image.BASE + e.size] = e.accepts[-1]
        old[recipes.LONG_RUMBLE_CODE[0] - image.BASE:recipes.LONG_RUMBLE_CODE[1] - image.BASE] = \
            self.stock[recipes.LONG_RUMBLE_CODE[0] - image.BASE:recipes.LONG_RUMBLE_CODE[1] - image.BASE]   # no sinput_rumble yet
        st = recipes.identify(bytes(old), **self.k)
        self.assertEqual((st.known, st.recipes), (True, tuple(sorted(keys))))
        self.assertTrue(st.older and update_available(st))

    def test_before_star_and_square_were_only_paddles_says_an_update_exists(self):
        from u2c_customfw.ops import update_available, with_hidden
        keys = with_hidden(["bt_sinput", "settings", "ring_5"])
        old = bytearray(self.build(keys))
        for addr, n in ((0xD266, 4), (0xD270, 4), (0xC3E2, 4), (0x18390, 0x70)):   # 0.1.0: the same code in the packer
            old[addr - image.BASE:addr - image.BASE + n] = self.stock[addr - image.BASE:addr - image.BASE + n]   # slot,
        st = recipes.identify(bytes(old), **self.k)                                 # no keys, stock's calls
        self.assertEqual((st.known, st.recipes), (True, tuple(sorted(keys))))
        self.assertTrue(st.older and update_available(st))

    def test_the_keys_that_only_hid_star_and_square_say_an_update_exists(self):
        # 565cf38 (8bit-modkit 0.1.1): the keys after sinput.c in the packer slot, the two chords without star and square,
        # and the scan step as stock (so turbo and saved mappings still acted over Bluetooth)
        from u2c_customfw.ops import update_available, with_hidden
        keys = with_hidden(["bt_sinput", "settings", "ring_5"])
        old = bytearray(self.build(keys))
        edits = {e.addr: e for e in recipes.RECIPES["bt_sinput"].edits}
        for addr in (recipes.PACKER_SLOT[0], 0xD266, 0xD270):
            old[addr - image.BASE:addr - image.BASE + edits[addr].size] = edits[addr].accepts[0]
        for addr, n in ((0xC3E2, 4), (0x18390, 0x70)):
            old[addr - image.BASE:addr - image.BASE + n] = self.stock[addr - image.BASE:addr - image.BASE + n]
        st = recipes.identify(bytes(old), **self.k)
        self.assertEqual((st.known, st.recipes), (True, tuple(sorted(keys))))
        self.assertTrue(st.older and update_available(st))

    def test_the_page_does_not_offer_it_but_keeps_it(self):
        # not offered (its box is hidden), but shown ticked when installed, so an install from the page keeps it
        self.assertTrue(recipes.RECIPES["bt_sinput"].experimental)
        static = Path(recipes.__file__).parents[1] / "web" / "static"
        page, script = (static / "index.html").read_text(), (static / "app.js").read_text()
        box = next(l for l in page.splitlines() if 'value="bt_sinput"' in l)
        self.assertIn('id="sinput-tw" hidden', box)
        self.assertNotIn("checked", box)
        self.assertIn('$("sinput-tw").hidden = !fw.recipes.includes("bt_sinput")', script)
        self.assertIn('{ bt_xbox: "bt_sinput", bt_sinput: "bt_xbox" }', script)   # one Bluetooth mode at a time


@unittest.skipUnless(os.environ.get("U2C_STOCK_DAT"), "set U2C_STOCK_DAT to 8BitDo's v1.09 .dat")
class RealStockTest(unittest.TestCase):
    """With the real firmware: the published hashes hold, and only the intended bytes change."""

    def test_on_the_real_firmware(self):
        stock = Path(os.environ["U2C_STOCK_DAT"]).read_bytes()[0x1C:]
        img = recipes.build(stock, ["bt_sinput"])
        self.assertEqual(recipes.identify(img).recipes, ("bt_sinput",))
        self.assertEqual(recipes.identify(recipes.whole(stock)).recipes, ())
        w = recipes.whole(stock)
        at = lambda b, a, n: b[a - image.BASE:a - image.BASE + n]
        # the name over cable with 8BitDo's name writes nothing: 8BitDo's firmware, with no tweak of its own
        self.assertEqual(recipes.build(stock, ["cable_name"]), recipes.whole(stock))
        self.assertEqual(recipes.identify(recipes.build(stock, ["cable_name", "dim_leds"])).recipes, ("dim_leds",))
        # sinput_rumble and ring_paddles go in the stock Report Map, padded with zeros
        lr, code = recipes.LONG_RUMBLE_CODE, recipes._blob("sinputrumble.bin")
        self.assertEqual(at(img, lr[0], lr[1] - lr[0]), code.ljust(lr[1] - lr[0], b"\0"))
        self.assertEqual(at(w, 0x181A4, 2), bytes.fromhex("1700"))       # stock MTU 23
        self.assertEqual(at(w, 0xA178, 4), bytes.fromhex("3a0820a1"))    # tloadr r0, [pc, #0xe8]; tmovs r1, #32
        self.assertEqual(at(w, 0xA264, 4), bytes.fromhex("c0368400"))    # 0x8436c0
        changed = [i + image.BASE for i in range(len(w)) if w[i] != img[i]]
        inside = lambda a: any(e.addr <= a < e.addr + e.size for e in recipes.RECIPES["bt_sinput"].edits)
        self.assertTrue(all(inside(a) for a in changed))


if __name__ == "__main__":
    unittest.main()
