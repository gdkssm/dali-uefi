#!/usr/bin/env python3
"""页表转储探针（p188）。

在 __enable_mmu 里 `set_sctlr_el1 x0`（开 MMU 前一条）之前，把
TTBR0/TTBR1/TCR/MAIR/SCTLR 和 `_text` 附近 3 个 L1 表项写进 ramoops。

p188 改动：
  * **先写魔数 PTDP**，再写其它值——即使后面读页表出错卡死，魔数也已经落盘；
  * 数据块放到 0xaec3f040（DDG 块 f000~f030 之后、实测能活下来的区域）与镜像
    0xaec1e040，主份被 console 覆盖时还有镜像份。

  0xaec3f040 +0x00 PTDP    +0x08 TTBR0   +0x10 TTBR1  +0x18 TCR
             +0x20 MAIR    +0x28 SCTLR   +0x30/+0x38/+0x40  L1[idx-1..idx+1]
"""
import sys

HEAD = 'arch/arm64/kernel/head.S'
s = open(HEAD).read()

if 'DALI ptdump' in s:
    print('already patched')
    sys.exit(0)

ANCHOR = 'set_sctlr_el1\tx0\n'
if s.count(ANCHOR) != 1:
    sys.exit('anchor not found: set_sctlr_el1 x0 (count=%d)' % s.count(ANCHOR))

BODY = '''	/* DALI ptdump: 先落魔数，再转储页表关键项（全部物理写，MMU 还没开） */
	movz	x14, #0xf000
	movk	x14, #0xaec3, lsl #16
	movz	x15, #0xf800
	movk	x15, #0xaec3, lsl #16
	movz	w9, #0x5054
	movk	w9, #0x4450, lsl #16
	str	w9, [x14, #0]
	str	w9, [x15, #0]
	movz	w8, #0xc3d4
	movk	w8, #0xa1b2, lsl #16
	str	w8, [x14, #0x70]
	str	w8, [x15, #0x70]
	mrs	x9, ttbr0_el1
	str	x9, [x14, #8]
	str	x9, [x15, #8]
	mrs	x9, ttbr1_el1
	str	x9, [x14, #16]
	str	x9, [x15, #16]
	mrs	x9, tcr_el1
	str	x9, [x14, #24]
	str	x9, [x15, #24]
	mrs	x9, mair_el1
	str	x9, [x14, #32]
	str	x9, [x15, #32]
	mrs	x9, sctlr_el1
	str	x9, [x14, #40]
	str	x9, [x15, #40]
	mrs	x13, ttbr1_el1
	lsr	x13, x13, #12
	lsl	x13, x13, #12
	cbz	x13, 9f
	adrp	x12, _text
	lsr	x12, x12, #30
	and	x12, x12, #0x1ff
	cmp	x12, #1
	b.lo	8f
	sub	x12, x12, #1
8:	add	x10, x13, x12, lsl #3
	ldp	x9, x11, [x10]
	str	x9, [x14, #48]
	str	x11, [x14, #56]
	str	x9, [x15, #48]
	str	x11, [x15, #56]
	ldr	x9, [x10, #16]
	str	x9, [x14, #64]
	str	x9, [x15, #64]
9:
'''

s = s.replace(ANCHOR, BODY + ANCHOR, 1)
open(HEAD, 'w').write(s)
print('ptdump v2 patched')
