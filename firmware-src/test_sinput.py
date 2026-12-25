#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Native test of sinput.c: compile it for the host (-DHOST) as a shared library, drive it with ctypes, and read what
it sends the way SDL's HIDAPI SInput driver does (SDL_hidapi_sinput.c: HIDAPI_DriverSInput_HandleStatePacket,
RetrieveSDLFeatures, ProcessSDLFeaturesResponse). The meaning of the 2C's state comes from the stock firmware and
upstream's pack_xbox, not from the C. Also checks sinput-report-map.hex against the SInput library's descriptor.
The TC32 build is done by build.sh."""
import ctypes, os, random, struct, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
STUBS = r"""
typedef unsigned char u8; typedef unsigned short u16; typedef unsigned int u32;
u32 BTN; u16 LX, LY, RX, RY, LT, RT; u8 PCT, FULL, PD, PENDING;
u32 PREP_BUF; u16 PREP_SIZE; u16 EFF_MTU; u8 LL_BUSY, RUN[3]; u8 UNIT_ID[6];
u32 RING_CODE; u8 RING_INIT;
int notify_ret[2];              /* what a send returns: [0] handle 0x19, [1] handle 0x1d */
#include "settings.h"
struct settings SETTINGS_RAM; u8 SETTINGS_FLAG;
void set_vibration(int flag, int loaded, int pct) { SETTINGS_FLAG = flag; SETTINGS_RAM.loaded = loaded; SETTINGS_RAM.f[F_VIBRATION] = pct; }
int calls, after_calls, after_arg, l2_calls, l2_cid, l2_bad;
int n_handle[4], n_len[4], n_conn[4]; u8 n_data[4][64];
int split;                      /* sends the stack would have cut into pieces */
int l2cap_send(int conn, int cid, const u8 *h, int hl, const u8 *p, int len) {   /* an ATT notification: as ble_notify */
    int i, handle = h[1] | h[2] << 8;
    l2_calls++; l2_cid = cid;
    if (hl + len > EFF_MTU) split++;           /* as the stack (0x1484c): no refusal, pieces of MTU - 3 and 0 returned */
    i = calls++ & 3;
    if (hl != 3 || h[0] != 0x1b) l2_bad++;
    n_conn[i] = conn; n_handle[i] = handle; n_len[i] = len;
    for (int k = 0; k < len && k < 64; k++) n_data[i][k] = p[k];
    return notify_ret[handle == 0x1d];
}
int motor_calls; u32 motor_args[3];
int ble_notify(int conn, int handle, u8 *p, int len) {
    int i = calls++ & 3;
    n_conn[i] = conn; n_handle[i] = handle; n_len[i] = len;
    for (int k = 0; k < len && k < 64; k++) n_data[i][k] = p[k];
    return notify_ret[handle == 0x1d];
}
void after_notify(int r) { after_calls++; after_arg = r; }
void motor_set(u32 s, u32 w, u32 h) { motor_calls++; motor_args[0] = s; motor_args[1] = w; motor_args[2] = h; }
"""

# HandHeldLegend/SINPUT-LIB-HID sinput_lib_hid.c k_sinput_hid_report_descriptor (MIT-0), 139 bytes.
HHL = bytes.fromhex(
    "05010905a101"
    "8501" "0600ff0901150025ff750895028102"
    "0509190129201500250175019520 8102"
    "050109300931093209350933093416008026ff7f751095068102"
    "0600ff" "0920150026ffff752095018102" "092116008026ff7f751095068102" "0922150026ff007508951d8102"
    "8502" "0923150026ff007508953f8102"
    "8503" "0924150026ff007508952f9102"
    "c0".replace(" ", ""))
MOTION = bytes.fromhex("0920150026ffff752095018102" "092116008026ff7f751095068102" "0922150026ff007508951d8102")

# 2C button word bits (stock firmware): name -> bit. square and star are the two buttons below Select and Start:
# square 27 (stock's paddle-mapping key, 0xccc4; jgus's 2.4 GHz relay showed it on hardware), star 16 (stock's turbo key:
# the turbo setter 0xca44 runs while it is held, 0xcc8c). Bit 28 is the mode switch's Bluetooth position, not a button.
W = dict(start=0, l3=1, r3=2, select=3, x=4, y=5, right=6, left=7, down=8, up=9, lb=10, rb=11, b=12, a=13, star=16,
         home=17, r4=25, l4=26, square=27)
BT_POSITION = 1 << 28
# SDL gamepad button each 2C button must reach (Xbox layout: A south, B east), by SInput bit. SDL_gamepad.c maps the
# first four joystick buttons to a b x y (South East West North), whatever SDL_hidapi_sinput.c names the bits. The four
# paddles, as Steam numbers them: R4 P1, star P2, L4 P3, square P4.
SINPUT_BIT = dict(a=0, b=1, x=2, y=3, up=4, down=5, left=6, right=7, l3=8, r3=9, lb=10, rb=11, square=14, star=15,
                  start=16, select=17, home=18, l4=20, r4=21)
# The SDL gamepad button each 2C button reaches (the d-pad is SDL's hat).
SDL_NAME = dict(a="a", b="b", x="x", y="y", l3="leftstick", r3="rightstick", lb="leftshoulder", rb="rightshoulder",
                start="start", select="back", home="guide", r4="paddle3", star="paddle1", l4="paddle4", square="paddle2")


UNIT = bytes(range(0x31, 0x41))     # a flash chip's 16-byte unique ID (made up)


def stock_unit_id(uid):
    """What stock keeps at 0x8439d8 from the flash chip's 16-byte unique ID (0xf87c at boot, read by 0xff9c/0xff38 with
    command 0x4b): bytes 0-5 of the halves XORed, then bytes 6-7 of the halves XORed and added to the last two."""
    i = [uid[k] ^ uid[k + 8] for k in range(6)]
    i[4] = (i[4] + (uid[14] ^ uid[6])) & 0xff
    i[5] = (i[5] + (uid[15] ^ uid[7])) & 0xff
    return bytes(i)


def stock_first_address(unit_id):
    """The address stock gives a blank address sector (0xd698, saved to 0x76000), little-endian as stored. Every
    pairing after that adds one to it (0xd724), so the address in the sector moves but this one does not."""
    return bytes([unit_id[2] ^ unit_id[5], unit_id[1] ^ unit_id[4], unit_id[0] ^ unit_id[3], 0xd8, 0x17, 0xe4])


def bluetoothctl(addr):
    """An address (little-endian, as the controller stores it) as bluetoothctl and BlueZ show it."""
    return ":".join("%02X" % b for b in reversed(addr))


def build():
    d = tempfile.mkdtemp(prefix="sinput-test-")
    with open(os.path.join(d, "stubs.c"), "w") as f:
        f.write(STUBS)
    so = os.path.join(d, "sinput.so")
    subprocess.run(["cc", "-shared", "-fPIC", "-O1", "-Wall", "-Werror", "-DHOST", "-I", HERE, "-o", so,
                    os.path.join(HERE, "sinput.c"), os.path.join(d, "stubs.c")], check=True)
    return ctypes.CDLL(so)


def parse_descriptor(m):
    """{(kind, report_id): payload bytes} from a HID report descriptor (short items only)."""
    i, rid, size, count, sizes = 0, 0, 0, 0, {}
    while i < len(m):
        p = m[i]
        n = (0, 1, 2, 4)[p & 3]
        v = int.from_bytes(m[i + 1:i + 1 + n], "little")
        tag = p & 0xfc
        if tag == 0x84: rid = v
        elif tag == 0x74: size = v
        elif tag == 0x94: count = v
        elif tag in (0x80, 0x90, 0xb0):
            k = {0x80: "in", 0x90: "out", 0xb0: "feature"}[tag]
            sizes[(k, rid)] = sizes.get((k, rid), 0) + size * count
        i += 1 + n
    return {k: v // 8 for k, v in sizes.items()}


class Sdl:
    """What SDL does with the packets, over Windows HID: every input read is padded to the longest input report + ID."""

    def __init__(self, read_len):
        self.read_len = read_len

    def read(self, rid, value):
        return bytes([rid]) + value + bytes(self.read_len - 1 - len(value))

    def features(self, pkt):
        assert len(pkt) == 64 and pkt[0] == 2 and pkt[1] == 2, "SDL ignores this as the features reply"
        d = pkt[2:]
        f = dict(version=d[0] | d[1] << 8, rumble=bool(d[2] & 1), leds=bool(d[2] & 2), accel=bool(d[2] & 4),
                 gyro=bool(d[2] & 8), lstick=bool(d[2] & 0x10), rstick=bool(d[2] & 0x20), ltrig=bool(d[2] & 0x40),
                 rtrig=bool(d[2] & 0x80), touch=bool(d[3] & 1), type=d[4], face=d[5] >> 5, sub=d[5] & 0x1f,
                 poll_us=d[6] | d[7] << 8, masks=list(d[12:16]), touchpads=d[16],
                 serial="%.2x-%.2x-%.2x-%.2x-%.2x-%.2x" % tuple(d[18:24]))
        return f

    def state(self, pkt):
        assert pkt[0] == 1
        s16 = lambda i: struct.unpack_from("<h", pkt, i)[0]
        bits = int.from_bytes(pkt[3:7], "little")
        return dict(plug=pkt[1], charge=pkt[2], bits=bits, lx=s16(7), ly=s16(9), rx=s16(11), ry=s16(13), lt=s16(15),
                    rt=s16(17))

    @staticmethod
    def setup(f):
        """SDL_hidapi_sinput.c DeviceDynamicEncodingSetup and the button count after it: (the usage masks SDL keeps,
        as a 32-bit word, and the styles it packs into the GUID's version)."""
        m = f["masks"]
        mask = [0xff, 0, 0x01, 0]                             # ABXY + d-pad; Start
        lb, rb = m[1] & 0x04, m[1] & 0x08
        bumper = 2 if lb and rb else 1 if lb or rb else 0
        mask[1] |= (0x04 | 0x08) if bumper == 2 else lb or rb
        digital = m[1] & 0x30 != 0
        analog_t = f["ltrig"] or f["rtrig"]
        analog = 3 if f["lstick"] and f["rstick"] else 1 if f["lstick"] else 2 if f["rstick"] else 0
        mask[1] |= {3: 0x03, 1: 0x01, 2: 0x02, 0: 0}[analog]
        trigger = 3 if analog_t and digital else 1 if analog_t else 2 if digital else 0
        if trigger in (2, 3):
            mask[1] |= 0x30
        pg1, pg2 = m[1] & 0xc0 != 0, m[2] & 0x30 != 0
        paddle = 2 if pg1 and pg2 else 1 if pg1 else 0
        if paddle:
            mask[1] |= 0xc0
        if paddle == 2:
            mask[2] |= 0x30
        meta = 3 if m[2] & 0x08 else 2 if m[2] & 0x04 else 1 if m[2] & 0x02 else 0
        mask[2] |= (0, 0x02, 0x06, 0x0e)[meta]
        t1, t2 = m[2] & 0x40, m[2] & 0x80
        touch = 2 if t1 and t2 else 1 if t1 else 0
        mask[2] |= (0, 0x40, 0xc0)[touch]
        misc = {0x0f: 4, 0x07: 3, 0x03: 2, 0x01: 1}.get(m[3] & 0x0f, 0)
        mask[3] = (0, 0x01, 0x03, 0x07, 0x0f)[misc]
        version = analog
        for v, n in ((bumper, 3), (trigger, 4), (paddle, 3), (meta, 4), (touch, 3), (misc, 5)):
            version = version * n + v
        return int.from_bytes(bytes(mask), "little"), version

    @staticmethod
    def mapping(version):
        """SDL_gamepad.c SDL_CreateMappingStringForSInputGamepad / SDL_SInputStylesMapExtraction, buttons only:
        {joystick button index: gamepad button name}."""
        styles = []
        for n in (5, 3, 4, 3, 4, 3):                          # misc touch meta paddle trigger bumper
            styles.append(version % n)
            version //= n
        misc, touch, meta, paddle, trigger, bumper = styles
        analog = version % 4
        names = ["a", "b", "x", "y"]
        names += ["leftstick"] if analog in (1, 3) else []
        names += ["rightstick"] if analog in (2, 3) else []
        names += ["leftshoulder", "rightshoulder"][:bumper]
        misc_end = 2 + (0, 1, 2, 3, 4)[misc]
        if trigger == 2:
            names += ["lefttrigger", "righttrigger"]
        elif trigger == 3:
            misc_end = max(misc_end, 3)
            names += ["misc%d" % misc_end, "misc%d" % (misc_end + 1)]
            misc_end += 2
        if paddle:
            names += ["paddle2", "paddle1"]                   # SInput's left/right order
        names += ["start"]
        names += [[], ["back"], ["back", "guide"], ["back", "guide", "misc1"]][meta]
        if paddle == 2:
            names += ["paddle4", "paddle3"]
        if touch:
            names += ["touchpad"]
        if touch == 2:
            names += ["misc%d" % misc_end]
        names += ["misc%d" % (2 + i) for i in range((0, 1, 2, 3, 4)[misc])]
        return dict(enumerate(names))

    @staticmethod
    def buttons(mask, bits):
        """HIDAPI_DriverSInput_HandleStatePacket: the joystick buttons pressed. The d-pad bits are SDL's hat, and every
        other bit SDL keeps is the next joystick button, in bit order."""
        out, idx = set(), 0
        for k in range(32):
            if k in (4, 5, 6, 7) or not mask >> k & 1:
                continue
            if bits >> k & 1:
                out.add(idx)
            idx += 1
        return out, idx


def main():
    lib = build()
    run_at = dict(LINK=0, REPLIES=1, TICK=2)            # sinput.c's RUN bytes (0x8407dc-0x8407de)
    run = ctypes.addressof((ctypes.c_uint8 * 3).in_dll(lib, "RUN"))
    g = lambda t, n: t.from_address(run + run_at[n]) if n in run_at else t.in_dll(lib, n)
    fails = 0

    def check(cond, msg):
        nonlocal fails
        if not cond:
            fails += 1
            print("FAIL", msg)

    # --- the Report Map ------------------------------------------------------------------------------------------
    m = bytes.fromhex(open(os.path.join(HERE, "sinput-report-map.hex")).read())
    check(len(HHL) == 139, "HHL descriptor transcription is %d bytes, not 139" % len(HHL))
    check(HHL.replace(MOTION, b"") == m, "sinput-report-map.hex is not the SInput descriptor without its motion fields")
    sizes = parse_descriptor(m)
    check(sizes == {("in", 1): 18, ("in", 2): 63, ("out", 3): 47}, "report sizes %r" % sizes)
    check(len(m) <= 0x182d8 - 0x18274, "the map runs into the tables at 0x182d8")
    sdl = Sdl(1 + max(v for (k, _), v in sizes.items() if k == "in"))
    check(sdl.read_len == 64, "Windows read length %d: SDL needs 64 for the features reply" % sdl.read_len)

    def set_state(btn=0, lx=0x8000, ly=0x8000, rx=0x8000, ry=0x8000, lt=0, rt=0, pct=50, full=0, pd=0):
        g(ctypes.c_uint32, "BTN").value = btn
        for n, v in (("LX", lx), ("LY", ly), ("RX", rx), ("RY", ry), ("LT", lt), ("RT", rt)):
            g(ctypes.c_uint16, n).value = v
        g(ctypes.c_uint8, "PCT").value = pct
        g(ctypes.c_uint8, "FULL").value = full
        g(ctypes.c_uint8, "PD").value = pd

    def reset():
        for n in ("calls", "after_calls", "after_arg", "motor_calls"):
            g(ctypes.c_int, n).value = 0
        g(ctypes.c_uint8, "PENDING").value = 0
        nr = (ctypes.c_int * 2).in_dll(lib, "notify_ret")
        nr[0] = nr[1] = 0
        g(ctypes.c_uint16, "EFF_MTU").value = 72     # a connection whose burst is over
        g(ctypes.c_uint8, "LINK").value = 1
        g(ctypes.c_uint8, "REPLIES").value = 40
        g(ctypes.c_uint8, "LL_BUSY").value = 0
        lib.set_vibration(0xFF, 0, 0)   # no Settings tweak: blank flash at 0x18ff1
        g(ctypes.c_uint32, "RING_CODE").value = 0xFFFFFFFF   # no Home ring tweak
        g(ctypes.c_uint8, "RING_INIT").value = 0
        set_unit(UNIT)

    def set_unit(uid):
        """A controller whose flash chip has this unique ID: what stock leaves at 0x8439d8 at boot."""
        (ctypes.c_uint8 * 6).in_dll(lib, "UNIT_ID")[:] = list(stock_unit_id(uid))

    def sent(i):
        n = g(ctypes.c_int * 4, "n_len")[i]
        return (g(ctypes.c_int * 4, "n_conn")[i], g(ctypes.c_int * 4, "n_handle")[i],
                bytes((ctypes.c_uint8 * 64).from_buffer(g(ctypes.c_uint8 * 64 * 4, "n_data")[i]))[:n])

    def write(value):
        """The output report's write callback with a Telink ATT write packet: L2CAP length at [2..3], value at [9]."""
        n = 3 + len(value)
        pkt = bytes([0, 0, n & 0xff, n >> 8, 4, 0, 0x52, 0x21, 0x00]) + bytes(value)
        buf = (ctypes.c_uint8 * len(pkt)).from_buffer_copy(pkt)
        return lib.sinput_write(buf)

    # --- the state report, as SDL reads it ------------------------------------------------------------------------
    reset()
    rng = random.Random(1)
    cases = [dict(), dict(lx=0, ly=0, rx=0xffff, ry=0xffff, lt=0xff, rt=0x80)]
    cases += [dict(btn=1 << W[k]) for k in W]
    cases += [dict(btn=BT_POSITION), dict(btn=BT_POSITION | 1 << W["star"] | 1 << W["square"])]   # the switch is no button
    cases += [dict(btn=rng.getrandbits(32), lx=rng.getrandbits(16), ly=rng.getrandbits(16), rx=rng.getrandbits(16),
                   ry=rng.getrandbits(16), lt=rng.getrandbits(16), rt=rng.getrandbits(16), pct=rng.randrange(256),
                   full=rng.randrange(2), pd=rng.randrange(256)) for _ in range(2000)]
    for c in cases:
        reset()
        set_state(**c)
        lib.pack_sinput.restype = ctypes.c_int
        ret = lib.pack_sinput()
        check(g(ctypes.c_int, "calls").value == 1, "one notify per pass without a features request")
        conn, h, v = sent(0)
        check((conn, h, len(v)) == (0x40, 0x1d, 18), "state sent as %x %x %d" % (conn, h, len(v)))
        check(len(v) + 3 + 4 <= 27, "state does not fit one 27-byte link-layer packet")
        check(g(ctypes.c_int, "after_calls").value == 1 and ret == 0, "after_notify")
        s = sdl.state(sdl.read(1, v))
        full = {**dict(lx=0x8000, ly=0x8000, rx=0x8000, ry=0x8000, lt=0, rt=0, btn=0, pct=50, full=0, pd=0), **c}
        want_bits = 0
        for k, bit in SINPUT_BIT.items():
            if full["btn"] >> W[k] & 1:
                want_bits |= 1 << bit
        check(s["bits"] == want_bits, "buttons %x want %x for %r" % (s["bits"], want_bits, c))
        # SDL: -32768 = left / up, +32767 = right / down. The 2C: X 0 = right, Y 0 = up (pack_xbox: 0xffff - X, Y).
        check(s["lx"] == (0xffff - full["lx"]) - 0x8000 and s["rx"] == (0xffff - full["rx"]) - 0x8000, "x axes %r" % c)
        check(s["ly"] == full["ly"] - 0x8000 and s["ry"] == full["ry"] - 0x8000, "y axes %r" % c)
        for k in ("lt", "rt"):
            t = full[k] & 0xff
            check(s[k] == t * 257 - 0x8000, "%s %d -> %d" % (k, t, s[k]))
        want_plug = (3 if full["full"] else 2) if full["pd"] & 1 else 4
        check(s["plug"] == want_plug and s["charge"] == min(full["pct"], 100), "battery %r -> %r" % (c, s))
    reset()
    set_state(lt=0, rt=0xff)
    lib.pack_sinput()
    s = sdl.state(sdl.read(1, sent(0)[2]))
    check(s["lt"] == -32768 and s["rt"] == 32767, "trigger ends %r" % s)

    # --- the features request and reply ---------------------------------------------------------------------------
    reset()
    set_state()
    cmd = [0x02] + [0] * 46                       # SDL writes [3, 2, 0...] (48 bytes); the value is the 47 after the ID
    check(write(cmd) == 0, "write accepted")
    check(g(ctypes.c_uint8, "PENDING").value == 1, "features request remembered")
    nr = (ctypes.c_int * 2).in_dll(lib, "notify_ret")
    nr[0] = 0x82                                  # the L2CAP send refuses: the reply does not go
    lib.pack_sinput()
    check(g(ctypes.c_int, "calls").value == 2 and sent(0)[1] == 0x19 and sent(1)[1] == 0x1d, "reply then state")
    check(g(ctypes.c_uint8, "PENDING").value == 1, "a reply that did not go is sent again")
    nr[0] = 0
    g(ctypes.c_int, "calls").value = 0
    lib.pack_sinput()
    conn, h, v = sent(0)
    check((conn, h, len(v)) == (0x40, 0x19, 63), "reply sent as %x %x %d" % (conn, h, len(v)))
    check(g(ctypes.c_uint8, "PENDING").value == 0, "reply sent once")
    f = sdl.features(sdl.read(2, v))
    check(f["version"] == 1 and f["rumble"] and not f["leds"] and not f["accel"] and not f["gyro"], "features %r" % f)
    check(f["lstick"] and f["rstick"] and f["ltrig"] and f["rtrig"] and not f["touch"], "axes %r" % f)
    check(f["type"] == 3 and f["face"] == 1 and f["sub"] == 0, "Xbox type with ABXY faces %r" % f)
    check(f["poll_us"] == 8000 and f["touchpads"] == 0, "polling %r" % f)
    want_mask = 0
    for k, bit in SINPUT_BIT.items():
        want_mask |= 1 << bit
    check(int.from_bytes(bytes(f["masks"]), "little") == want_mask, "masks %r want %x" % (f["masks"], want_mask))
    check(v[25:] == bytes(len(v) - 25), "the reply is zero after the serial")

    # --- the serial: Steam's id for the controller (SDL: data[18..23] as "%.2x-..."; all zeros give every 2C one id) --
    def serial_of(uid):
        reset()
        set_unit(uid)
        check(write([0x02] + [0] * 46) == 0, "write accepted")
        g(ctypes.c_int, "calls").value = 0
        lib.pack_sinput()
        conn, h, v = sent(0)
        check(h == 0x19 and len(v) == 63, "a features reply")
        return sdl.features(sdl.read(2, v))["serial"]
    want = bluetoothctl(stock_first_address(stock_unit_id(UNIT))).lower().replace(":", "-")
    check(serial_of(UNIT) == want, "serial %s: want the first address %s" % (serial_of(UNIT), want))
    check(serial_of(UNIT).startswith("e4-17-d8-"), "the serial reads as an 8BitDo address, data[18] first")
    units = [bytes(rng.randrange(256) for _ in range(16)) for _ in range(200)]
    serials = [serial_of(u) for u in units]
    check(all(s == bluetoothctl(stock_first_address(stock_unit_id(u))).lower().replace(":", "-")
              for s, u in zip(serials, units)), "every unit's serial is its first address")
    check(len(set(serials)) == len(units), "200 units, %d serials" % len(set(serials)))
    check(serial_of(units[0]) != serial_of(units[1]), "two controllers, two serials")
    check(serial_of(units[0]) == serials[0], "the same controller, the same serial")
    unit_serial = serial_of(UNIT)

    # --- what SDL makes of it: the mapping string from the reply, then each 2C button through a state report ---------
    keep, version = Sdl.setup(f)
    check(keep == want_mask, "SDL keeps the masks %x, not %x" % (keep, want_mask))
    names = Sdl.mapping(version)
    check(version == ((((((3 * 3 + 2) * 4 + 1) * 3 + 2) * 4 + 2) * 3 + 0) * 5 + 0),
          "styles %d: two sticks, two bumpers, analog triggers, four paddles, Back + Guide" % version)
    for k, want in SDL_NAME.items():
        reset()
        set_state(btn=1 << W[k])
        lib.pack_sinput()
        pressed, count = Sdl.buttons(keep, sdl.state(sdl.read(1, sent(0)[2]))["bits"])
        check(count == len(names), "%d joystick buttons, %d in the mapping" % (count, len(names)))
        got = [names.get(i) for i in sorted(pressed)]
        check(got == [want], "%s reaches %r, not %s" % (k, got, want))
    for k in ("up", "down", "left", "right"):
        reset()
        set_state(btn=1 << W[k])
        lib.pack_sinput()
        pressed, _ = Sdl.buttons(keep, sdl.state(sdl.read(1, sent(0)[2]))["bits"])
        check(not pressed, "%s is the hat, not a button" % k)
    reset()
    set_state()
    g(ctypes.c_int, "calls").value = 0
    lib.pack_sinput()
    check(g(ctypes.c_int, "calls").value == 1, "no reply without a request")

    check(g(ctypes.c_int, "l2_bad").value == 0 and g(ctypes.c_int, "l2_cid").value == 4,
          "replies go as ATT notifications on the ATT channel")

    # --- the start of a connection: unprompted features replies once the host's MTU exchange raises the MTU -------
    def passes(n, mtu=None):
        """n passes; mtu sets the MTU before the first (23: a new connection). Passes that sent a reply."""
        if mtu is not None:
            g(ctypes.c_uint16, "EFF_MTU").value = mtu
        got = []
        for i in range(n):
            g(ctypes.c_int, "calls").value = 0
            lib.pack_sinput()
            got += [i for c in range(min(g(ctypes.c_int, "calls").value, 4)) if sent(c)[1] == 0x19]
        return got
    mtu = lambda: g(ctypes.c_uint16, "EFF_MTU").value
    reset()
    g(ctypes.c_uint16, "EFF_MTU").value = 0            # boot: the MTU not set yet, the reply count holds code (0x65)
    g(ctypes.c_uint8, "LINK").value = 0
    g(ctypes.c_uint8, "REPLIES").value = 0x65
    g(ctypes.c_uint8, "TICK").value = 0
    check(passes(40) == [] and mtu() == 0 and g(ctypes.c_uint8, "LINK").value == 1 and g(ctypes.c_uint8, "REPLIES").value == 0,
          "boot: no reply and the MTU left alone until an exchange")
    got = passes(4 * 8 + 1, mtu=72)
    check(got == [7, 15, 23, 31], "the exchange: a burst from then on %r" % got)
    reset()
    g(ctypes.c_uint8, "LINK").value = 0                # boot with the MTU already above 23: still a burst
    g(ctypes.c_uint8, "REPLIES").value = 0x65
    g(ctypes.c_uint8, "TICK").value = 0
    check(passes(9) == [8], "boot covered by LINK")
    # the Home ring's L4 + R4 chord (F3): every pass marks its state (init 1 -> 2) once the ring is up, so the chord leaves
    # the level alone (main_poll, packer.c); never without the ring's code, where 0x841640 is something else
    for code, init, want in ((0x4B70B500, 1, 2), (0x4B70B500, 0, 0), (0x4B70B500, 2, 2), (0xFFFFFFFF, 1, 1),
                             (0xFFFFFFFF, 0x2D, 0x2D)):
        reset()
        g(ctypes.c_uint32, "RING_CODE").value = code
        g(ctypes.c_uint8, "RING_INIT").value = init
        lib.pack_sinput()
        got = g(ctypes.c_uint8, "RING_INIT").value
        check(got == want, "ring code %#x init %d -> %d, want %d" % (code, init, got, want))
    reset()
    check(passes(20, mtu=23) == [] and mtu() == 23, "a new connection: nothing before the exchange, the MTU untouched")
    g(ctypes.c_uint8, "TICK").value = 7
    g(ctypes.c_uint16, "EFF_MTU").value = 72           # the host's exchange
    g(ctypes.c_int, "calls").value = 0
    lib.pack_sinput()
    conn, h, v = sent(0)
    check((conn, h, len(v)) == (0x40, 0x19, 63) and sdl.features(sdl.read(2, v))["type"] == 3,
          "the exchange: the features reply on the next pass")
    check(sdl.features(sdl.read(2, v))["serial"] == unit_serial, "unprompted replies carry the serial too")
    got = passes(400)
    check(len(got) == 39 and g(ctypes.c_uint8, "REPLIES").value == 40, "40 in all: %d more" % len(got))
    check(passes(100) == [], "then none")
    check(passes(100, mtu=72) == [] and mtu() == 72, "a second exchange changes nothing")
    g(ctypes.c_uint8, "TICK").value = 0
    check(passes(16, mtu=23) == [] and passes(16, mtu=72) == [7, 15] and g(ctypes.c_uint8, "REPLIES").value == 2,
          "the next connection, a new burst after its exchange")
    nr = (ctypes.c_int * 2).in_dll(lib, "notify_ret")
    nr[0] = 0x80                                       # no connection: the L2CAP send refuses
    passes(64)
    check(g(ctypes.c_uint8, "REPLIES").value == 3 and g(ctypes.c_uint8, "PENDING").value == 1,
          "refused replies are not counted: the burst waits for the connection")
    nr[0] = 0
    g(ctypes.c_uint8, "LL_BUSY").value = 1
    g(ctypes.c_int, "l2_calls").value = 0
    lib.pack_sinput()
    check(g(ctypes.c_int, "l2_calls").value == 0 and g(ctypes.c_uint8, "PENDING").value == 1, "no reply sent while busy")
    g(ctypes.c_uint8, "LL_BUSY").value = 0
    check(passes(1) == [0] and g(ctypes.c_uint8, "PENDING").value == 0, "the waiting reply goes first")
    reset()
    check(passes(200) == [], "no burst on a connection whose burst is over")
    reset()
    check(write([0x02] + [0] * 46) == 0 and passes(1) == [0], "Steam's request is still answered")
    reset()
    check(write([0x02] + [0] * 46) == 0 and passes(5, mtu=23) == [] and g(ctypes.c_uint8, "PENDING").value == 1
          and passes(1, mtu=72) == [0], "a request before the exchange is answered right after it")
    for small in (23, 24, 48, 65):                     # a host that asks for less than the reply needs: never a piece of it
        reset()
        g(ctypes.c_int, "l2_calls").value = 0
        check(write([0x02] + [0] * 46) == 0 and passes(400, mtu=small) == [] and g(ctypes.c_int, "l2_calls").value == 0
              and g(ctypes.c_uint8, "PENDING").value == 1 and g(ctypes.c_uint8, "REPLIES").value == 0,
              "MTU %d: no reply, the request waits" % small)
        check(passes(1, mtu=66) == [0], "MTU 66 after %d: the whole reply" % small)
    check(g(ctypes.c_int, "split").value == 0, "no reply was ever cut into pieces")

    # --- a long write: the request before the MTU exchange --------------------------------------------------------
    check(g(ctypes.c_uint32, "PREP_BUF").value == 0x8407E0 and g(ctypes.c_uint16, "PREP_SIZE").value == 64,
          "prepare-write buffer set")
    check(9 + 47 <= 64 - 2, "SDL's request fits the stack's prepare-write check")
    reset()
    n = 3 + 47                                    # as the stack assembles it: first piece's header (opcode 0x16), value at [9]
    pkt = bytes([0, 0, n & 0xff, n >> 8, 4, 0, 0x16, 0x21, 0x00, 0x02]) + bytes(46)
    check(lib.sinput_write((ctypes.c_uint8 * len(pkt)).from_buffer_copy(pkt)) == 0, "assembled write accepted")
    check(g(ctypes.c_uint8, "PENDING").value == 1, "features request from a long write")

    # --- rumble ---------------------------------------------------------------------------------------------------
    for l, r, want in ((0, 0, (0, 0, 1)), (255, 0, (255, 0, 255)), (0, 1, (0, 1, 255)), (200, 100, (200, 100, 255))):
        reset()
        check(write([0x01, 2, l, 0, r, 0] + [0] * 41) == 0, "rumble accepted")
        mc = g(ctypes.c_int, "motor_calls").value
        args = tuple(g(ctypes.c_uint32 * 3, "motor_args"))
        check(mc == 1 and args == want, "rumble %d %d -> %r (%d calls)" % (l, r, args, mc))
    # the Vibration strength (Settings tweak), as game_motor does in Xbox mode: every step of the game's kept, times the
    # percentage; without the tweak (flag blank or record not loaded yet) the game's strengths as they are
    for flag, loaded, pct, l, r, want in ((1, 1, 100, 200, 100, (200, 100, 255)), (1, 1, 50, 200, 101, (100, 50, 255)),
                                          (1, 1, 0, 255, 255, (0, 0, 255)), (1, 1, 30, 0, 0, (0, 0, 1)),
                                          (1, 1, 75, 255, 1, (191, 0, 255)), (1, 0, 50, 200, 100, (200, 100, 255)),
                                          (0xFF, 1, 50, 200, 100, (200, 100, 255)), (0, 1, 50, 200, 100, (200, 100, 255))):
        reset()
        lib.set_vibration(flag, loaded, pct)
        check(write([0x01, 2, l, 0, r, 0] + [0] * 41) == 0, "rumble accepted")
        args = tuple(g(ctypes.c_uint32 * 3, "motor_args"))
        check(g(ctypes.c_int, "motor_calls").value == 1 and args == want,
              "flag %#x loaded %d vibration %d%%: rumble %d %d -> %r" % (flag, loaded, pct, l, r, args))
    reset()
    lib.set_vibration(1, 1, 60)   # a game's fine steps stay apart (riding, water...): 60 % of 1..255 is monotonic
    seen = []
    for a in range(256):
        write([0x01, 2, a, 0, a, 0] + [0] * 41)
        seen.append(tuple(g(ctypes.c_uint32 * 3, "motor_args"))[0])
    check(seen == [a * 60 // 100 for a in range(256)] and len(set(seen)) == 154, "60 %% keeps %d steps" % len(set(seen)))
    for v in ([0x01, 1, 255, 0, 255, 0] + [0] * 41, [0x01, 2, 255], [0x01], [], [0x05] + [0] * 46):
        reset()
        check(write(v) == 0 and g(ctypes.c_int, "motor_calls").value == 0, "ignored %r" % v[:4])
        check(g(ctypes.c_uint8, "PENDING").value == 0, "no features request from %r" % v[:4])

    print("%d cases, %s" % (len(cases), "FAILED %d" % fails if fails else "all passed"))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
