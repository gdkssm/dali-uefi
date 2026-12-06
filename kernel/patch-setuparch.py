#!/usr/bin/env python3
"""在 arm64 setup_arch() 里逐阶段打点。

前半段（cpu_uninstall_idmap 之前）用物理地址写 —— 此时 init idmap 还在。
后半段用 __va()（线性映射）—— cpu_uninstall_idmap 之后物理直写会 fault。

标记：
  M01 setup_arch 入口
  M02 early_fixmap_init 后
  M03 setup_machine_fdt 后
  M04 capture_bootloader_devinfo 后
  M05 setup_embedded_fdt 后
  M06 jump_label_init 后
  M07 parse_early_param 后
  M08 dynamic_scs_init 后
  M09 local_daif_restore 后
  M10 cpu_uninstall_idmap 后（__va）
  M11 arm64_memblock_init 后（__va）
  M12 paging_init 后（__va）
  M13 bootmem_init 后（__va）
  M14 request_standard_resources 后（__va）
  M15 smp_init_cpus 后（__va）
"""
import sys

SRC = sys.argv[1] if len(sys.argv) > 1 else "arch/arm64/kernel/setup.c"
s = open(SRC).read()

if "DALI_SARCH" in s:
    print("already patched")
    sys.exit(0)

TAG = "DALI_SARCH"


def mark(slot, tag, use_va=False):
    phys = 0xaec00000 + 0x10000 * slot + 0x100
    if use_va:
        expr = "__va(0x%xUL)" % phys
    else:
        expr = "0x%xUL" % phys
    return (
        "\t/* %s %s */\n"
        "\t*(volatile u32 *)%s = 0x%x;\n"
        % (TAG, tag, expr, 0x53485300 + slot)
    )


def ins_after(anchor, code):
    global s
    if anchor not in s:
        print("anchor not found: %r" % anchor)
        sys.exit(1)
    i = s.find(anchor) + len(anchor)
    s = s[:i] + code + s[i:]


P = [
    ("\tsetup_initial_init_mm(_text, _etext, _edata, _end);\n", 1, "M01", False),
    ("\tearly_ioremap_init();\n", 2, "M02", False),
    ("\tsetup_machine_fdt(__fdt_pointer);\n", 3, "M03", False),
    ("\tcapture_bootloader_devinfo();\n", 4, "M04", False),
    ("\tsetup_embedded_fdt();\n", 5, "M05", False),
    ("\tjump_label_init();\n", 6, "M06", False),
    ("\tparse_early_param();\n", 7, "M07", False),
    ("\tdynamic_scs_init();\n", 8, "M08", False),
    ("\tlocal_daif_restore(DAIF_PROCCTX_NOIRQ);\n", 9, "M09", False),
    ("\tpaging_init();\n", 12, "M12", True),
    ("\tbootmem_init();\n", 13, "M13", True),
    ("\trequest_standard_resources();\n", 14, "M14", True),
    ("\tsmp_init_cpus();\n", 15, "M15", True),
]

import os
if os.environ.get("DALI_DAIF") == "1":
    # 保持 DAIF 全屏蔽，验证"解屏蔽后挂起 SError 打死内核"这一假设
    if "\tlocal_daif_restore(DAIF_PROCCTX_NOIRQ);\n" not in s:
        print("daif anchor missing")
        sys.exit(1)
    s = s.replace("\tlocal_daif_restore(DAIF_PROCCTX_NOIRQ);\n",
                  "\t/* DALI_DAIF: keep DAIF masked */\n", 1)
    P = [(a if a != "\tlocal_daif_restore(DAIF_PROCCTX_NOIRQ);\n"
          else "\t/* DALI_DAIF: keep DAIF masked */\n", sl, t, v) for a, sl, t, v in P]
    print("daif: local_daif_restore disabled")

for anchor, slot, tag, use_va in P:
    ins_after(anchor, mark(slot, tag, use_va))

# DALI_FIXPROBE: early_fixmap_init 之后问硬件"FIX_PTE 这个 VA 能不能写"（AT S1E1W）。
# 不直写，所以不会挂机；结果落在 0xaed80190（PAR）+ 0xaed80198（TXPA）。
ins_after(mark(2, "M02", False), """
\t/* DALI_FIXPROBE */
\t{
\t\tunsigned long dali_fv = 0xffffffffff22f000UL;
\t\tunsigned long dali_par;
\t\tasm volatile("at s1e1w, %1\\n\\tisb\\n\\tmrs %0, par_el1"
\t\t\t     : "=r"(dali_par) : "r"(dali_fv) : "memory");
\t\t*(volatile u32 *)0xaed80190UL = (u32)dali_par;
\t\t*(volatile u32 *)0xaed80194UL = (u32)(dali_par >> 32);
\t\t*(volatile u32 *)0xaed80198UL = 0x41505458UL;
\t}
""")

open(SRC, "w").write(s)
print("patched: setup_arch M01..M15")
