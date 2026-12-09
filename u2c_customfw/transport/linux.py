# SPDX-License-Identifier: GPL-3.0-or-later
"""Combine hidraw with libusb for the Xbox-compatible wired interface."""
from . import PermissionDenied, hidraw, libusb


def list_devices():
    """What either transport finds. A device the system won't open is an error only when nothing else was found, so a
    controller in update mode isn't hidden by another one without its udev rule."""
    found, denied = [], None
    for backend in (hidraw, libusb):
        try:
            found += backend.list_devices()
        except PermissionDenied as e:
            denied = denied or e
    if denied and not found:
        raise denied
    return found


def open_channel(dev, report_id):
    if isinstance(dev.handle, tuple):
        return libusb.open_channel(dev, report_id)
    return hidraw.open_channel(dev, report_id)
