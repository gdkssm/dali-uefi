#!/usr/bin/env python3
# DALI_FIXWALK: 在 early_fixmap_init_pte 里把 PMD 原值打到 ramoops 槽 24，
# 并强制把"非表"的 PMD 项覆盖成 bm_pte 表（fixmap 区必须是 4K 映射）。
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
		unsigned long dali_d = 0xaed80100UL + (unsigned long)dali_w * 16;
		*(volatile u32 *)(dali_d + 0)  = (u32)dali_pv;
		*(volatile u32 *)(dali_d + 4)  = (u32)(dali_pv >> 32);
		*(volatile u32 *)(dali_d + 8)  = (u32)addr;
		*(volatile u32 *)(dali_d + 12) = 0x4b4c4157UL;
		dali_w++;
	}

	if (pmd_none(pmd) || !pmd_table(pmd)) {
"""

if ANCHOR not in s:
    print("DALI_FIXWALK: anchor not found, aborting", file=sys.stderr)
    sys.exit(1)

open(SRC, "w").write(s.replace(ANCHOR, NEW, 1))
print("patched: fixwalk")
