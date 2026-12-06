#!/usr/bin/env python3
# DALI_FIXWALK v2: 在 early_fixmap_init_pte 里把 PMD 原值 + TTBR1 + pmdp 物理地址
# 打到 ramoops 槽 24（每项 32 字节），并强制把"非表"的 PMD 项重挂到 bm_pte。
import sys

SRC = sys.argv[1] if len(sys.argv) > 1 else "arch/arm64/mm/fixmap.c"
s = open(SRC).read()

ANCHOR = """static void __init early_fixmap_init_pte(pmd_t *pmdp, unsigned long addr)
{
	pmd_t pmd = READ_ONCE(*pmdp);
	pte_t *ptep;

	if (pmd_none(pmd)) {
"""
NEW = """static void __init early_fixmap_init_pte(pmd_t *pmdp, unsigned long addr)
{
	pmd_t pmd = READ_ONCE(*pmdp);
	pte_t *ptep;
	static int dali_w;

	if (dali_w < 6) {
		unsigned long dali_pv = pmd_val(pmd);
		unsigned long dali_d = 0xaed80100UL + (unsigned long)dali_w * 32;
		unsigned long dali_t1;
		asm volatile("mrs %0, ttbr1_el1" : "=r"(dali_t1));
		*(volatile u32 *)(dali_d + 0)  = (u32)dali_pv;
		*(volatile u32 *)(dali_d + 4)  = (u32)(dali_pv >> 32);
		*(volatile u32 *)(dali_d + 8)  = (u32)addr;
		*(volatile u32 *)(dali_d + 12) = 0x4b4c4157UL;
		*(volatile u32 *)(dali_d + 16) = (u32)dali_t1;
		*(volatile u32 *)(dali_d + 20) = (u32)(dali_t1 >> 32);
		*(volatile u32 *)(dali_d + 24) = (u32)(unsigned long)__pa(pmdp);
		*(volatile u32 *)(dali_d + 28) = (u32)(((unsigned long)__pa(pmdp)) >> 32);
		dali_w++;
	}

	if (pmd_none(pmd) || !pmd_table(pmd)) {
"""

if "#include <asm/memory.h>" not in s:
    s = s.replace("#include <asm/fixmap.h>",
                  "#include <asm/fixmap.h>\n#include <asm/memory.h>", 1)

if ANCHOR not in s:
    print("DALI_FIXWALK: anchor not found, aborting", file=sys.stderr)
    sys.exit(1)

open(SRC, "w").write(s.replace(ANCHOR, NEW, 1))
print("patched: fixwalk v2")
