/* SPDX-License-Identifier: GPL-3.0-or-later
 * SInput over Bluetooth, linked on its own by build.sh. The code goes in the stock packer slot 0xb908-0xbad4 with
 * pack_sinput first (the stock caller 0xa2e4 calls 0xb908), then sinput_write and the tables; sinput_link goes in the
 * unused tail of the Report Map region 0x18274-0x1838f (the Xbox tweak's 283 bytes, zero in stock), after the SInput
 * Report Map's 99 bytes (the packer slot is full). sinput_rumble and ring_paddles go in the stock Report Map
 * 0x1734c-0x173c0, which SInput doesn't use (bt_rumble_long's code in Xbox mode). The paddle keys (sinputkeys.s) go
 * in the 112 bytes after that region, 0x18390-0x18400 (zero in stock; the Xbox tweak's rumble callback), and their
 * three calls over the scan task's (0xd266, 0xd270) and into the scan step (0xc3e2). */
SECTIONS
{
	.sinput 0xb908 : { *(.text.pack_sinput) *(.text.*) *(.rodata*) }
	.sinputdata 0x182d8 : { *(.sinputcode) }
	.sinputrumble 0x1734c : { *(.sinputrumble) }
	.sinputkeys 0x18390 : { *(.sinputkeys) }
	.sinputhooka 0xd266 : { *(.sinputhooka) }
	.sinputhookb 0xd270 : { *(.sinputhookb) }
	.sinputhookc 0xc3e2 : { *(.sinputhookc) }
	/DISCARD/ : { *(.comment) }
}
ASSERT(pack_sinput == 0xb908, "pack_sinput is not first in the slot")
ASSERT(sinput_write == 0xba30, "sinput_write moved: update SINPUT_WRITE in recipes.py")
ASSERT(SIZEOF(.sinput) <= 0xbad4 - 0xb908, "SInput code overflows the stock packer slot")
ASSERT(0x18274 + 99 <= 0x182d8, "the SInput tables overlap the Report Map")
ASSERT(0x182d8 + SIZEOF(.sinputdata) <= 0x18274 + 283, "the SInput tables overflow the Report Map region")
ASSERT(SIZEOF(.sinputrumble) <= 0x173c0 - 0x1734c, "sinput_rumble overflows the stock Report Map")
ASSERT(SIZEOF(.sinputkeys) <= 0x18400 - 0x18390, "the paddle keys overflow 0x18390-0x18400")
ASSERT(SIZEOF(.sinputhooka) == 4 && SIZEOF(.sinputhookb) == 4 && SIZEOF(.sinputhookc) == 4, "the calls are 4 bytes each")
