/* SPDX-License-Identifier: GPL-3.0-or-later
 * Placement of each tweak's code in the controller v1.09 image. noop_write and rumble_write share 0x18390 (one or
 * the other is placed), so the link uses --no-check-sections. main_tick runs from RAM at 0x1738, stored at image
 * 0x7738 (dead RAM-code functions 0x1738-0x17d4). The Home ring's code runs in place from the blank 0x18400-0x18ff0,
 * with rumble_tail first; its state and level word are in the dead RAM code at 0x1640-0x16d4 (image 0x7640). home_task (the
 * Home hold, hook.s) runs from RAM right after main_tick, 0x1764-0x17d4 (image 0x7764). */
SECTIONS
{
	.packer 0xb908 : { *(.text.pack_xbox) *(.text.put16) *(.text.trig) *(.text.hat) *(.rodata.btn_src) }
	.noop 0x18390 : { *(.text.noop_write) }
	.rumble 0x18390 : { *(.text.rumble_write) *(.text.rumble_level) }
	.led 0x1738 : AT(0x7738) { *(.text.main_tick) *(.text.test_chords) *(.text.meter_stall) *(.text.meter_level) }
	.home 0x1764 : AT(0x7764) { *(.text.home_task) }
	.hook 0xa43c : { *(.hook) }
	.ringhook 0xd4f0 : { *(.ringhook) }
	.vhooka 0xf83c : { *(.vhooka) }
	.vhookb 0xf842 : { *(.vhookb) }
	.pollhook 0xa484 : { *(.pollhook) }
	.hgamea 0xdce6 : { *(.hgamea) }
	.hgameb 0xeaf4 : { *(.hgameb) }
	.hbuzza 0xa0f8 : { *(.hbuzza) }
	.hbuzzb 0xdaa8 : { *(.hbuzzb) }
	.hidle 0xd1c8 : { *(.hidle) }
	.hstickl 0xa90 : AT(0x6a90) { *(.hstickl) }
	.hstickr 0xabc : AT(0x6abc) { *(.hstickr) }
	.hscan 0xc910 : { *(.hscan) }
	.hidletask 0xa480 : { *(.hidletask) }
	.hidlesticks 0xa480 : { *(.hidlesticks) }
	.hidlereconnect 0xa480 : { *(.hidlereconnect) }
	.hhome 0xa478 : { *(.hhome) }
	.hunplug 0xea88 : { *(.hunplug) }
	.hota 0x178cc : { *(.hota) }
	.hsweep 0xa2dc : { *(.hsweep) }
	.sticks 0xb1e0 : { *(.sticks) }
	.resthook 0xa484 : { *(.resthook) }
	.hstall 0xa4ae : { *(.hstall) }
	.hmeter 0xb8e8 : { *(.hmeter) }
	.battlog 0x9964 : { *(.text.log_main_poll) *(.text.battlog_poll) }
	.loghook 0xa484 : { *(.loghook) }
	.battpct 0x9cec : { *(.text.battery_pct) *(.rodata.PCT_AT) }
	.hpcta 0xb5b6 : { *(.hpcta) }
	.hpctb 0xb5c0 : { *(.hpctb) }
	.wdog 0x20 : AT(0x6020) { *(.text.rest_main_poll) *(.text.rest_poll) }
	.stall 0x248c : AT(0x848c) { *(.text.stall_hook) }
	.sram 0x1210 : AT(0x7210) { *(.text.sram_guard) *(.text.scan_hook) *(.text.trigger) }
	.ringtail 0x18400 : {
		*(.text.rumble_tail) *(.text.pwm_off) *(.text.pulse_now) *(.text.ring_command) *(.text.ring_vendor)
		*(.text.main_poll) *(.text.ring_tick)
		. = MAX(., 0x3fc);   /* vendor_a and what follows at the addresses they shipped with (see ASSERT) */
		*(.text*) *(.rodata*) *(.battans) *(.idleentries)
	}
	.rest : { *(.text*) *(.data*) *(.bss*) *(COMMON) }
	/DISCARD/ : { *(.comment) }
}
ASSERT(SIZEOF(.packer) <= 0xbad4 - 0xb908, "packer overflows the stock slot")
ASSERT(pack_xbox == 0xb908, "pack_xbox is not first in the slot")
ASSERT(noop_write == 0x18390 && rumble_write == 0x18390, "write callbacks not at 0x18390")
ASSERT(SIZEOF(.rumble) <= 0x18400 - 0x18390, "rumble_write overflows the image tail")
/* LED_END (build.sh): 0x1764, where home_task starts; 0x17d4 in a diagnostic build (STACK_TEST, STALL_TEST, STALL_METER), whose
 * extra code in .led lands on home_task, so Home hold can't be installed with one. */
