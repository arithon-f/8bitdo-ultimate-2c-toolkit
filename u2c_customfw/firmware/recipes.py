# SPDX-License-Identifier: GPL-3.0-or-later
"""The tweaks, as hash-checked edits to stock v1.09 bank A, and identification of an image.

No 8BitDo bytes live here: an edit's stock content is known only by its SHA-256 (stock_hashes.py), and the rest of
bank A by the hash of stock with every edit region zeroed. Addresses are image addresses (flash = image).
"""
import hashlib
import re
import struct
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from . import image
from .image import BASE, BANK_A_SIZE

BLOBS = Path(__file__).parent / "blobs"
NAME = b"8BitDo Ultimate 2C (X/S)"
OLD_NAME = b"8BitDo Ultimate 2C (One)"  # what versions before 0.2 installed: still recognised, never written
OLD_NAME_LEN = 27
CABLE_NAME = "8BitDo Ultimate 2C (Wired)"   # by cable, in the same style as NAME: a suggestion, written only if chosen
STOCK_CABLE_NAME = "8BitDo Ultimate 2C Wireless Controller"   # 8BitDo's, which the dongle uses too; still recognised
PACKER_SLOT = (0xB908, 0xBAD4)
RING_LEVELS = (("ring_off", "Home ring: off", 0), ("ring_0_1", "Home ring: 0.1 %", 1), ("ring_1", "Home ring: 1 %", 10),
               ("ring_5", "Home ring: 5 %", 50), ("ring_25", "Home ring: 25 %", 250),
               ("ring_normal", "Home ring: normal", 0xFFFF))  # PWM1 compare value, period 1000; normal doesn't use it
OLD_RING_LEVELS = RING_LEVELS[:5]                             # what 0.2.0 could install
RING_ORDER = ("ring_normal", "ring_25", "ring_5", "ring_1", "ring_0_1", "ring_off")  # the firmware's level numbers
RING_CODE = (0x18400, 0x18FF0)                                # blank on stock
ALERTS_FLAG = 0x18FF0
SETTINGS_FLAG = 0x18FF1
REST_FLAG = 0x18FF2
LONG_RUMBLE_CODE = (0x1734C, 0x173C0)  # the stock Report Map: unused once bt_xbox points the Report Map attribute at its own
LOG_CODE = (0x9964, 0x9A6C, 0x9CAC)  # the battery log's code (1.1's is 264 bytes, 1.2's 260), then the zeros up to the end of the dead subtraction
SINPUT_NAME = b"8BitDo Ultimate 2C (SInput)"   # as long as 8BitDo's, so the name's lengths stay stock
SINPUT_WRITE = 0xBA30                  # sinput_write, in the packer slot after pack_sinput (sinput.ld checks it)
SINPUT_TABLES = 0x182D8                # sinput_link, in the Report Map region after the SInput Report Map
SINPUT_RX = (0x731C, 0x7378)           # dead RAM code (run 0x131c, never called): the L2CAP reassembly buffer, 80 bytes
STICK_THRESHOLD = 14  # stock's is 20; noise at rest spans about 25 counts, and 14 lets it through about once every 2 s


class RecipeError(Exception):
    pass


@dataclass(frozen=True)
class Edit:
    addr: int
    new: bytes
    superseded_by: str | None = None  # recipe whose edit takes over this region when it is present
    accepts: tuple[bytes, ...] = ()   # earlier contents of this edit that still count as installed
    text: Callable[[str], bytes] | None = None   # a name edit: its bytes for a name (new is the default name's)
    unnamed: tuple[bytes, ...] = ()   # a name edit added later: what firmware named before it holds there, with any name
    added: bool = False               # an edit added later: 8BitDo's bytes there are the tweak's earlier version

    @property
    def size(self) -> int:
        return len(self.new)


@dataclass(frozen=True)
class NameSlot:
    """A name a recipe writes, chosen by the person: only text goes in, of printable characters (valid_name), and each
    edit that depends on it (a length, a second copy) is written from it. Firmware holds a chosen name when the slot reads
    back as one and every one of the recipe's name edits is what that name gives."""
    label: str
    default: str
    max_len: int                           # in UTF-8 bytes for a Bluetooth name (utf8), else in characters
    at: tuple[int, int]                    # the region the name is read back from
    read: Callable[[bytes], str | None]    # its text, or None if it isn't one written by this slot
    suggestion: str = ""                   # offered in the app; never written unless chosen
    utf8: bool = False


@dataclass(frozen=True)
class Recipe:
    key: str
    title: str
    requires: tuple[str, ...]
    edits: tuple[Edit, ...]
    group: str | None = None  # at most one recipe of a group can be installed
    requires_group: str | None = None  # one recipe of this group must be installed too
    earlier_form_of: str | None = None  # how an earlier version installed that recipe: recognised, not installable
    name: NameSlot | None = None
    experimental: bool = False  # untested on hardware: installable by name (CLI), not offered on the page


