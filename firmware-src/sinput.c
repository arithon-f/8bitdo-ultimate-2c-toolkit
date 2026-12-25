// SPDX-License-Identifier: GPL-3.0-or-later
/* SInput over Bluetooth (Ultimate 2C, firmware 1.09): the controller as an SInput gamepad (2e8a:10c6), the protocol
 * SDL's HIDAPI SInput driver speaks (libsdl-org/SDL src/joystick/hidapi/SDL_hidapi_sinput.c; report layout from
 * HandHeldLegend/SINPUT-LIB-HID, MIT-0). Replaces the stock BLE packer at image 0xb908 in place, like pack_xbox; its
 * one caller (0xa2e4) is unchanged. This tweak's code and data live in that slot, the Report Map region's tail and
 * the stock Report Map (sinput.ld).
 *
 * GATT, unchanged except for the output report reference (ID 3) and the write callback: handle 0x1d is input report 1
 * (the state), handle 0x19 input report 2 (command replies; stock declares it but never sends on it), handle 0x21 the
 * output report (commands). Over BLE the report ID travels in the Report Reference, not in the value, so every value
 * here is the USB report without its first byte.
 *
 * Report 1, 18 bytes (SDL indexes the USB report, so value[i] is SDL's data[i + 1]):
 *   0 plug status (2 charging, 3 charged, 4 on battery)   1 charge %   2-5 buttons (SInput order)
 *   6-17 LX LY RX RY LT RT as s16 (sticks: -32768 left/up; triggers: -32768 released)
 * It ends after the triggers: the 2C has no motion sensor or touchpad, and 18 bytes + the ATT and L2CAP headers fit one
 * 27-byte link-layer packet, as the Xbox report does. Report 2 is the 63-byte features reply, sent from here on the
 * next pass after a features request: 63 bytes need the ATT MTU raised (0x181a4), and the stack splits them into three
 * link-layer packets. Report 3 (47 bytes) is the command: [0] 1 haptic (type 2: left, brake, right, brake), 2 features.
 * A 47-byte write arrives in fragments, which the stack reassembles in the L2CAP buffer the tweak enlarges (0xa178).
 *
 * The features-request flag is the first byte of handle 0x19's value buffer (0x843170, zeroed bss): ATT reads of that
 * characteristic are its only other use.
 *
 * Long writes: until the host has raised the MTU, a write over 20 bytes goes as Prepare Write pieces and an Execute
 * Write. Stock has no prepare-write buffer (pointer 0x843634 and size 0x843630 stay zero; the SDK call that sets them
 * isn't in the image), so both answer Insufficient Resources: a Steam Deck sends SDL's features request a few ms
 * after reconnecting, before the MTU exchange, and SDL's SInput driver then gives up. With a buffer, the stack
 * assembles the pieces as a write packet (header from the first piece, value from [9], L2CAP length at [2..3]) and
 * Execute Write calls this write callback with it (0x1392a, 0x143ec). The buffer is 64 bytes of dead RAM code (run
 * 0x7dc-0x84c, never called), set on every pass, which is before any write: SDL's 47 bytes need 9 + 47 + 2.
 *
 * The MTU: the reply is 63 bytes, 66 with its ATT header. The stack's L2CAP send (0x1484c) doesn't refuse more than the
 * MTU allows: it sends the value in pieces of MTU - 3 and returns 0. Only ble_notify (0x1458c) checks the size, and this
 * calls the send directly, so sinput_link checks for REPLY_MTU itself: below it (23 at first, or a host that asks for
 * less than 66) nothing goes. The reply waits for the host's Exchange MTU Request, which gives min(host, 72) (0x181a4,
 * 0x13e26; the Deck asks 517, ~15 ms after connecting). An earlier form set the MTU (0x842f22) to 72 itself at the
 * start of each connection, to answer sooner: BlueZ took the longer PDUs, but Windows kept dropping reconnections,
 * and Steam's fallbacks turned out to come from Steam's own SDL, not from the reply time. So replies wait for the
 * exchange, and every PDU stays within the MTU the host agreed to.
 *
 * Unprompted replies: a Steam Deck sends SDL's request over the air only ~300 ms after SDL wrote it to hidraw (btmon:
 * BlueZ sends it behind its own reads), and SDL listens for 100 ms only, from ~15 ms after connecting. SDL takes any
 * features reply that arrives while it listens and ignores them once set up (its read loop handles only state
 * reports). So the controller sends BURST replies unasked, one at most every 8 passes, from the start of each
 * connection's MTU exchange, through the L2CAP send directly (as ble_notify, whose MTU check sinput_link has already made). The
 * L2CAP send refuses (0x80) without a connection, and a reply is counted only when the previous one went, so a burst
 * isn't used up while advertising. A connection starts with the MTU at 23 (0x132dc resets it) until the host's
 * exchange, so an MTU below REPLY_MTU starts the count again; LINK (0x8407dc, 0 at boot) covers the first. The reply count and a pass count
 * are the next two bytes of that dead run (0x8407dd, 0x8407de; the first holds code at boot, so the start clears it).
 * Build: build.sh (tc32); test: test_sinput.py (native, -DHOST). */
