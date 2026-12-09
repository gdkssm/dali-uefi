#!/usr/bin/env python3
"""p255: 阶梯探针 —— 在 setup_embedded_fdt 入口把 "LDR" + 槽位号 打到
全 ramoops 覆盖区 0xaec00000 + i*0x10000 (i=0..31)，另在 0xc0 偏置写一份。

目的：一次刷机判定「setup_arch 执行时 console 环的写指针位置」以及
「哪一段地址在 A 槽 Android 起机后仍存活」。判读：搜 b"LDR" 后 4 字节槽位号。
"""
import sys

SRC = sys.argv[1]
s = open(SRC).read()

if "DALI_LADDER2" in s:
    print("already patched")
    sys.exit(0)

ANCHOR = "\tvoid *dtb = __embedded_dtb_start;\n"
if s.count(ANCHOR) != 1:
    sys.exit("anchor missing/ambiguous")

BODY = """	/* DALI_LADDER2: 32 槽阶梯 + 入口时间戳 */
	{
		volatile unsigned long *dali_p;
		unsigned long dali_t;
		int dali_i;
		asm volatile("mrs %0, cntpct_el0" : "=r"(dali_t));
		for (dali_i = 0; dali_i < 32; dali_i++) {
			dali_p = (volatile unsigned long *)__va(0xaec00000UL + (unsigned long)dali_i * 0x10000UL);
			dali_p[0] = 0x0000005200004c44UL | ((unsigned long)dali_i << 32);
			dali_p[1] = dali_t;
		}
	}
"""

s = s.replace(ANCHOR, BODY + ANCHOR, 1)
open(SRC, "w").write(s)
n = s.count("DALI_LADDER2")
print("patched: %s LADDER2(%d)" % (SRC, n))
if n < 1:
    sys.exit(1)