@dataclass(frozen=True)
class State:
    known: bool
    recipes: tuple[str, ...] = ()
    outdated: bool = False  # has a tweak in the form an earlier version installed it
    older: bool = False     # a tweak's code is an earlier version's (an accepted form): installing again updates it
    names: dict[str, str] = field(default_factory=dict)  # recipe -> the name it holds, for the recipes with a NameSlot


def _blob(name: str) -> bytes:
    return (BLOBS / name).read_bytes()


def _u32(v: int) -> bytes:
    return struct.pack("<I", v)


def _usb_string(text: str) -> bytes:
    return bytes([2 + 2 * len(text), 3]) + text.encode("utf-16-le")


def printable(c: str) -> bool:
    """A character a name may have: any of the Basic Multilingual Plane but controls (so one UTF-16 unit each)."""
    return " " <= c <= "~" or "\u00a0" <= c <= "\ud7ff" or "\ue000" <= c <= "\ufffd"


def valid_name(text, max_len: int, utf8: bool = False) -> bool:
    """1 to max_len characters (UTF-8 bytes with utf8) of printable text, without spaces at either end."""
    return (isinstance(text, str) and all(printable(c) for c in text) and text == text.strip()
            and 0 < len(text.encode() if utf8 else text) <= max_len)


SHORT_NAME_MAX = 16   # the advertising data's room for a name: 31 bytes, 13 of them the flags, appearance and services
ADV_REST = bytes.fromhex("020106" "0319c403" "050212180f18")   # flags, appearance (gamepad), HID and Battery services


def short_name(name: str) -> str:
    """The name advertised before a host asks for the full one: the name if it fits in 16 bytes, else its first words
    that do (as 8BitDo's "8BitDo Ultimate"), else its first characters that do."""
    if len(name.encode()) <= SHORT_NAME_MAX:
        return name
    cuts = [i for i, c in enumerate(name) if c == " " and name[:i].rstrip() and len(name[:i].encode()) <= SHORT_NAME_MAX]
    if cuts:
        return name[:cuts[-1]].rstrip()
    i = len(name)
    while len(name[:i].encode()) > SHORT_NAME_MAX:
        i -= 1
    return name[:i]


# One controller name for every mode, as 8bit-modkit's page: each mode's string is the name with its ending, so a host's
# lists tell the modes apart; normal cable mode (cable_name) has none. The dongle's are dongle.ENDINGS (ops/dongle.py).
ENDINGS = {"bt_xbox": " (X/S)", "bt_sinput": " (SInput)", "cable_360": " (XUSB)", "cable_name": ""}


def names_for(name: str, keys) -> dict:
    """Each chosen mode's name for one controller name; "" puts the defaults back (8BitDo's, or the mode's own)."""
    return {k: name and name + e for k, e in ENDINGS.items() if k in keys}


def adv_data(name: str) -> bytes:
    """The advertising data with the short name first: Complete Local Name if it is the whole name, else Shortened."""
    s = short_name(name)
    b = s.encode()
    return (bytes([len(b) + 1, 9 if s == name else 8]) + b + ADV_REST).ljust(32, b"\0")


def _read_bt_name(region: bytes) -> str | None:   # the GATT name: the text in UTF-8, then zeros
    raw = region.split(b"\0", 1)[0]
    if region[len(raw):] != bytes(len(region) - len(raw)):
        return None
    try:
        text = raw.decode()
    except UnicodeDecodeError:
        return None
    return text if valid_name(text, OLD_NAME_LEN, utf8=True) else None


HOME_CFG = 0x7768   # the immediate of home_task's "tmovs r4, #cfg" (hook.s home_cfg): the Home hold chosen at install
HOME_STOCK = "2.5 s"


def home_hold_byte(text: str) -> bytes:
    """The Home hold choice as home_task's byte: "6.0 s" or "6.0 s, restart" (other input restarts the hold), 1.0-6.3 s.
    Stock's 2.5 s is written as 0, which home_task reads as stock's time."""
    m = re.fullmatch(r"(\d)\.(\d) s(, restart)?", text) if isinstance(text, str) else None
    tenths = m and int(m[1]) * 10 + int(m[2])
    if not m or not 10 <= tenths <= 63:
        raise RecipeError(f"The Home hold must be 1.0 s to 6.3 s, as “6.0 s” or “6.0 s, restart”, not {text!r}.")
    return bytes([(0 if tenths == 25 else tenths) << 2 | (2 if m[3] else 0)])


def _read_home_hold(region: bytes) -> str | None:
    b = region[0]
    if b & 1 or 0 < b >> 2 < 10:   # bit 0 unused; 1-9 never written
        return None
    tenths = b >> 2 or 25
    return f"{tenths // 10}.{tenths % 10} s" + (", restart" if b & 2 else "")


