#!/usr/bin/env python3
"""pscireset：在指定早期代码点主动 PSCI SYSTEM_RESET（免读内存的观测通道）。

位点由环境变量 DALI_PSI_POINT 决定：
  entry             —— primary_entry 内核第一条指令（必到，用来验证加载链路 + 复位通道）
  primary_switch    —— __primary_switch 入口（MMU 打开之前）
  primary_switched  —— __primary_switched 入口（MMU 打开之后，__enable_mmu 的返回点）

复位方式：PSCI(System_RESET via smc) 在本机 EL1 下未触发，改用 MTK TOPRGU 直写
(0x10007018=0x88000001)；TOPRGU 复位在 LK 里记为非 WDT 复位，可区分。

判读：正常崩溃回退时 LK 报 rc_wdt_status=6 / exp_type=1；
若复位原因变化，说明内核执行到了该点且 PSCI 复位可用。
"""
import os
import re
import sys

HEAD = "arch/arm64/kernel/head.S"
POINT = os.environ.get("DALI_PSI_POINT", "primary_switch").strip()
ANCHOR_NAME = "primary_entry" if POINT == "entry" else "__" + POINT
ANCHOR_RE = r"^SYM_(?:CODE|FUNC)_START(?:_LOCAL)?\(%s\)$" % ANCHOR_NAME

ASM = """
	/* DALI probe: 走到 %s，写 MTK TOPRGU 软复位寄存器 0x10007018 = 0x88000001 */
	mov	w0, #0x1
	movk	w0, #0x8800, lsl #16
	mov	w1, #0x7000
	movk	w1, #0x1000, lsl #16	/* x1 = 0x10007000 (TOPRGU) */
	str	w0, [x1, #0x18]		/* WDT_SWSYSRST */
	dsb	sy
1:	wfi
	b	1b
""" % POINT


def main():
    src = open(HEAD).read()
    m = list(re.finditer(ANCHOR_RE, src, re.M))
    if len(m) != 1:
        print("ERROR: anchor %s count=%d" % (POINT, len(m)))
        sys.exit(1)
    pos = m[0].end()
    src = src[:pos] + "\n" + ASM + src[pos:]
    open(HEAD, "w").write(src)
    print("pscireset: patched %s" % POINT)


if __name__ == "__main__":
    main()
