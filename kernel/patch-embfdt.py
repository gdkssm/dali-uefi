#!/usr/bin/env python3
"""p250：setup_embedded_fdt() 内部三探针。

CONFIG_ARM64_EMBEDDED_DTB=y，内嵌 dali.dtb，函数走 #ifdef 分支，
依次 early_init_dt_verify / early_init_dt_scan_chosen / of_flat_dt_get_machine_name。

槽位沿用物理通道 0xaec00000 + slot*0x10000 + 0x100，值 = 0x53455300 + slot：
  E01 slot 20 函数入口（early_init_dt_verify 之前）
  E02 slot 21 early_init_dt_scan_chosen 之后
  E03 slot 22 返回前（of_flat_dt_get_machine_name 之后）
"""
import sys

SRC = sys.argv[1] if len(sys.argv) > 1 else "arch/arm64/kernel/setup.c"
s = open(SRC).read()

if "DALI_EMBFDT" in s:
    print("already patched")
    sys.exit(0)

TAG = "DALI_EMBFDT"


def mark(slot, tag):
    return (
        "\t/* %s %s */\n"
        "\t*(volatile u32 *)0x%xUL = 0x%x;\n"
        % (TAG, tag, 0xaec00000 + 0x10000 * slot + 0x100, 0x53455300 + slot)
    )


def ins_before(anchor, code, label):
    global s
    if s.count(anchor) != 1:
        print("anchor missing/ambiguous: %s (%d)" % (label, s.count(anchor)))
        sys.exit(1)
    i = s.find(anchor)
    s = s[:i] + code + s[i:]


def ins_after(anchor, code, label):
    global s
    if s.count(anchor) != 1:
        print("anchor missing/ambiguous: %s (%d)" % (label, s.count(anchor)))
        sys.exit(1)
    i = s.find(anchor) + len(anchor)
    s = s[:i] + code + s[i:]


F0 = "void __init setup_embedded_fdt(void)\n{\n"
if F0 not in s:
    print("anchor not found: setup_embedded_fdt body")
    sys.exit(1)

ins_after(F0, mark(20, "E01"), "fn entry")
ins_after("\tearly_init_dt_scan_chosen(phys_to_virt(dtb_phys));\n", mark(21, "E02"), "scan_chosen")
ins_after("\tof_flat_dt_get_machine_name();\n", mark(22, "E03"), "machine_name")

n = s.count("/* " + TAG)
open(SRC, "w").write(s)
print("patched: %s EMBFDT(%d marks)" % (SRC, n))
if n < 3:
    sys.exit(1)
