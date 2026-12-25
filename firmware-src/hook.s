@ SPDX-License-Identifier: GPL-3.0-or-later
@ Main-loop call at 0xa43c: was tjl 0xfaa0 (motor_tick), now main_tick (packer.c), which calls it after its own work.
	.section .hook, "ax"
	tjl	main_tick

@ The LED task's call for the Home ring at 0xd4f0: was tjl 0xd36c (the LED driver), now ring_tick (packer.c).
	.section .ringhook, "ax"
	tjl	ring_tick

@ The two calls that check vendor commands, at 0xf83c (was tjl 0xf56c) and 0xf842 (was tjl 0xf594).
	.section .vhooka, "ax"
	tjl	battery_vendor_a
	.section .vhookb, "ax"
	tjl	battery_vendor_b

@ The main loop's call at 0xa484: was tjl 0xcfa4 (the Start + Select check), now main_poll, which calls it after its own work.
	.section .pollhook, "ax"
	tjl	main_poll

@ Controller settings: calls that used to go straight to the motor setter 0xfa68.
	.section .hgamea, "ax"
	tjl	game_motor
	.section .hgameb, "ax"
	tjl	game_motor
	.section .hbuzza, "ax"
	tjl	connect_buzz
	.section .hbuzzb, "ax"
	tjl	connect_buzz

@ Two calls in the code that runs from RAM (run address 0xa90 and 0xabc, image 0x6a90 and 0x6abc), once for each stick.
	.section .hstickl, "ax"
	tjl	stick_left
	.section .hstickr, "ax"
	tjl	stick_right

@ The button scan's call to 0xc3a8.
	.section .hscan, "ax"
	tjl	scan_hook

@ Fixes: the main loop's call to the idle task, the end of a USB connection, and the Bluetooth update's write handler.
	.section .hidletask, "ax"
	tjl	idle_task
@ The same call for one part of Fixes: sticks keep it awake, or a dropped connection searches its full time (settings.c).
	.section .hidlesticks, "ax"
	tjl	idle_sticks
	.section .hidlereconnect, "ax"
	tjl	idle_reconnect
@ The entry for both, with its mode in r0, after the Home ring's code (the other two follow idle_mode, settings.c).
	.section .idleentries, "ax"
	.global	idle_task
idle_task:
	tmovs	r0, #3
	tj	idle_mode
@ Home hold: the main loop's call to stock_home (0xd0b0), every 100 ms.
	.section .hhome, "ax"
	tjl	home_task
	.section .hunplug, "ax"
	tjl	unplug_task
	.section .hota, "a"
	.word	no_write + 1