#ifdef HOST
#define PLACED(s) __attribute__((noinline))	/* the native test: section names are the firmware's (Mach-O refuses them) */
#else
#define PLACED(s) __attribute__((noinline, section(s)))
#endif
#include "settings.h"	/* u8 u16 u32, and the Settings tweak's state for the Vibration strength */

#ifdef HOST
extern struct settings SETTINGS_RAM;
extern u8 SETTINGS_FLAG;
#define SET SETTINGS_RAM
extern u32 BTN;
extern u16 LX, LY, RX, RY, LT, RT;
extern u8 PCT, FULL, PD, PENDING;
extern u32 PREP_BUF;
extern u16 PREP_SIZE;
extern u16 EFF_MTU;
extern u8 LL_BUSY, RUN[3];
extern u8 UNIT_ID[6];
extern u32 RING_CODE;
extern u8 RING_INIT;
#else
#define BTN (*(volatile u32 *)0x84342c)
#define LX (*(volatile u16 *)0x8433ec)
#define LY (*(volatile u16 *)0x8433f6)
#define RX (*(volatile u16 *)0x8433e4)
#define RY (*(volatile u16 *)0x8433e6)
#define LT (*(volatile u16 *)0x84340e)
#define RT (*(volatile u16 *)0x8433e8)
#define PCT (*(volatile u8 *)0x843415)     /* battery percent */
#define FULL (*(volatile u8 *)0x843423)    /* latched when charged */
#define PD (*(volatile u8 *)0x800518)      /* bit 0: external power */
#define PENDING (*(volatile u8 *)0x843170) /* handle 0x19 value buffer: features requested */
#define PREP_BUF (*(volatile u32 *)0x843634)  /* the ATT prepare-write buffer, 0 in stock */
#define PREP_SIZE (*(volatile u16 *)0x843630) /* ... and its size */
#define EFF_MTU (*(volatile u16 *)0x842f22)   /* the connection's ATT MTU, 23 until exchanged */
#define LL_BUSY (*(volatile u8 *)0x842f71)    /* nonzero: ble_notify refuses (0xa1) */
#define RUN ((volatile u8 *)0x8407dc)         /* dead RAM code bytes: LINK, REPLIES, TICK */
#define UNIT_ID ((volatile u8 *)0x8439d8)     /* 6 bytes from the flash chip's unique ID, set at boot (0xf87c) */
#define SETTINGS_FLAG (*(volatile u8 *)0x18ff1) /* 1 when the Settings tweak is installed (blank 0xff otherwise) */
#define SET (*(struct settings *)0x841680)      /* its state (settings.c), valid only then */
#define RING_CODE (*(volatile u32 *)0x18400)    /* blank if the Home ring tweak isn't installed */
#define RING_INIT (*(volatile u8 *)0x841640)     /* its state's init (packer.c), valid only then */
#endif
#define LINK 0		/* RUN[LINK]: 0 at boot, then 1 */
#define REPLIES 1	/* unprompted replies sent on this connection */
#define TICK 2		/* passes, for their spacing */
#define BURST 40	/* unprompted features replies per connection, ~35 ms apart: ~1.5 s */
#define PREP_RAM 0x8407e0	/* dead RAM code run 0x7dc-0x84c: 64 bytes for the prepare-write buffer */
#define PREP_LEN 64

#ifndef RUMBLE_CAP
#define RUMBLE_CAP 255
#endif

int ble_notify(int conn, int handle, u8 *p, int len); /* 0x1458c, 0 when sent */
void after_notify(int r);                              /* 0x1abc */
void motor_set(u32 strong, u32 weak, u32 hold);        /* 0xfa68, strengths 0-255, hold in 10 ms units */
int l2cap_send(int conn, int cid, const u8 *head, int head_len, const u8 *p, int len); /* 0x1484c, 0 when queued */

