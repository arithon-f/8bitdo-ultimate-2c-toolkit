# SPDX-License-Identifier: GPL-3.0-or-later
"""Fixes in two parts: sticks keep it awake (idle_sticks), and a faster reconnect (idle_reconnect); the closed Bluetooth
update (ota_block) comes with every install that has the Home ring's code."""
import os
import unittest
from pathlib import Path

from u2c_customfw.firmware import image, recipes
from u2c_customfw.ops import with_hidden, update_available

HOOK, UNPLUG, OTA = 0xA480, 0xEA88, 0x178CC


class WithHiddenTest(unittest.TestCase):
    def test_both_parts_are_fixes(self):
        self.assertEqual(with_hidden(["idle_sticks", "idle_reconnect", "ring_normal"])[:2], ["fixes", "ring_normal"])

    def test_one_part_stays_itself(self):
        self.assertIn("idle_reconnect", with_hidden(["idle_reconnect", "ring_normal"]))

    def test_the_update_is_closed_with_the_ring_code_only(self):
        self.assertIn("ota_block", with_hidden(["ring_normal"]))
        self.assertNotIn("ota_block", with_hidden(["bt_xbox"]))


@unittest.skipUnless(os.environ.get("U2C_STOCK_DAT"), "needs U2C_STOCK_DAT, the stock v1.09 .dat")
class RealStockTest(unittest.TestCase):
    def setUp(self):
        self.stock = Path(os.environ["U2C_STOCK_DAT"]).read_bytes()[0x1C:]

    def at(self, img, a, n=4):
        return img[a - image.BASE:a - image.BASE + n]

    def test_each_part_builds_and_is_recognised(self):
        for part in ("fixes", "idle_sticks", "idle_reconnect"):
            img = recipes.build(self.stock, ["ring_normal", part, "ota_block"])
            st = recipes.identify(img)
            self.assertEqual(st.recipes, tuple(sorted(["ring_normal", part, "ota_block"])), part)
            self.assertFalse(st.older, part)

    def test_sticks_alone_leaves_the_unplug_call_stock(self):
        stock = recipes.build(self.stock, ["ring_normal"])
        img = recipes.build(self.stock, ["ring_normal", "idle_sticks"])
        self.assertEqual(self.at(img, UNPLUG), self.at(stock, UNPLUG))
        self.assertNotEqual(self.at(img, HOOK), self.at(stock, HOOK))

    def test_the_parts_take_different_entries(self):
        hooks = {p: self.at(recipes.build(self.stock, ["ring_normal", p]), HOOK) for p in ("fixes", "idle_sticks", "idle_reconnect")}
        self.assertEqual(len(set(hooks.values())), 3)

    def test_only_one_of_the_group(self):
        with self.assertRaises(recipes.RecipeError):
            recipes.build(self.stock, ["ring_normal", "fixes", "idle_sticks"])
        with self.assertRaises(recipes.RecipeError):
            recipes.build(self.stock, ["idle_sticks"])   # its code is in the Home ring's tail

    def test_fixes_from_131_is_fixes_and_the_closed_update(self):
        """In 1.3.1, Fixes was hidletask + hunplug + hota, with idle_task the hook's only target."""
        img = bytearray(recipes.build(self.stock, ["ring_normal", "fixes", "ota_block"]))
        old_hook = (Path(recipes.BLOBS) / "hidletask131.bin").read_bytes()
        old_tail = (Path(recipes.BLOBS) / "ringtail131.bin").read_bytes().ljust(recipes.RING_CODE[1] - recipes.RING_CODE[0], b"\xff")
        img[HOOK - image.BASE:HOOK - image.BASE + 4] = old_hook
        img[recipes.RING_CODE[0] - image.BASE:recipes.RING_CODE[0] - image.BASE + len(old_tail)] = old_tail
        st = recipes.identify(bytes(img))
        self.assertEqual(st.recipes, ("fixes", "ota_block", "ring_normal"))
        self.assertTrue(st.older and update_available(st))

    def test_a_ring_install_without_the_closed_update_is_offered_an_update(self):
        st = recipes.identify(recipes.build(self.stock, ["ring_normal", "settings", "ble_interval", "battery_table"]))
        self.assertTrue(update_available(st))


if __name__ == "__main__":
    unittest.main()
