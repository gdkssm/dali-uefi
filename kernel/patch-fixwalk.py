#!/usr/bin/env python3
# DALI_FIXWALK v3: populate 前后 PMD 原值 + __pa_symbol(ptep) + AT S1E1W→PAR_EL1
# 记录格式（48 字节/项，槽 24 起，0xaed80100 + i*48）：
#   0 pmd_before(8) | 8 addr(8) | 16 pmd_after(8) | 24 par_before(8) | 32 par_after(8)
#   40 tag2(4) | 44 ptep_pa 的低 32 位标记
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
		unsigned long dali_d = 0xaed80100UL + (unsigned long)dali_w * 48;
		unsigned long dali_pb, dali_pa1, dali_pa2;
		unsigned long dali_fv = 0xffffffffff22f000UL;

		asm volatile("at s1e1w, %1\\n\\tisb\\n\\tmrs %0, par_el1"
			     : "=r"(dali_pb) : "r"(dali_fv) : "memory");
		*(volatile u32 *)(dali_d + 0)  = (u32)pmd_val(pmd);
		*(volatile u32 *)(dali_d + 4)  = (u32)((u64)pmd_val(pmd) >> 32);
		*(volatile u32 *)(dali_d + 8)  = (u32)addr;
		*(volatile u32 *)(dali_d + 12) = (u32)(addr >> 32);
		*(volatile u32 *)(dali_d + 24) = (u32)dali_pb;
		*(volatile u32 *)(dali_d + 28) = (u32)(dali_pb >> 32);

		if (pmd_none(pmd) || !pmd_table(pmd)) {
			ptep = bm_pte[BM_PTE_TABLE_IDX(addr)];
			__pmd_populate(pmdp, __pa_symbol(ptep),
				       PMD_TYPE_TABLE | PMD_TABLE_AF);
		}

		/* 回读刚写进去的描述符，并再问一次硬件 */
		{
			pmd_t dali_pmd2 = READ_ONCE(*pmdp);
			unsigned long dali_pptep = (unsigned long)__pa_symbol(bm_pte[BM_PTE_TABLE_IDX(addr)]);
			asm volatile("at s1e1w, %1\\n\\tisb\\n\\tmrs %0, par_el1"
				     : "=r"(dali_pa2) : "r"(dali_fv) : "memory");
			*(volatile u32 *)(dali_d + 16) = (u32)pmd_val(dali_pmd2);
			*(volatile u32 *)(dali_d + 20) = (u32)((u64)pmd_val(dali_pmd2) >> 32);
			*(volatile u32 *)(dali_d + 32) = (u32)dali_pa2;
			*(volatile u32 *)(dali_d + 36) = (u32)(dali_pa2 >> 32);
			*(volatile u32 *)(dali_d + 40) = (u32)dali_pptep;
			*(volatile u32 *)(dali_d + 44) = 0x4b4c4157UL;
		}
		dali_w++;
		return;
	}

	if (pmd_none(pmd)) {
"""
# 注意：命中探针时已自行 populate 并 return，避免重复改写；未命中时走原逻辑

if "#include <asm/memory.h>" not in s:
    s = s.replace("#include <asm/fixmap.h>",
                  "#include <asm/fixmap.h>\n#include <asm/memory.h>", 1)

if ANCHOR not in s:
    print("DALI_FIXWALK: anchor not found, aborting", file=sys.stderr)
    sys.exit(1)

open(SRC, "w").write(s.replace(ANCHOR, NEW, 1))
print("patched: fixwalk v3")
