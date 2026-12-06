#!/usr/bin/env python3
"""v5: 在 primary_entry 最前面把 boot 寄存器快照写进 ramoops console 尾部（MMU off，纯物理写）。

用途：确认 LK 交棒时的真实状态——CurrentEL、SCTLR/TCR/TTBR、HCR_EL2、ID_AA64MMFR0、x0(dtb)、x1。
写在 0xaec20100 起，读法：dd skip=2093312 count=96 或 grep 十六进制。
"""
import re, sys

PHYS = 0xAEC1F000
HEAD = "arch/arm64/kernel/head.S"

ASM = """
	/* DALI mark: boot 寄存器快照 */
	movz	x9, #0xaEC1, lsl #16
	movk	x9, #0xf000
	mrs	x10, CurrentEL
	str	x10, [x9, #0x00]
	mrs	x10, sctlr_el1
	str	x10, [x9, #0x08]
	mrs	x10, tcr_el1
	str	x10, [x9, #0x10]
	mrs	x10, ttbr0_el1
	str	x10, [x9, #0x18]
	mrs	x10, ttbr1_el1
	str	x10, [x9, #0x20]
	mrs	x10, id_aa64mmfr0_el1
	str	x10, [x9, #0x28]
	mrs	x10, mpidr_el1
	str	x10, [x9, #0x30]
	/* x0..x3 由 bootloader 传入 */
	str	x0, [x9, #0x38]
	str	x1, [x9, #0x40]
	str	x2, [x9, #0x48]
	str	x3, [x9, #0x50]
	/* SCTLR_EL2 / HCR_EL2 只能在 EL2 读，失败就跳过 */
	mov	x10, #0xdead
	str	x10, [x9, #0x58]
	str	x10, [x9, #0x60]
	mrs	x11, CurrentEL
	cmp	x11, #0x8
	b.lo	1f
	mrs	x10, sctlr_el2
	str	x10, [x9, #0x58]
	mrs	x10, hcr_el2
	str	x10, [x9, #0x60]
1:
	mov	x11, #0xdalid
	str	x11, [x9, #0x68]
"""

def main():
    s = open(HEAD).read()
    anchor = "SYM_CODE_START(primary_entry)\n"
    if s.count(anchor) != 1:
        sys.exit("anchor primary_entry count != 1")
    body = ASM.replace("mov	x11, #0xdalid", "movz	x11, #0xdad1\n\tmovk	x11, #0x1d00, lsl #16")
    s = s.replace(anchor, anchor + body, 1)
    open(HEAD, "w").write(s)
    print("OK marks5")

if __name__ == "__main__":
    main()