ASSERT(main_tick == 0x1738 && SIZEOF(.led) <= LED_END - 0x1738, "main_tick outside the dead RAM-code functions")
ASSERT(LED_END != 0x1764 || (home_task == 0x1764 && SIZEOF(.home) <= 0x17d4 - 0x1764), "home_task outside the dead RAM code after main_tick")
ASSERT(home_cfg == home_task + 4, "home_cfg moved: recipes.py writes the Home hold choice at image 0x7768")
ASSERT(SIZEOF(.hook) == 4, "hook is one tjl")
ASSERT(SIZEOF(.sram) <= 0x12d0 - 0x1210, "scan_hook outside the dead RAM code at 0x1210")
ASSERT(rumble_tail == 0x18400, "rumble_tail is not first in the blank area")
ASSERT(vendor_a == 0x187fc && main_poll == 0x184f8, "the Home ring's code moved: the other tweaks' hooks into it would change")
ASSERT(SIZEOF(.ringtail) <= 0x18ff0 - 0x18400, "the Home ring's code overflows the blank area")
ASSERT(SIZEOF(.ringhook) == 4 && SIZEOF(.vhooka) == 4 && SIZEOF(.vhookb) == 4 && SIZEOF(.pollhook) == 4 && SIZEOF(.resthook) == 4 && SIZEOF(.hstall) == 4, "a hook isn't one tjl")
ASSERT(SIZEOF(.battlog) <= 0x9cac - 0x9964, "the battery log outside the dead soft-float subtraction")
ASSERT(log_main_poll == 0x9964 && SIZEOF(.loghook) == 4, "log_main_poll is not first, or its hook isn't one tjl")
ASSERT(rest_main_poll == 0x20 && SIZEOF(.wdog) <= 0xb4 - 0x20, "the watchdog outside the dead RAM code at 0x20")
ASSERT(stall_hook == 0x248c && SIZEOF(.stall) <= 0x2500 - 0x248c, "stall_hook outside the dead RAM code at 0x248c")
ASSERT(SIZEOF(.hgamea) == 4 && SIZEOF(.hgameb) == 4 && SIZEOF(.hbuzza) == 4 && SIZEOF(.hbuzzb) == 4 && SIZEOF(.hidle) == 4 && SIZEOF(.hhome) == 4 && SIZEOF(.hstickl) == 4 && SIZEOF(.hstickr) == 4 && SIZEOF(.hscan) == 4, "a settings hook isn't one tjl")
ASSERT(SIZEOF(.battpct) <= 0x9d40 - 0x9cec, "battery_pct outside the dead count-leading-zeros and ffs at 0x9cea")
ASSERT(SIZEOF(.hpcta) == 2 && SIZEOF(.hpctb) == 4, "the percentage hooks aren't one tj and one tjl")
ASSERT(stick_filter == 0xb1e0 && SIZEOF(.sticks) == 0xb23e - 0xb1e0, "the stick filter isn't exactly over stock's")
ASSERT(SIZEOF(.rest) == 0, "unplaced code or data")
