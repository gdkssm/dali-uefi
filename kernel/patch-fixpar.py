#!/usr/bin/env python3
"""分阶段 AT S1E1W 探针：每条语句之前问一次 fixmap VA 能不能写。

结果落在 0xaed801A0 + n*16：
  +0  PAR_EL1 低 32 位
  +4  PAR_EL1 高 32 位
  +8  tag 0x41504100 + n（'APA'+n）
  +12 0
PAR bit0 = 1 表示 fault，[6:1] 为 FST：0x06=translation L2 空表，
0x07=translation L3（表走到位、叶子没装，正常态）。
"""
import sys

SRC = sys.argv[1]
s = open(SRC).read()

BASELINE = """\t/* DALI_FIXPROBE */
\t{
\t\tunsigned long dali_fv = 0xffffffffff22f000UL;
\t\tunsigned long dali_par;
\t\tasm volatile("at s1e1w, %1\\n\\tisb\\n\\tmrs %0, par_el1"
\t\t\t     : "=r"(dali_par) : "r"(dali_fv) : "memory");
\t\t*(volatile u32 *)0xaed80190UL = (u32)dali_par;
\t\t*(volatile u32 *)0xaed80194UL = (u32)(dali_par >> 32);
\t\t*(volatile u32 *)0xaed80198UL = 0x41505458UL;
\t}
"""

if "DALI_FIXPROBE" in s:
    s = s.replace(BASELINE, "\t/* DALI_FIXPROBE: 由 patch-fixpar 接管 */\n", 1)

ANCHORS = [
    ("\tsetup_machine_fdt(__fdt_pointer);\n", 0),
    ("\tcapture_bootloader_devinfo();\n", 1),
    ("\tsetup_embedded_fdt();\n", 2),
    ("\tjump_label_init();\n", 3),
    ("\tparse_early_param();\n", 4),
    ("\tdynamic_scs_init();\n", 5),
    ("\tlocal_daif_restore(DAIF_PROCCTX_NOIRQ);\n", 6),
    ("\tpaging_init();\n", 7),
]


def probe(n):
    off = n * 16
    return ("\t/* DALI_PARPROBE %d */\n"
            "\t{\n"
            "\t\tunsigned long dali_pv = 0xffffffffff22f000UL, dali_pp;\n"
            "\t\tasm volatile(\"at s1e1w, %%1\\n\\tisb\\n\\tmrs %%0, par_el1\"\n"
            "\t\t\t     : \"=r\"(dali_pp) : \"r\"(dali_pv) : \"memory\");\n"
            "\t\t*(volatile u32 *)(0xaed801a0UL + %d) = (u32)dali_pp;\n"
            "\t\t*(volatile u32 *)(0xaed801a4UL + %d) = (u32)(dali_pp >> 32);\n"
            "\t\t*(volatile u32 *)(0xaed801a8UL + %d) = 0x41504100UL + %dU;\n"
            "\t\t*(volatile u32 *)(0xaed801acUL + %d) = 0U;\n"
            "\t}\n" % (n, off, off, off, n, off))


for anchor, n in ANCHORS:
    if anchor not in s:
        print("!! anchor missing: %r" % anchor)
        continue
    s = s.replace(anchor, probe(n) + anchor, 1)
    print("probe %d ok" % n)

open(SRC, "w").write(s)
print("patched: setup_arch PAR probes 0..7")
