@ SPDX-License-Identifier: GPL-3.0-or-later
@ Star and square are only paddles in SInput mode (controller firmware 1.09, with bt_sinput), and every button reports
@ as pressed. Linked with sinput.c by build.sh: the code at 0x18390 (sinput.ld), three hooks in stock's code.
@
@ Stock's scan task (0xd234) hands the raw button word (0x84344c) to two chords every 40 ms. The turbo chord (0xcca0,
@ through 0xcc8c): star held + a button sets or clears that button's turbo (0xca44); star not held, it only clears the
@ setter's per-button latches (0xcad0). The paddle-mapping chord (0xccc4): square + L4 or R4 + buttons maps that paddle
@ to the buttons and saves it for the position (0xd880: cable and 2.4 GHz share one, Bluetooth has its own). The scan
@ step (0xc3a8), which the matrix scan calls every 5 ms with the button word the report reads (0x84342c), sets the
@ digital triggers (bits 14, 15) and then applies both: the paddles' mapping (from the table at 0x843874, filled at
@ start from the saved record 0x843910 for the switch's position) and the turbo of every button that has it (the
@ table's per-button state, RAM only: off at every start), and sets the turbo light by them (0xd454). Nothing else in
@ 1.09 reads star (bit 16) or square (bit 27).
@
@ In SInput star and square are paddles 2 and 4, and Steam maps the paddles itself, so over Bluetooth (SInput with this
@ tweak) none of that may act: the scan task's two calls (0xd266, 0xd270) come here and return without calling the
@ chord, and the scan step, once it has set the digital triggers, comes here (0xc3e2) and goes on at its end
@ (0xc578), with nothing applied, as stock does when there is nothing to apply. A turbo or a mapping set by cable or
@ over the 2.4 GHz dongle stays where stock keeps it and works there again; the saved record isn't touched. By cable
@ and over the dongle (Xbox and D-input, as stock) everything runs as before. Bluetooth as stock tells it (0xc96c,
@ 0xcd6e): no cable (byte 0x843468) and the mode switch's Bluetooth bit (28) in the button word (0x84342c). Home and
@ its combos don't go through any of these (0xd0b0), so they work as before.
@
@ The chords' calls come with the task's r4 = 0x84340c (RT) and r6 = 0x84344c (the raw word), which give both
@ addresses without a literal each; r3 is free (the chords take three arguments) and the chord's address rides on the
@ stack. The scan step's call replaces its two instructions at 0xc3e2, run here first; r4 is the word there and r0,
@ r2 are free (both set again before they're read). Checked by test_sinput_keys.py, which runs the scan task and the
@ scan step as built in an emulator.

	.section .sinputkeys, "ax"		@ 0x18390, blank in stock; bt_xbox's (rumble) without SInput (sinput.ld)
	.global	sinput_turbo_chord, sinput_map_chord, sinput_scan	@ global: calls relocate against the symbols (no addend)
sinput_turbo_chord:
	tloadr	r3, .Lturbo
	tj	.Lchord
sinput_map_chord:
	tloadr	r3, .Lmap
.Lchord:
	tpush	{r3}
	tloadrb	r3, [r6, #0x843468 - 0x84344c]	@ the cable flag
	tcmp	r3, #0
	tjne	.Lgo			@ by cable: as stock
	tloadr	r3, [r4, #0x84342c - 0x84340c]	@ the button word
	tshftl	r3, r3, #3		@ bit 28: the mode switch at Bluetooth
	tjpl	.Lgo			@ the 2.4 GHz dongle: as stock
	tpop	{r3}
	tjex	lr			@ Bluetooth: no chord
.Lgo:
	tpop	{r3}
	tjex	r3

sinput_scan:
	tloadr	r1, .Ltable		@ the two instructions the call replaces
	tmovs	r3, #130
	tloadr	r2, .Lcable
	tloadrb	r2, [r2, #0]
	tcmp	r2, #0
	tjne	.Lstock			@ by cable: as stock
	tshftl	r2, r4, #3		@ bit 28 of the word: the mode switch at Bluetooth
	tjpl	.Lstock			@ the 2.4 GHz dongle: as stock
	tmovs	r0, #0			@ Bluetooth: nothing applied, for the light too
	tloadr	r2, .Lend
	tjex	r2
.Lstock:
	tjex	lr

	.balign	4
.Lturbo:
	.word	turbo_chord + 1		@ Thumb-style odd, as the stack's callback pointers
.Lmap:
	.word	map_chord + 1
.Ltable:
	.word	0x843874		@ the scan step's table
.Lcable:
	.word	0x843468
.Lend:
	.word	scan_end + 1		@ the scan step's end: the light, then the word and both triggers stored

@ The three calls (sinputhooka.bin, sinputhookb.bin, sinputhookc.bin), placed by sinput.ld.
	.section .sinputhooka, "ax"
	tjl	sinput_turbo_chord
	.section .sinputhookb, "ax"
	tjl	sinput_map_chord
	.section .sinputhookc, "ax"
	tjl	sinput_scan
