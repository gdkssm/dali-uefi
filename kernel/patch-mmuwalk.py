#!/usr/bin/env python3
# DALI_CLEARPROBE: 在 init_clear_pgtable() 入口先用 AT S1E1W 问硬件
# "这个 VA 现在能不能写"，再照常 clear_page。写不了时 fault 就发生在后面。
# 记录写到 0xaed80240 + n*16：[+0]=table VA(low32) [+4]=PAR low32
#                          [+8]=PAR high32  [+12]=tag 0x52434c00+n
import sys

SRC = sys.argv[1]
s = open(SRC).read()

ANCHOR = "static void init_clear_pgtable(void *table)\n{\n"
if ANCHOR not in s:
    print("!! anchor missing for init_clear_pgtable")
    sys.exit(1)

PROBE = """	/* DALI_CLEARPROBE */
	{
		static int dali_cn;
		if (dali_cn < 8) {
			unsigned long dali_par;
			asm volatile("at s1e1w, %1\\n\\tisb\\n\\tmrs %0, par_el1"
				     : "=r"(dali_par) : "r"((unsigned long)table) : "memory");
			*(volatile u32 *)(0xaed80240UL + dali_cn * 16) = (u32)(unsigned long)table;
			*(volatile u32 *)(0xaed80244UL + dali_cn * 16) = (u32)dali_par;
			*(volatile u32 *)(0xaed80248UL + dali_cn * 16) = (u32)(dali_par >> 32);
			*(volatile u32 *)(0xaed8024cUL + dali_cn * 16) = 0x52434c00UL + (u32)dali_cn;
			dali_cn++;
		}
	}
"""

s = s.replace(ANCHOR, ANCHOR + PROBE, 1)
open(SRC, "w").write(s)
print("patched: init_clear_pgtable DALI_CLEARPROBE")