#define CONN 0x40
#define H_STATE 0x1d
#define H_REPLY 0x19

/* The features reply (SDL ProcessSDLFeaturesResponse, value[k] = data[k - 1]): command 2, protocol 1, rumble and both
 * sticks and triggers, Xbox type (SDL_GAMEPAD_TYPE_XBOXONE = 3) with ABXY faces (1 << 5), 8 ms polling, no IMU,
 * button masks (all of byte 0 so SDL makes a hat of the d-pad; L3 R3 LB RB and paddles 1; Start Back Guide and
 * paddles 2: both paddle pairs make SDL's PADDLESTYLE_FOUR), no touchpad, then the serial (data[18..23], value[19..24]),
 * zeros after it. Only the start is stored: sinput_link builds the 63 bytes on the stack.
 *
 * The serial is Steam's id for the controller (it was 0 for every 2C, and Steam took any two as one controller with one
 * config). It is the address stock gives a blank address sector (0xd698): e4:17:d8 and three bytes from the 6 that stock
 * derives at boot from the flash chip's unique ID (0xf87c, at UNIT_ID). The address in the sector goes up by one with
 * every pairing (0xd724); this does not, so Steam keeps the same controller through re-pairing. SDL prints data[18]
 * first, so it reads as bluetoothctl shows an address. */
static const u8 features[22] = {
	0x02, 0x01, 0x00, 0xf1, 0x00, 0x03, 0x20, 0x40, 0x1f, 0x00, 0x00, 0x00, 0x00,
	0xff, 0xcf, 0x37, 0x00, 0x00, 0x00, 0xe4, 0x17, 0xd8,
};

/* SInput button bit k <- 2C button word bit src[k] - 1 (0 = never: pack_sinput shifts the word up by one, so its bit 0
 * is always clear, which spares the slot a test per bit): S E W N (SDL_hidapi_sinput.c names bits 0-3 East South
 * North West, but SDL_gamepad.c maps the first four joystick buttons to a b x y, so bit 0 is South; checked on hardware), up down left right; L3 R3 LB RB, LT RT
 * (analog only), square star as paddles 1; Start Back Guide, Capture (none); L4 R4 as paddles 2. SDL names the joystick
 * buttons of four paddles paddle2 paddle1 (bits 14 15) and paddle4 paddle3 (bits 20 21), which Steam shows as P4 P2 and
 * P3 P1: R4 P1, star P2, L4 P3, square P4. The word: 0 Start, 1 L3, 2 R3, 3 Select, 4 X, 5 Y, 6 right, 7 left, 8 down,
 * 9 up, 10 LB, 11 RB, 12 B, 13 A, 16 star, 17 Home, 25 R4, 26 L4 (stock clears a mapped paddle's bit), 27 square,
 * 28 the Bluetooth position of the mode switch (never a button). Star and square are only paddles over Bluetooth: stock's
 * turbo (star + a button, 0xcc8c) and paddle mapping (square + L4 or R4 + buttons, 0xccc4) neither run nor act there
 * (sinputkeys.s), so the word holds every button as pressed; by cable and over the dongle they work as stock. This
 * only sends the word. */
static const u8 reply_head[3] = {0x1b, H_REPLY, 0};	/* ATT Handle Value Notification, handle 0x19 */
static const u8 src[22] = {14, 13, 5, 6, 10, 9, 8, 7, 2, 3, 11, 12, 0, 0, 28, 17, 1, 4, 18, 0, 27, 26};

static void put16(u8 *p, u32 v)
{
	p[0] = v;
	p[1] = v >> 8;
}

static u32 trig(u32 v) /* u8 0-255 -> s16 bits, -32768 released */
{
	return ((v & 0xff) * 257) ^ 0x8000;
}

/* L4 and R4 are Steam paddles (P3, P1) here: once the Home ring is up (init 1), init 2 tells its L4 + R4 chord to leave
 * the level alone (main_poll, packer.c). Only with the ring's code installed: without it 0x841640 isn't its state. */
PLACED(".sinputrumble") void ring_paddles(void)
{
	if (RING_CODE != 0xffffffff && RING_INIT == 1)
		RING_INIT = 2;
}

#define REPLY_MTU (3 + 63)	/* the features reply: ATT opcode and handle, then the value */

/* Every pass, before the reports: the unprompted replies (see the top), then the features reply if one is due. In the
 * Report Map region's tail (sinput.ld), as the packer slot is nearly full. The L2CAP send copies the reply out before it returns
 * (0x1484c), so the stack is a fine place to build it. */
