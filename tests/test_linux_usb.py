"""Linux USB transport and device routing regression tests."""
import unittest
from pathlib import Path
from unittest.mock import patch

from u2c_customfw.ops import devices
from u2c_customfw.transport import DeviceInfo, PermissionDenied
from u2c_customfw.transport import hidraw, linux, libusb


def info(vid, pid, page, handle, version=0):
    return DeviceInfo(vid, pid, page, "USB", "test", handle, version)


class LinuxUsbTest(unittest.TestCase):
    def test_stock_and_patched_controller_modes(self):
        items = [info(0x2DC8, 0x310A, 0xFF7A, "/dev/hidraw0"),
                 info(0x045E, 0x028E, 0xFF7A, (1, 2), 0x0114),
                 info(0x2DC8, 0x301C, 0xFFA0, "/dev/hidraw1")]
        with patch.object(devices.transport, "list_devices", return_value=items):
            self.assertEqual([d.mode for d in devices.find()], ["cable", "cable_360", "dongle"])

    def test_paired_receiver_mode(self):
        with patch.object(devices.transport, "list_devices", return_value=[
                info(0x045E, 0x028E, 0xFF7A, (1, 3), devices.DONGLE_BCD)]):
            self.assertEqual([d.mode for d in devices.find()], ["dongle_paired"])

    def test_linux_routes_stock_to_hidraw_and_xbox_to_libusb(self):
        with patch.object(linux.hidraw, "open_channel", return_value="hidraw") as h, \
                patch.object(linux.libusb, "open_channel", return_value="libusb") as u:
            self.assertEqual(linux.open_channel(info(0x2DC8, 0x310A, 0xFF7A, "/dev/hidraw0"), 0x81), "hidraw")
            self.assertEqual(linux.open_channel(info(0x045E, 0x028E, 0xFF7A, (1, 2)), 0x81), "libusb")
            h.assert_called_once()
            u.assert_called_once()

    def test_libusb_rejects_oversized_or_wrong_report_before_usb_write(self):
        ch = object.__new__(libusb.LibusbChannel)
        ch.rid = 0x81
        with self.assertRaisesRegex(ValueError, "longer than 64"):
            ch.xfer(b"\x81" * 65)
        with self.assertRaisesRegex(ValueError, "does not match"):
            ch.xfer(b"\x80\x05")

    def test_one_device_without_permission_does_not_hide_another(self):
        boot = info(0x2DC8, 0x3208, 0xFF00, "/dev/hidraw0")
        denied = PermissionDenied("install the udev rules")
        with patch.object(linux.hidraw, "list_devices", return_value=[boot]), \
                patch.object(linux.libusb, "list_devices", side_effect=denied):
            self.assertEqual(linux.list_devices(), [boot])
        with patch.object(linux.hidraw, "list_devices", side_effect=denied), \
                patch.object(linux.libusb, "list_devices", return_value=[boot]):
            self.assertEqual(linux.list_devices(), [boot])
        with patch.object(linux.hidraw, "list_devices", return_value=[]), \
                patch.object(linux.libusb, "list_devices", side_effect=denied):
            self.assertRaises(PermissionDenied, linux.list_devices)

    def test_hidraw_still_works_without_pyusb(self):
        boot = info(0x2DC8, 0x3208, 0xFF00, "/dev/hidraw0")
        with patch.object(linux.hidraw, "list_devices", return_value=[boot]), \
                patch.object(libusb, "_usb", side_effect=RuntimeError("PyUSB is required")), self.assertLogs(libusb.LOG, "WARNING"):
            self.assertEqual(linux.list_devices(), [boot])

    def test_hidraw_says_when_one_of_ours_needs_the_udev_rule(self):
        for ids, ours in (((3, 0x2DC8, 0x3208), True), ((3, 0x046D, 0xC52B), False)):
            with patch.object(hidraw.glob, "glob", return_value=["/dev/hidraw0"]), patch.object(hidraw.os, "open", side_effect=PermissionError), \
                    patch.object(hidraw.os, "O_CLOEXEC", 0, create=True), patch.object(hidraw, "_sysfs_hid_id", return_value=ids):
                if ours:
                    self.assertRaisesRegex(PermissionDenied, "udev", hidraw.list_devices)
                else:   # someone else's keyboard
                    self.assertEqual(hidraw.list_devices(), [])

    def test_opening_without_permission_says_so(self):
        with patch.object(hidraw.os, "open", side_effect=PermissionError):
            self.assertRaisesRegex(PermissionDenied, "udev", hidraw.HidrawChannel, info(0x2DC8, 0x310A, 0xFF7A, "/dev/hidraw0"), 0x81)

    def test_a_late_report_is_dropped_before_sending(self):
        ch = object.__new__(hidraw.HidrawChannel)
        ch.dev, ch.rid, ch.fd = None, 0, 3
        queue = [b"late"]
        with patch.object(hidraw.select, "select", side_effect=lambda r, w, x, t: (r if queue else [], [], [])), \
                patch.object(hidraw.os, "read", side_effect=lambda fd, n: queue.pop(0)), \
                patch.object(hidraw.os, "write", side_effect=lambda fd, data: queue.append(b"answer") or len(data)):
            self.assertEqual(ch.xfer(bytes(64)), b"answer")

    def test_the_bluetooth_udev_rules_match_the_hid_device(self):
        """Over Bluetooth there is no USB parent, so no idVendor: the kernel's HID name (bus 0005) is what can match."""
        rules = (Path(__file__).parent.parent / "udev" / "70-8bitdo-ultimate-2c.rules").read_text()
        for ids, usb in (("0005:2DC8:301B.*", '"301b"'), ("0005:045E:0B13.*", '"0b13"')):
            self.assertIn(f'KERNELS=="{ids}"', rules)
            self.assertNotIn(usb, rules)


if __name__ == "__main__":
    unittest.main()
