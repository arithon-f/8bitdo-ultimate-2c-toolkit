# SPDX-License-Identifier: GPL-3.0-or-later
"""The Home hold time tweak: its recipe, and the hold time and restart it bakes into the firmware at install."""
import os
import unittest
from pathlib import Path

from u2c_customfw.firmware import image, recipes

HOME_CFG = recipes.HOME_CFG


class ValueTest(unittest.TestCase):
    def test_the_bits(self):
        self.assertEqual(recipes.home_hold_byte("2.5 s")[0], 0)   # stock: the byte the build leaves
        self.assertEqual(recipes.home_hold_byte("6.0 s")[0], 60 << 2)
        self.assertEqual(recipes.home_hold_byte("4.0 s, restart")[0], 40 << 2 | 2)
        self.assertEqual(recipes.home_hold_byte("2.5 s, restart")[0], 2)   # stock time is 0 here too
        self.assertEqual(recipes.home_hold_byte("1.0 s")[0], 10 << 2)
        self.assertEqual(recipes.home_hold_byte("6.3 s")[0], 63 << 2)

    def test_bad_text_is_refused(self):
        for text in ("0.9 s", "6.4 s", "6 s", "6.0", "6.0 s restart", "", "6.0 s, restart, x"):
            with self.assertRaises(recipes.RecipeError, msg=text):
                recipes.home_hold_byte(text)

    def test_reads_back(self):
        read = recipes.RECIPES["home_hold"].name.read
        for text in ("2.5 s", "6.0 s", "4.0 s, restart", "1.0 s", "6.3 s, restart"):
            self.assertEqual(read(recipes.home_hold_byte(text)), text)
        self.assertIsNone(read(b"\x01"))           # bit 0 is never set
        self.assertIsNone(read(bytes([5 << 2])))    # under 1 s: not a value the page writes


class RecipeTest(unittest.TestCase):
    def test_needs_the_settings(self):
        r = recipes.RECIPES["home_hold"]
        self.assertEqual((r.requires, r.requires_group), (("settings",), "ring"))
        self.assertEqual(sorted(e.addr for e in r.edits), [0x7764, HOME_CFG, HOME_CFG + 1, 0xA478])
        self.assertEqual((r.name.label, r.name.default, r.name.max_len), ("Home hold", "2.5 s", 14))

    def test_the_value_is_the_immediate_of_its_first_load(self):
        code = (Path(recipes.BLOBS) / "home.bin").read_bytes()
        self.assertEqual(code[HOME_CFG - 0x7764:HOME_CFG - 0x7764 + 2], b"\x00\xa4")   # tmovs r4, #0

    def test_its_regions_are_its_own(self):
        mine = [(e.addr, e.addr + e.size) for e in recipes.RECIPES["home_hold"].edits]
        for key, r in recipes.RECIPES.items():
            if key == "home_hold":
                continue
            for e in r.edits:
                for lo, hi in mine:
                    self.assertFalse(e.addr < hi and lo < e.addr + e.size, (key, hex(e.addr)))

    def test_code_fits_its_ram(self):
        code = (Path(recipes.BLOBS) / "home.bin").read_bytes()
        self.assertLessEqual(0x7764 + len(code), 0x77D4)   # the dead RAM code ends at run 0x17d4
        led = next(e.new for e in recipes.RECIPES["dim_leds"].edits if e.addr == 0x7738)   # main_tick, just before it
        self.assertLessEqual(0x7738 + len(led), 0x7764)


@unittest.skipUnless(os.environ.get("U2C_STOCK_DAT"), "set U2C_STOCK_DAT to 8BitDo's v1.09 .dat")
class RealStockTest(unittest.TestCase):
    KEYS = ["ring_normal", "settings", "home_hold", "fixes", "cpu_rest", "dim_leds", "bt_sinput"]

    def setUp(self):
        self.stock = Path(os.environ["U2C_STOCK_DAT"]).read_bytes()[0x1C:]

    def at(self, img, a, n=1):
        return img[a - image.BASE:a - image.BASE + n]

    def test_builds_and_is_recognised(self):
        img = recipes.build(self.stock, self.KEYS)
        state = recipes.identify(img)
        self.assertTrue(set(self.KEYS) <= set(state.recipes))
        self.assertEqual(self.at(img, HOME_CFG), b"\x00")
        self.assertEqual(state.names.get("home_hold"), "2.5 s")

    def test_the_chosen_value_is_in_the_image(self):
        img = recipes.build(self.stock, self.KEYS, names={"home_hold": "6.0 s, restart"})
        self.assertEqual(self.at(img, HOME_CFG), bytes([60 << 2 | 2]))
        state = recipes.identify(img)
        self.assertTrue(state.known and "home_hold" in state.recipes, state)
        self.assertEqual(state.names["home_hold"], "6.0 s, restart")
        plain = recipes.build(self.stock, self.KEYS)
        diff = [i for i in range(len(img)) if img[i] != plain[i]]
        self.assertEqual(diff, [HOME_CFG - image.BASE])   # the value is one byte, nothing else moves

    def test_bad_value_does_not_build(self):
        with self.assertRaises(recipes.RecipeError):
            recipes.build(self.stock, self.KEYS, names={"home_hold": "9.9 s"})

    def test_needs_settings_to_build(self):
        with self.assertRaises(recipes.RecipeError):
            recipes.build(self.stock, ["ring_normal", "home_hold"])


if __name__ == "__main__":
    unittest.main()
