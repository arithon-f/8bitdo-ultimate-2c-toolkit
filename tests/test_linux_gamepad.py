# SPDX-License-Identifier: GPL-3.0-or-later
"""The Linux controller test, on a stand-in for evdev."""
import types
import unittest
from unittest import mock

from u2c_customfw.web import linux_gamepad

AXES = {"ABS_X": 0, "ABS_Y": 1, "ABS_Z": 2, "ABS_RX": 3, "ABS_RY": 4, "ABS_RZ": 5, "ABS_GAS": 9, "ABS_BRAKE": 10, "ABS_HAT0X": 16, "ABS_HAT0Y": 17}
CODES = types.SimpleNamespace(EV_KEY=1, EV_ABS=3, EV_FF=21, FF_RUMBLE=80, BTN_SOUTH=304, **AXES,
                              ABS={**{v: k for k, v in AXES.items()}, 0: ["ABS_X", "ABS_OTHER"]})   # evdev gives a list for a code with two names


class Device:
    def __init__(self, name="8BitDo Ultimate 2C", events=(), broken=False):
        self.name, self.events, self.broken, self.closed, self.written = name, events, broken, 0, []

    def capabilities(self):
        if self.broken:
            raise OSError("No such device")
        return {1: [304], 3: [(c, None) for c in (0, 1, 2, 3, 4, 5, 16, 17)], 21: [80]}

    def absinfo(self, code):
        return types.SimpleNamespace(min=-100 if code in (0, 1, 3, 4) else 0, max=100, value=0)

    def read_loop(self):
        yield from self.events

    def write(self, *a):
        self.written.append(a)

    def erase_effect(self, effect):
        pass

    def close(self):
        self.closed += 1


class GamepadTest(unittest.TestCase):
    def setUp(self):
        p = mock.patch.multiple(linux_gamepad, ecodes=CODES, create=True)
        p.start(); self.addCleanup(p.stop)

    def pads(self, *devices):
        return mock.patch.multiple(linux_gamepad, list_devices=lambda: range(len(devices)), InputDevice=lambda i: devices[i], create=True)

    def test_an_axis_whose_code_has_two_names_is_read(self):
        pad, dev = linux_gamepad.Gamepad(), Device()
        with self.pads(dev), mock.patch.object(linux_gamepad.threading, "Thread"):
            self.assertTrue(pad.snapshot()["connected"])
        dev.events = [types.SimpleNamespace(type=3, code=0, value=50)]
        pad._loop(dev)
        self.assertEqual((pad.values["lx"], dev.closed, pad.device), (0.5, 1, None))

    def test_a_device_that_fails_while_choosing_is_closed(self):
        broken, good = Device(broken=True), Device()
        with self.pads(broken, good):
            self.assertIs(linux_gamepad.Gamepad()._choose(), good)
        self.assertEqual((broken.closed, good.closed), (1, 0))

    def test_a_controller_going_away_leaves_the_others_vibration_alone(self):
        pad, old, new = linux_gamepad.Gamepad(), Device(), Device()
        pad.ff_effect, pad.ff_device = 5, new
        pad._stop_rumble(old)
        self.assertEqual((pad.ff_effect, old.written), (5, []))
        pad._stop_rumble(new)
        self.assertEqual((pad.ff_effect, new.written), (None, [(21, 5, 0)]))


if __name__ == "__main__":
    unittest.main()
