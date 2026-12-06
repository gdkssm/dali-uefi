#!/usr/bin/env python3
# DALI_CLEARPROBE v2: init_clear_pgtable 入口
#   1) AT S1E1W → PAR 存 before
#   2) tlbi vmalle1; dsb; isb  （清整个 EL1 TLB）
#   3) AT S1E1W 再问一次 → PAR 存 after
#   4) 记 SCTLR_EL1 / TTBR1_EL1
#   然后照常 clear_page。若崩溃消失 → 之前是 stale TLB 旧描述符。
# 记录 0xaed80240 + n*32：[+0]=va [+4]=par_before_lo [+8]=par_before_hi
#   [+12]=par_after_lo [+16]=par_after_hi [+20]=sctlr [+24]=ttbr1_lo
#   [+28]=tag 0x52434c00+n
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
			unsigned long dali_p1, dali_p2, dali_s, dali_t;
			asm volatile("at s1e1w, %4\\n\\tisb\\n\\tmrs %0, par_el1"
				     : "=r"(dali_p1) : "r"(0UL), "r"(0UL), "r"(0UL),
				       "r"((unsigned long)table) : "memory");
			asm volatile("dsb sy\\n\\ttlbi vmalle1\\n\\tdsb sy\\n\\tisb\\n\\tat s1e1w, %3\\n\\tisb\\n\\tmrs %0, par_el1\\n\\tmrs %1, sctlr_el1\\n\\tmrs %2, ttbr1_el1"
				     : "=r"(dali_p2), "=r"(dali_s), "=r"(dali_t)
				     : "r"((unsigned long)table) : "memory");
			*(volatile u32 *)(0xaed80240UL + dali_cn * 32) = (u32)(unsigned long)table;
			*(volatile u32 *)(0xaed80244UL + dali_cn * 32) = (u32)dali_p1;
			*(volatile u32 *)(0xaed80248UL + dali_cn * 32) = (u32)(dali_p1 >> 32);
			*(volatile u32 *)(0xaed8024cUL + dali_cn * 32) = (u32)dali_p2;
			*(volatile u32 *)(0xaed80250UL + dali_cn * 32) = (u32)(dali_p2 >> 32);
			*(volatile u32 *)(0xaed80254UL + dali_cn * 32) = (u32)dali_s;
			*(volatile u32 *)(0xaed80258UL + dali_cn * 32) = (u32)dali_t;
			*(volatile u32 *)(0xaed8025cUL + dali_cn * 32) = 0x52434c00UL + (u32)dali_cn;
			if (dali_cn == 0) {
				unsigned long dali_m0, dali_m1;
				asm volatile("mrs %0, id_aa64mmfr0_el1\\n\\tmrs %1, id_aa64mmfr1_el1"
					     : "=r"(dali_m0), "=r"(dali_m1));
				*(volatile u32 *)(0xaed80280UL) = (u32)dali_m0;
				*(volatile u32 *)(0xaed80284UL) = (u32)(dali_m0 >> 32);
				*(volatile u32 *)(0xaed80288UL) = (u32)dali_m1;
				*(volatile u32 *)(0xaed8028cUL) = (u32)(dali_m1 >> 32);
				*(volatile u32 *)(0xaed80290UL) = 0x4d4d4652UL;
			}
			dali_cn++;
		}
	}
"""

s = s.replace(ANCHOR, ANCHOR + PROBE, 1)
open(SRC, "w").write(s)
print("patched: init_clear_pgtable DALI_CLEARPROBE v2 (tlbi vmalle1)")