PLACED(".sinputcode") void sinput_link(void)
{
	u8 v[63];
	u8 *run = (u8 *)RUN;	/* only this reads and writes them */
	volatile u8 *pending = &PENDING;
	const volatile u8 *id = UNIT_ID;
	u32 k, n;

	__asm__("" : "+r"(run), "+r"(pending), "+r"(id));	/* base registers, not a literal per byte (space) */
	if (EFF_MTU < REPLY_MTU || !run[LINK]) {	/* a new connection before the host's MTU exchange (the stack resets the
						 * MTU to 23 at 0x14528), or a host that asks for too little: a new burst once
						 * the MTU fits the reply, and nothing before, as the send would cut it into
						 * pieces; !LINK only guards the first pass after boot */
		run[LINK] = 1;
		run[REPLIES] = 0;
		return;
	}
	if (!*pending && (n = run[REPLIES]) < BURST) {
		if (!(++run[TICK] & 7)) {
			*pending = 1;	/* unprompted reply (see the top) */
			run[REPLIES] = n + 1;
		}
	}
	if (!*pending || LL_BUSY)
		return;
	for (k = 0; k < sizeof v; k++)
		v[k] = k < sizeof features ? features[k] : 0;
	for (k = 0; k < 3; k++)		/* address bytes 2, 1, 0 as 0xd698 makes them (high to low, as SDL prints) */
		v[22 + k] = id[k] ^ id[k + 3];
	if (l2cap_send(CONN, 4, reply_head, sizeof reply_head, v, sizeof v) == 0)
		*pending = 0;	/* else (no connection) try again on the next pass */
}

int pack_sinput(void)
{
	u8 r[18];
	u32 b = BTN << 1, bits = 0, k;	/* bit 0 clear: src 0 is never (see src) */
	int ret;

	PREP_BUF = PREP_RAM;	/* long writes work from the first one (see the top) */
	PREP_SIZE = PREP_LEN;
	ring_paddles();
	sinput_link();

	r[0] = PD & 1 ? (FULL ? 3 : 2) : 4;
	r[1] = PCT > 100 ? 100 : PCT;
	for (k = 0; k < sizeof src; k++)
		bits |= (b >> src[k] & 1) << k;
	r[2] = bits;
	r[3] = bits >> 8;
	r[4] = bits >> 16;
	r[5] = 0;
	put16(r + 6, (0xffff - LX) ^ 0x8000);	/* 2C X: 0 = right */
	put16(r + 8, LY ^ 0x8000);		/* 2C Y: 0 = up, as SDL */
	put16(r + 10, (0xffff - RX) ^ 0x8000);
	put16(r + 12, RY ^ 0x8000);
	put16(r + 14, trig(LT));
	put16(r + 16, trig(RT));
	ret = ble_notify(CONN, H_STATE, r, sizeof r);
	after_notify(ret);
	return ret;
}

/* Rumble as upstream's rumble_write: the main loop's motor_set(0, 0, 0) in Bluetooth mode only lands once a hold has
 * run out, so a strength gets the longest hold (2.55 s; SDL sends rumble again every 2 s while it lasts) and a stop
 * hold 1. With the Settings tweak, the Vibration strength scales both motors as game_motor (settings.c) does for Xbox
 * mode: each of the game's 0-255 steps is kept, times the percentage. In the stock Report Map region 0x1734c (sinput.ld),
 * which SInput doesn't use (its Report Map attribute points at 0x18274), as the packer slot is full. */
PLACED(".sinputrumble") void sinput_rumble(u32 l, u32 r)
{
	u32 hold = l | r ? 255 : 1;

	if (SETTINGS_FLAG == 1 && SET.loaded) {
		l = l * SET.f[F_VIBRATION] / 100;
		r = r * SET.f[F_VIBRATION] / 100;
	}
	motor_set(l, r, hold);
}

/* The output report's write callback (0x17764). Telink's ATT write: L2CAP length at [2..3], value from [9]. */
int sinput_write(u8 *p)
{
	u8 *v = p + 9;
	u32 n = p[2] | p[3] << 8;

	if (n < 3 + 1)
		return 0;
	if (v[0] == 0x02)
		PENDING = 1;
	else if (v[0] == 0x01 && n >= 3 + 6 && v[1] == 2)
		sinput_rumble(v[2] < RUMBLE_CAP ? v[2] : RUMBLE_CAP, v[4] < RUMBLE_CAP ? v[4] : RUMBLE_CAP);
	return 0;
}