@ Stack test build only: at the entry of the dead code at 0x1210, ahead of scan_hook, a witness. Nothing should ever call this
@ address, since hscan calls scan_hook directly. If something does, it notes that and returns. It takes 12 bytes.
	.ifdef STACK_TEST
	.section .text.sram_guard, "ax"
	tloadr	r0, .Lguard_flag
	tmovs	r1, #1
	tstorerb	r1, [r0, #0]
	tjex	lr
.Lguard_flag:
	.word	0x8416cc
	.endif

@ Finer stick movement: the ADC pass before each report.
	.section .hsweep, "ax"
	tjl	two_sweeps

@ Processor rest: the main loop's call at 0xa484 goes to rest_main_poll (rest.c, RAM) instead of main_poll, which it still makes;
@ and the Bluetooth branch's call to the motor setter at 0xa4ae (was tjl 0xfa68) goes to stall_hook, which still makes it.
	.section .resthook, "ax"
	tjl	rest_main_poll
@ The battery percentage (battery_table): 0xb5a8 jumps over stock's linear formula at 0xb5b6 to the call at 0xb5c0, which
@ was tjl 0x850c (the division) and now gives the voltage in r0 to battery_pct (battery.c).
	.section .hpcta, "ax"
	tj	. + 10
	.section .hpctb, "ax"
	tjl	battery_pct
@ With the battery log (battery_log), the same call goes to log_main_poll (rest.c, in place at 0x9964), which then calls rest_main_poll.
	.section .loghook, "ax"
	tjl	log_main_poll
	.section .hstall, "ax"
	.ifdef STALL_METER
	tjl	meter_stall
	.else
	tjl	stall_hook
	.endif

@ Stall meter test build only: the battery notification's call to the percentage at 0xb8e8 goes to meter_level (rest.c).
	.ifdef STALL_METER
	.section .hmeter, "ax"
	tjl	meter_level
	.endif

@ 0xd1c8 loaded the idle counter into r2 and the limit 8999 into r3 for the compare after it. This loads the limit from the
@ settings, or the stock value until they're loaded. It doesn't touch the other registers.
	.section .hidle, "ax"
	tjl	idle_limit
	.section .text.idle_limit, "ax"
	.global idle_limit
idle_limit:
	tloadrh	r2, [r4, #0]
	tloadr	r3, .Lidle_var
	tloadrh	r3, [r3, #0]
	tcmp	r3, #0
	tjne	.Lidle_done
	tloadr	r3, .Lidle_stock
.Lidle_done:
	tjex	lr
	.align	2
.Lidle_var:
	.word	0x8416ce
.Lidle_stock:
	.word	8999

@ Finer stick movement, in place of stock's jitter filter (0xb1e0-0xb23e, inside 0xb14c). Stock keeps an axis's last value
@ until the new one is more than 20 counts away and then jumps to it, so slow movement advances in steps of 21 or more of
@ about 2,300. This one moves the last value only by what the new one exceeds a margin of 12: noise at rest stays inside the
@ margin, and past it every count shows. Changing direction crosses the margin first, 24 counts. The last values are
@ stock's own (0x843400, 0x8433f4, 0x8433fc, 0x8433ee; 0 = none yet), so it needs no memory. Like stock's code it leaves
@ r0, r2 (LY's value) and ip as they are; r1, r3 and r4 are free here, and 0xb14c has saved lr.
	.section .sticks, "ax"
	.global	stick_filter
	.set	MARGIN, 12
stick_filter:
	tloadr	r3, [pc, #372]		@ 0xb358: LX's last value
	tloadrh	r3, [r3, #0]
	tloadr	r1, [sp, #32]
	tjl	follow
	tstorer	r1, [sp, #32]
	tloadr	r3, [pc, #364]		@ 0xb35c: LY's
	tloadrh	r3, [r3, #0]
	tadd	r1, r2, #0
	tjl	follow
	tadd	r2, r1, #0
	tloadr	r3, [pc, #356]		@ 0xb360: RX's
	tloadrh	r3, [r3, #0]
	tloadr	r1, [sp, #36]
	tjl	follow
	tstorer	r1, [sp, #36]
	tloadr	r3, [pc, #348]		@ 0xb364: RY's
	tloadrh	r3, [r3, #0]
	tloadr	r1, [sp, #40]
	tjl	follow
	tstorer	r1, [sp, #40]
	tj	stick_filter + 94	@ 0xb23e, stock's code again
follow:					@ r1: the new value, r3: the last one -> r1
	tcmp	r3, #0
	tjeq	.Lf_done
	tsub	r4, r1, r3
	tcmp	r4, #MARGIN
	tjgt	.Lf_up
	tadd	r4, #MARGIN
	tjmi	.Lf_down
	tadd	r1, r3, #0
	tjex	lr
.Lf_up:
	tsub	r1, #MARGIN
	tjex	lr
.Lf_down:
	tadd	r1, #MARGIN
.Lf_done:
	tjex	lr
	.org	94, 0

@ Home held. The main loop calls stock_home (0xd0b0) every 100 ms, now through the hook at 0xa478. Stock counts the passes
@ with Home held at 0x84342a and at 25 (2.5 s) turns the controller off, or switches its input mode when B or X is held too.
@ This keeps its own count, S.home_count, and hands stock_home 24 once it reaches the chosen time, so what stock does then is
@ unchanged. The choice is made at install: recipes.py writes it into the immediate of the tmovs at home_cfg (image 0x7768),
@ bit 1, other input while Home is held starts the count again, so Home works as a modifier (Steam + right stick moves the
@ mouse on a Steam Deck); bits 2-7, the time in 100 ms passes, under 10 (1 s) for stock's 25. It works the same in every
@ mode, and needs no settings record. Other input: any button but Home, B and X (so B or X + Home still switch the mode), a trigger past 32 of 255,
@ a stick outside 0x7000-0x8fff. The count is S.home_count, in the settings' RAM (what was padding). The hardware cuts the power
@ by itself after about 10 s of Home. Runs from RAM after main_tick (0x1738), which leaves it 112 bytes: hence assembly.
	.section .text.home_task, "ax"
	.global	home_task
	.align	1
home_task:
	tpush	{r4, lr}
	tloadr	r3, .Lh_s
	.global	home_cfg
home_cfg:
	tmovs	r4, #0			@ the install's choice, written here by recipes.py; 0 = stock's 2.5 s, no restart
	tadd	r3, #46			@ &S.home_count
	tloadr	r2, .Lh_in		@ 0x8433e4, the base for the stock variables below
	tloadr	r1, [r2, #0x68]		@ 0x84344c: what's physically pressed
	tshftl	r0, r1, #14		@ Home, bit 17
	tjpl	.Lh_zero
	tshftl	r0, r4, #30		@ the restart bit
	tjpl	.Lh_count
	tloadr	r0, .Lh_other
	tnand	r1, r0
	tjne	.Lh_zero
	tloadrb	r0, [r2, #4]		@ RT, 0x8433e8
	tcmp	r0, #32
	tjhi	.Lh_zero
	tmovs	r0, #0x2a		@ LT, 0x84340e
	tloadrb	r0, [r2, r0]
	tcmp	r0, #32
	tjhi	.Lh_zero
	tloadr	r1, .Lh_sticks
.Lh_stick:
	tshftl	r0, r1, #24
	tshftr	r0, r0, #24
	tloadrh	r0, [r2, r0]
	tshftr	r0, r0, #12
	tsub	r0, #7
	tcmp	r0, #1
	tjhi	.Lh_zero
	tshftr	r1, r1, #8
	tjne	.Lh_stick
.Lh_count:
	tloadrb	r0, [r3, #0]
	tadd	r0, #1
	tj	.Lh_store
.Lh_zero:
	tmovs	r0, #0
.Lh_store:
	tstorerb r0, [r3, #0]		@ a byte: after 25.5 s it starts again, long after the hardware's cut
	tshftr	r1, r4, #2
	tcmp	r1, #10			@ under 1 s (0 included, and 1-9, which the app never writes): stock's 2.5 s, so a tap
	tjcs	.Lh_hold		@ can't turn it off
	tmovs	r1, #25
.Lh_hold:
	tmovs	r4, #0
	tcmp	r0, r1
	tjcc	.Lh_set
	tmovs	r4, #24			@ stock_home adds one and acts at 25
.Lh_set:
	tmovs	r1, #0x46
	tstorerb r4, [r2, r1]		@ 0x84342a, stock_home's count
	tjl	stock_home
	tpop	{r4, pc}
	.align	2
.Lh_s:
	.word	0x841680		@ the settings in RAM (settings.h)
.Lh_in:
	.word	0x8433e4
.Lh_other:
	.word	0x0e012fef		@ Start, L3, R3, Select, Y, the D-pad, LB, RB, A, star, R4, L4, square
.Lh_sticks:
	.word	0x12080200		@ byte offsets from 0x8433e4: RX 0, RY 2, LX 8, LY 0x12