def _read_usb_string(region: bytes) -> str | None:   # a string descriptor, then zeros
    n = region[0]
    if region[1] != 3 or n % 2 or not 4 <= n <= len(region) or region[n:] != bytes(len(region) - n):
        return None
    units = [int.from_bytes(region[i:i + 2], "little") for i in range(2, n, 2)]
    text = "".join(map(chr, units))
    return text if valid_name(text, (len(region) - 2) // 2) else None


def _make() -> dict[str, Recipe]:
    pad = bytes(OLD_NAME_LEN - len(NAME))
    slot = PACKER_SLOT[1] - PACKER_SLOT[0]
    bt_name = lambda n: n.encode().ljust(OLD_NAME_LEN, b"\0")   # UTF-8: lengths below are in bytes
    scan_name = lambda n: bytes([len(n.encode()) + 1, 9]) + n.encode().ljust(OLD_NAME_LEN, b"\0")
    adv_len = lambda n: bytes([len(short_name(n).encode()) + 2 + len(ADV_REST), 0xA1])
    cable_name = lambda n: _usb_string(n).ljust(0x4E, b"\0")

    def named(addr, text, default=None, **kw):
        return Edit(addr, text(default or DEFAULT_NAMES[addr]), text=text, **kw)
    sinput = SINPUT_NAME.decode()
    return {r.key: r for r in (
        Recipe("bt_xbox", "Xbox Series X|S controller over Bluetooth", (), (
            Edit(PACKER_SLOT[0], _blob("packer.bin").ljust(slot, b"\0")),
            Edit(0x18274, _blob("report-map.bin")),
            Edit(0x18390, _blob("noop.bin"), superseded_by="bt_rumble"),
            Edit(0x177A0, _u32(len(_blob("report-map.bin")))),   # Report Map attribute: length
            Edit(0x177A8, _u32(0x18274)),                        # ... and value pointer
            Edit(0x17764, _u32(0x18391), superseded_by="bt_rumble_long"),  # output report write callback (Thumb-style odd)
            Edit(0x173C0, bytes.fromhex("025e04130b0905")),      # PnP ID: USB-IF, 045e:0b13, v0509
            Edit(0x18098, bytes.fromhex("0302")),                # output report reference: ID 3, output
            Edit(0x172C0, bytes.fromhex("c403")),                # GAP appearance: gamepad
            named(0x172DC, bt_name, accepts=(OLD_NAME + pad,)),   # GATT device name
            named(0x17488, lambda n: _u32(len(n.encode()))),      # ... and its length
            named(0x17254, scan_name, accepts=(bytes([len(OLD_NAME) + 1, 9]) + OLD_NAME + pad,)),  # scan response name
            named(0xA214, lambda n: bytes([len(n.encode()) + 2, 0xA1])),   # scan response length immediate
            # the advertising data's short name (8BitDo's "8BitDo Ultimate" for the default), which a host may name the
            # controller by before it reads the full one; firmware named before this kept 8BitDo's there
            named(0x17274, adv_data, unnamed=(adv_data(NAME.decode()),)),
            named(0xA20C, adv_len, unnamed=(adv_len(NAME.decode()),)),   # ... its length immediate: movs r1, #n
        ), group="bt_mode", name=NameSlot("Bluetooth name", NAME.decode(), OLD_NAME_LEN, (0x172DC, OLD_NAME_LEN), _read_bt_name, utf8=True)),
        # SInput (2e8a:10c6) over Bluetooth, for SDL's SInput driver (firmware-src/sinput.c); experimental: works with Steam on a Steam Deck,
        # where Steam's SDL 3b2bc951 (Oct 2026) still falls back to its generic mapping on about half of the reconnects.
        # The same regions as bt_xbox where both write, so the two are one group; rumble comes with it.
        Recipe("bt_sinput", "SInput gamepad over Bluetooth (experimental)", (), (
            Edit(PACKER_SLOT[0], _blob("sinput.bin").ljust(slot, b"\0"),   # pack_sinput and sinput_write
                 accepts=(_blob("sinput131spk.bin").ljust(slot, b"\0"),   # with the keys that only hid star and square
                          _blob("sinput131s.bin").ljust(slot, b"\0"))),   # before the Vibration strength and the paddles' chord
            Edit(0x18390, _blob("sinputkeys.bin").ljust(0x70, b"\0"), added=True),   # star and square only paddles (sinputkeys.s)
            Edit(0xD266, _blob("sinputhooka.bin"), added=True,      # the scan task's turbo chord: none over Bluetooth
                 accepts=(_blob("sinputhooka131spk.bin"),)),        # ... the earlier keys': without star
            Edit(0xD270, _blob("sinputhookb.bin"), added=True,      # ... and its paddle-mapping chord: none over Bluetooth
                 accepts=(_blob("sinputhookb131spk.bin"),)),        # ... the earlier keys': without square
            Edit(0xC3E2, _blob("sinputhookc.bin"), added=True),     # the scan step: no mapping and no turbo over Bluetooth
            Edit(LONG_RUMBLE_CODE[0], _blob("sinputrumble.bin").ljust(LONG_RUMBLE_CODE[1] - LONG_RUMBLE_CODE[0], b"\0"),
                 added=True),   # sinput_rumble (the Vibration strength) and ring_paddles (L4 + R4 leave the Home ring alone)
            Edit(0x18274, (_blob("sinput-map.bin").ljust(SINPUT_TABLES - 0x18274, b"\0") + _blob("sinputdata.bin"))
                 .ljust(len(_blob("report-map.bin")), b"\0"),       # the Report Map, then pack_sinput's tables
                 accepts=tuple((_blob("sinput-map.bin").ljust(SINPUT_TABLES - 0x18274, b"\0") + _blob(f))
                               .ljust(len(_blob("report-map.bin")), b"\0")
                               for f in ("sinputdata131m.bin",        # before the reply waited for an MTU it fits
                                         "sinputdata131s.bin"))),   # before ring_paddles' call
            Edit(0x177A0, _u32(len(_blob("sinput-map.bin")))),       # Report Map attribute: length
            Edit(0x177A8, _u32(0x18274)),                            # ... and value pointer
            Edit(0x17764, _u32(SINPUT_WRITE | 1)),                   # output report (ID 3, 47 bytes) write callback
            Edit(0x173C0, bytes.fromhex("028a2ec6100100")),          # PnP ID: USB-IF, 2e8a:10c6, v0001
            Edit(0x18098, bytes.fromhex("0302")),                    # output report reference: ID 3, output
            Edit(0x172C0, bytes.fromhex("c403")),                    # GAP appearance: gamepad
            named(0x172DC, bt_name, sinput),                         # GATT device name ...
            named(0x17488, lambda n: _u32(len(n.encode())), sinput), # ... and its length (stock's for the default name)
            named(0x17254, scan_name, sinput),                       # scan response name
            named(0xA214, lambda n: bytes([len(n.encode()) + 2, 0xA1]), sinput),   # scan response length immediate (stock's too)
            named(0x17274, adv_data, sinput, unnamed=(adv_data(sinput),)),   # the advertising data's short name, as bt_xbox
            named(0xA20C, adv_len, sinput, unnamed=(adv_len(sinput),)),
            Edit(0x181A4, (72).to_bytes(2, "little")),               # ATT MTU the controller accepts: 72, not 23 (the 63-byte reply)
            Edit(0xA17A, bytes([0x50, 0xA1])),                       # L2CAP reassembly buffer size: 80, not 32 (the 47-byte command) ...
            Edit(0xA264, _u32(0x840000 + SINPUT_RX[0] - 0x6000)),    # ... at RAM 0x84131c instead of 0x8436c0, whose next byte is in use
            Edit(SINPUT_RX[0], bytes(SINPUT_RX[1] - SINPUT_RX[0])),
        ), group="bt_mode", experimental=True,
           name=NameSlot("Bluetooth name", SINPUT_NAME.decode(), OLD_NAME_LEN, (0x172DC, OLD_NAME_LEN), _read_bt_name, utf8=True)),
        Recipe("bt_rumble", "Rumble over Bluetooth", ("bt_xbox",), (
            Edit(0x18390, _blob("rumble.bin").ljust(0x70, b"\0"),
                 accepts=(_blob("rumble02.bin").ljust(0x70, b"\0"), _blob("rumble03.bin").ljust(0x70, b"\0"))),
        )),
        Recipe("bt_rumble_long", "Long rumble over Bluetooth", ("bt_rumble",), (
            Edit(LONG_RUMBLE_CODE[0], _blob("longrumble.bin").ljust(LONG_RUMBLE_CODE[1] - LONG_RUMBLE_CODE[0], b"\0")),
            Edit(0xFA72, _blob("lrhooka.bin")),                  # motor_set: any set with a hold ends the repeats
            Edit(0xFA88, _blob("lrhookb.bin")),                  # motor_set: once the hold runs out, the next repeat, while connected
            Edit(0x17764, _blob("lrwrite.bin")),                 # the write callback: long_write, rumble_write and then the repeats
        )),
        Recipe("cable_360", "Xbox 360 controller over cable", (), (
            Edit(0x17994, bytes.fromhex("ffffff")),              # class, subclass, protocol
            Edit(0x17998, bytes.fromhex("5e048e02")),            # 045e:028e
            # the cable's USB product string, CABLE_NAME unless another is chosen; firmware with 8BitDo's name here (the
            # dongle's too) reads as this tweak as well. The "Wired Controller" one at 0x179f4 is the battery-less 2C Wired's, picked at 0xe902
            named(0x1792C, cable_name),
            named(0xE91C, lambda n: bytes([2 + 2 * len(n)])),     # ... and the length it's sent with: movs r3, #n
        ), "cable", name=NameSlot("Name over cable", STOCK_CABLE_NAME, 38, (0x1792C, 0x4E), _read_usb_string, CABLE_NAME)),
        # the same name by cable without the Xbox 360 identity (2dc8:310a): only cable_360's name edits, so the two are one
        # group, and with cable_360 installed these regions are its (identify). With 8BitDo's name it changes nothing.
        Recipe("cable_name", "Name over cable", (), (
            named(0x1792C, cable_name),
            named(0xE91C, lambda n: bytes([2 + 2 * len(n)])),
        ), "cable", name=NameSlot("Name over cable", STOCK_CABLE_NAME, 38, (0x1792C, 0x4E), _read_usb_string, CABLE_NAME)),
        Recipe("dim_leds", "Dimmer LEDs", (), (
            Edit(0x7738, _blob("led.bin")),                      # main_tick, run from RAM at 0x1738
            Edit(0xA43C, _blob("hook.bin")),                     # main loop calls main_tick instead of 0xfaa0
        )),
        *(Recipe(key + at, title, (), (
            Edit(0xA3FA, b"\0"),                                 # the ring doesn't light up at startup
            Edit(0xD4F0, _blob(f"ringhook{form}.bin")),          # LED task calls ring_tick for the ring
            Edit(0xF83C, _blob(f"vhooka{form}.bin"), accepts=() if form else (_blob("vhooka10.bin"),)),   # vendor commands reach ring_vendor (since 1.2 through the battery command)
            Edit(0xF842, _blob(f"vhookb{form}.bin"), accepts=() if form else (_blob("vhookb10.bin"),)),
            Edit(0xA484, _blob(f"pollhook{form}.bin"), superseded_by="cpu_rest"),  # main loop samples the L4 + R4 chord; cpu_rest takes the call over
            Edit(0x7640, bytes(0x90)),                           # dead RAM code, now the ring's and settings' state
            Edit(0x76D0, level.to_bytes(2, "little")),           # the level installed
            Edit(RING_CODE[0], _blob(f"ringtail{form}.bin").ljust(RING_CODE[1] - RING_CODE[0], b"\xff"),
                 accepts=() if form else tuple(_blob(f).ljust(RING_CODE[1] - RING_CODE[0], b"\xff") for f in ("ringtail10.bin", "ringtail12b.bin", "ringtail131.bin", "ringtailblink.bin", "ringtail131s.bin", "ringtailbreathe.bin"))),   # 1.0-1.1.1's (alerts at 15 % and 5 %), 1.2 beta's (no battery command), 1.3.1's (the buzz setting a whole byte), the last blinking one (charging, low battery), the sinput branch's, and the breathing one before SInput's paddles
        ), "ring", earlier_form_of=key if form else None)
            for form, at in (("", ""), ("03", "@0.3")) for key, title, level in RING_LEVELS),
        *(Recipe(f"{key}@0.2", title, (), (
            Edit(0xA3FA, b"\0"),
            Edit(0xD4F0, _blob("ringhook02.bin")),
            Edit(0x7640, _blob("ring02.bin").ljust(0x90, b"\0")),
            Edit(0x76D0, level.to_bytes(2, "little")),
        ), "ring", earlier_form_of=key) for key, title, level in OLD_RING_LEVELS),
        Recipe("battery_alerts", "Battery alerts", (), (
            Edit(ALERTS_FLAG, b"\1"),
        ), requires_group="ring"),
        Recipe("settings", "Controller settings", (), (
            Edit(0xDCE6, _blob("hgamea.bin")),                   # the games' rumble over 2.4 GHz ...
            Edit(0xEAF4, _blob("hgameb.bin")),                   # ... and by cable, at the chosen intensity
            Edit(0xA0F8, _blob("hbuzza.bin")),                   # vibrating on connecting, Bluetooth ...
            Edit(0xDAA8, _blob("hbuzzb.bin")),                   # ... and 2.4 GHz
            Edit(0xD1C8, _blob("hidle.bin")),                    # the idle limit, from the settings
            Edit(0x6A90, _blob("hstickl.bin")),                  # each stick's dead zone code, run from RAM at 0xa90 ...
            Edit(0x6ABC, _blob("hstickr.bin")),                  # ... and 0xabc
            Edit(0xC910, _blob("hscan.bin")),                    # the button scan: triggers and remapping
            Edit(0x7210, _blob("sram.bin").ljust(0xC0, b"\0")),   # scan_hook, run from RAM at 0x1210 (dead RAM code)
            Edit(SETTINGS_FLAG, b"\1"),                          # the code is there with any Home ring level: this says it's in use
        ), requires_group="ring"),
        # the hold time and the restart are chosen at install, a byte in home_task's code: the same in every mode, no setting.
        # It needs settings for the RAM its count is kept in (S.home_count).
        Recipe("home_hold", "Home hold time", ("settings",), (
            Edit(0xA478, _blob("hhome.bin")),                    # the main loop's 100 ms call to the Home hold check, now home_task
            Edit(0x7764, _blob("home.bin")[:HOME_CFG - 0x7764]), # home_task, run from RAM at 0x1764 (dead RAM code after main_tick) ...
            Edit(HOME_CFG, home_hold_byte(HOME_STOCK), text=home_hold_byte),   # ... its choice ...
            Edit(HOME_CFG + 1, _blob("home.bin")[HOME_CFG + 1 - 0x7764:],      # ... and the rest
                 accepts=(_blob("home131m.bin")[HOME_CFG + 1 - 0x7764:],)),    # before star and square counted as other input
        ), requires_group="ring", name=NameSlot("Home hold", HOME_STOCK, 14, (HOME_CFG, 1), _read_home_hold)),
        # Fixes, both parts or one (group "idle": the main loop's idle call has one entry per choice, settings.c idle_mode).
        Recipe("fixes", "Fixes", (), (
            Edit(0xA480, _blob("hidletask.bin"),                 # sticks count as activity; a lost connection searches for its full time
                 accepts=(_blob("hidletask131.bin"),)),          # 1.3.1's, before the split, when idle_task was the only entry
            Edit(0xEA88, _blob("hunplug.bin")),                  # unplugging in the Bluetooth position restarts, to find the Mac at once
        ), group="idle", requires_group="ring"),
        Recipe("idle_sticks", "Sticks keep it awake", (), (
            Edit(0xA480, _blob("hidlesticks.bin")),
        ), group="idle", requires_group="ring"),
        Recipe("idle_reconnect", "Faster reconnect", (), (
            Edit(0xA480, _blob("hidlereconnect.bin")),
            Edit(0xEA88, _blob("hunplug.bin")),
        ), group="idle", requires_group="ring"),
        Recipe("ota_block", "Bluetooth firmware updates closed", (), (   # with every Home ring install, never shown (Fixes had it before)
            Edit(0x178CC, _blob("hota.bin")),                    # the unencrypted Bluetooth firmware update's write handler
        ), requires_group="ring"),
        Recipe("stick_precision", "Finer stick movement", (), (
            *(Edit(a, bytes([STICK_THRESHOLD])) for a in (0xB1F2, 0xB208, 0xB220, 0xB238)),  # the jitter filter's threshold
            Edit(0xA2DC, _blob("hsweep.bin")),                   # two ADC passes per report, so its average means something
        ), requires_group="ring"),
        Recipe("cpu_rest", "Processor rest between radio events", (), (
            Edit(0xA484, _blob("resthook.bin"), superseded_by="battery_log"),  # the main loop's 100 ms call feeds the watchdog first; takes over the ring's pollhook
            Edit(0x6020, _blob("wdog.bin").ljust(0x94, b"\0")),  # rest_main_poll, run from RAM at 0x20 (dead RAM code)
            Edit(0x848C, _blob("stall.bin").ljust(0x74, b"\0")), # stall_hook, run from RAM at 0x248c (dead RAM code)
            Edit(0xA4AE, _blob("hstall.bin")),                   # the Bluetooth branch's motor call, then the stall
            Edit(REST_FLAG, b"\1"),
        ), requires_group="ring"),
        Recipe("battery_log", "Battery log", ("cpu_rest",), (   # installed with Processor rest, never shown
            Edit(0x9964, _blob("battlog.bin").ljust(LOG_CODE[1] - 0x9964, b"\0"),   # log_main_poll and battlog_poll, in the dead soft-float subtraction
                 accepts=(_blob("battlog11.bin").ljust(LOG_CODE[1] - 0x9964, b"\0"),)),   # 1.1's, which unlocked the flash before each record
            Edit(LOG_CODE[1], bytes(LOG_CODE[2] - LOG_CODE[1]), superseded_by="multi_host"),  # the rest of the dead subtraction, zero as 1.1 and 1.2 install it
            Edit(0xA484, _blob("loghook.bin")),                  # the main loop's 100 ms call: the log first, then rest_main_poll
        )),
        Recipe("battery_table", "Battery level from a measured discharge", (), (   # in every install, never shown
            Edit(0x9CEC, _blob("battpct.bin").ljust(0x9D40 - 0x9CEC, b"\0")),   # battery_pct, in the dead count-leading-zeros and ffs
            Edit(0xB5B6, _blob("hpcta.bin")),                    # 0xb5a8 jumps over stock's linear formula ...
            Edit(0xB5C0, _blob("hpctb.bin")),                    # ... to the call that now gives the voltage to battery_pct
            Edit(0xB62C, _u32(3300)),                            # 1 % without smoothing only below 3300 mV, not below 3499
        )),
        Recipe("bt_plain_icon", "No keyboard icon in macOS's battery widget", ("bt_xbox",), (   # with bt_xbox, never shown
            # Telink's HID template has a Boot Keyboard Input Report (0x2a22, attribute 20), which makes macOS take the
            # controller for a keyboard (bluetoothd: "Detected keyboard LE HID"); a real Xbox pad has none. Another UUID,
            # which nothing reads, leaves the attribute where it is.
            Edit(0x172BB, bytes.fromhex("22ff")),                # its UUID in attribute 19, the characteristic declaration
            Edit(0x17422, bytes.fromhex("22ff")),                # and attribute 20's type
        )),
        Recipe("ble_interval", "Bluetooth connection request of 12.5 ms", (), (
            Edit(0xA0DE, bytes.fromhex("0aa00aa100a2c8a3"), superseded_by="ble_fast"),  # min = max 12.5 ms, latency 0, timeout 2 s, instead of 7.5 ms and latency 59
        )),
        Recipe("fast_scan", "Faster button reading", (), (
            Edit(0xD288, (40000).to_bytes(4, "little")),         # the scan period, in 16 MHz ticks: 2.5 ms instead of 5
            Edit(0xC8E2, bytes.fromhex("13aa")),                 # Home still needs 50 ms held: 20 scans
            Edit(0xC8E6, bytes.fromhex("14a2")),
            Edit(0xC640, bytes.fromhex("0bae")),                 # turbo still switches every 30 ms: 12 scans
        )),
        Recipe("ble_fast", "Faster Bluetooth input", ("ble_interval",), (
            Edit(0xA0DE, bytes.fromhex("06a006a100a2c8a3")),     # min = max 7.5 ms, the shortest Bluetooth allows; latency 0, timeout 2 s
        )),
        Recipe("multi_host", "Several Bluetooth devices", (), (   # four channels, each with its own address (multihost.c)
            Edit(0x8544, _blob("mhcount.bin").ljust(0x86A0 - 0x8544, b"\0")),   # mh_count, in the dead multi-word multiply
            Edit(LOG_CODE[1], _blob("mhcode.bin").ljust(LOG_CODE[2] - LOG_CODE[1], b"\0")),   # the rest, after the battery log's code
            Edit(0xA118, _blob("mhhooka.bin")),                  # the Bluetooth init's copy of the address: the channel's instead
            Edit(0xA198, _blob("mhhookb.bin")),                  # its bond count, which decides the advertising to the newest host
        )),
    )}


DEFAULT_NAMES = {a: NAME.decode() for a in (0x172DC, 0x17488, 0x17254, 0xA214, 0x17274, 0xA20C)} | {a: STOCK_CABLE_NAME for a in (0x1792C, 0xE91C)}
RECIPES: dict[str, Recipe] = _make()


def _constants(stock_sha256, region_sha256, remainder_sha256):
    if stock_sha256 is None or region_sha256 is None or remainder_sha256 is None:
        from . import stock_hashes
        return (stock_sha256 or image.STOCK_SHA256, region_sha256 or stock_hashes.REGION_SHA256,
                remainder_sha256 or stock_hashes.REMAINDER_SHA256)
    return stock_sha256, region_sha256, remainder_sha256


def whole(img: bytes) -> bytes:
    """The whole app area: a v1.09 payload gets its blank tail."""
    return img + b"\xff" * (image.APP_SIZE - BANK_A_SIZE) if len(img) == BANK_A_SIZE else img


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _region(img: bytes, e: Edit) -> bytes:
    return img[e.addr - BASE:e.addr - BASE + e.size]


def masked(img: bytes) -> bytes:
    """The app area with every edit region zeroed: what no recipe touches."""
    out = bytearray(img)
    for r in RECIPES.values():
        for e in r.edits:
            out[e.addr - BASE:e.addr - BASE + e.size] = bytes(e.size)
    return bytes(out)


def build(stock: bytes, keys, stock_sha256=None, region_sha256=None, remainder_sha256=None, names=None) -> bytes:
    """The app area: stock plus the chosen tweaks, each name slot with its default or the name in names (recipe -> text;
    "" is the default too). Refuses anything but stock, an unknown tweak, a missing dependency or a name that isn't one."""
    stock_sha, regions, _ = _constants(stock_sha256, region_sha256, remainder_sha256)
    names = {k: v for k, v in (names or {}).items() if v != ""}
    if len(stock) != BANK_A_SIZE or _sha(stock) != stock_sha:
        raise RecipeError("the base image is not stock v1.09 bank A")
    keys = list(keys)
    for k in keys:
        if k not in RECIPES or RECIPES[k].earlier_form_of:
            raise RecipeError(f"unknown tweak {k!r}")
    for k in keys:
        for need in RECIPES[k].requires:
            if need not in keys:
                raise RecipeError(f"{k} needs {need}")
        if RECIPES[k].requires_group and not any(RECIPES[o].group == RECIPES[k].requires_group for o in keys):
            raise RecipeError(f"{k} needs a Home ring level")
    groups = [RECIPES[k].group for k in keys if RECIPES[k].group]
    dup = next((g for g in groups if groups.count(g) > 1), None)
    if dup:
        raise RecipeError({"ring": "choose only one Home ring level", "idle": "choose Fixes or one of its parts, not both",
                           "cable": "choose the Xbox 360 controller over cable or the name over cable, not both: the first has the name too"}.get(dup, "choose only one Bluetooth mode"))
    for k, text in names.items():
        slot = RECIPES[k].name if k in RECIPES else None
        if slot is None or k not in keys:
            raise RecipeError(f"a name for {k}, which isn't being installed or has no name")
        if not valid_name(text, slot.max_len, slot.utf8):
            raise RecipeError(f"The {slot.label.lower()} must be 1 to {slot.max_len} characters of letters, digits, spaces and "
                              "punctuation, without spaces at either end" + (" (a letter such as ä counts as two)." if slot.utf8 else "."))
    base = whole(stock)
    img = bytearray(base)
    for key, r in RECIPES.items():  # recipe order: a dependent's edit lands over the one it supersedes
        if key not in keys:
            continue
        for e in r.edits:
            if _sha(_region(base, e)) != regions[(e.addr, e.size)]:
                raise RecipeError(f"{key}: stock bytes at {e.addr:#x} are not as expected")
            img[e.addr - BASE:e.addr - BASE + e.size] = e.text(names[key]) if e.text and key in names else e.new
    return bytes(img)


def _taken_over_by(o: Edit, e: Edit) -> bool:
    """Whether e's recipe takes o's region over, itself or through the recipes that take it over in turn."""
    k = o.superseded_by
    while k:
        if e in RECIPES[k].edits:
            return True
        k = next((x.superseded_by for x in RECIPES[k].edits if x.addr == o.addr), None)
    return False


def _covered_out(present: set) -> set:
    """Without a recipe whose edits are all at regions of another installed recipe of its group: those bytes are that
    one's (cable_name's two name edits are cable_360's too)."""
    regions = {k: {(e.addr, e.size) for e in RECIPES[k].edits} for k in present}
    return {k for k in present if not any(o != k and RECIPES[k].group and RECIPES[o].group == RECIPES[k].group
                                          and regions[k] < regions[o] for o in present)}


def identify(bank_a: bytes, stock_sha256=None, region_sha256=None, remainder_sha256=None) -> State:
    """Which tweaks an app area holds, or unknown if any edit region is neither stock nor a tweak's, or the rest differs.
    A bare payload counts as having a blank tail."""
    _, regions, remainder = _constants(stock_sha256, region_sha256, remainder_sha256)
    bank_a = whole(bank_a)
    if len(bank_a) != image.APP_SIZE or _sha(masked(bank_a)) != remainder:
        return State(False)

    held = {}   # (addr, size) of each name edit -> the name its recipe's slot reads back, if every name edit agrees
    accepted = set()   # (addr, size) of edits that hold an earlier version's bytes
    for k, r in RECIPES.items():
        text = r.name and r.name.read(bank_a[r.name.at[0] - BASE:r.name.at[0] - BASE + r.name.at[1]])
        if text is not None and all(_region(bank_a, e) in (e.text(text), *e.unnamed) for e in r.edits if e.text):
            held |= {(e.addr, e.size): text for e in r.edits if e.text}
            accepted |= {(e.addr, e.size) for e in r.edits if e.text and _region(bank_a, e) != e.text(text)}

    def edit_state(e):
        got = _region(bank_a, e)
        if e.text and (e.addr, e.size) in held:   # a name, which may happen to equal 8BitDo's bytes here: as the recipe's other edits
            return "any" if _sha(got) == regions[(e.addr, e.size)] else "new"
        if got == e.new or got in e.accepts:
            if got != e.new:
                accepted.add((e.addr, e.size))
            return "new"
        if _sha(got) == regions[(e.addr, e.size)]:
            return "any" if e.added else "stock"   # an added edit's earlier version: as its recipe's other edits
        # the region a tweak takes over from another's (noop callback -> rumble) reads as untouched while the other is present,
        # also down a chain (the ring's pollhook -> cpu_rest's resthook -> battery_log's loghook)
        if any(o.addr == e.addr and _taken_over_by(o, e) and got == o.new.ljust(e.size, b"\0")
               for r in RECIPES.values() for o in r.edits):
            return "stock"
        return "other"

    plain = {k: [x for x in (edit_state(e) for e in r.edits if e.superseded_by is None) if x != "any"] for k, r in RECIPES.items()}
    present = _covered_out({k for k, s in plain.items() if s and all(x == "new" for x in s)})
    chosen = {RECIPES[k].group for k in present} - {None}
    def excluded(k):   # another option of its group is installed, or of a recipe it needs: its regions are that option's
        r = RECIPES[k]
        return (r.group in chosen and k not in present) or any(excluded(n) for n in r.requires)
    owned = [(e.addr, e.addr + e.size) for k in present for e in RECIPES[k].edits]
    free = lambda e: not any(a < e.addr + e.size and e.addr < b for a, b in owned)
    for k, r in RECIPES.items():
        if excluded(k):  # the group's other options share regions with the installed one; any region of theirs it
            if any(edit_state(e) not in ("stock", "any") for e in r.edits if free(e)):   # doesn't own must be stock
                return State(False)
            continue
        s = plain[k] + [x for x in (edit_state(e) for e in r.edits if e.superseded_by is not None and e.superseded_by not in present) if x != "any"]
        if "other" in s or ("new" in s and "stock" in s):
            return State(False)
    def holds(k):   # every edit it still owns is its own; one whose edits all equal 8BitDo's bytes is absent
        s = [edit_state(e) for e in RECIPES[k].edits if e.superseded_by not in present]
        return all(x in ("new", "any") for x in s) and not (s and all(x == "any" for x in s))
    present = _covered_out({k for k in RECIPES if holds(k)})
    for k in present:
        if any(need not in present for need in RECIPES[k].requires):
            return State(False)
        if RECIPES[k].requires_group and not any(RECIPES[o].group == RECIPES[k].requires_group for o in present):
            return State(False)
    keys = {RECIPES[k].earlier_form_of or k for k in present}
    chosen_names = {k: held[(e.addr, e.size)] for k in present for e in RECIPES[k].edits if e.text and (e.addr, e.size) in held}
    older = any((e.addr, e.size) in accepted or (e.added and _sha(_region(bank_a, e)) == regions[(e.addr, e.size)])
                for k in present for e in RECIPES[k].edits if (not e.text or e.unnamed) and e.superseded_by not in present)
    return State(True, tuple(sorted(keys)), any(RECIPES[k].earlier_form_of for k in present), names=chosen_names, older=older)
