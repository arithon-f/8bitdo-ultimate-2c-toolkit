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
