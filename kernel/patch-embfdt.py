#!/usr/bin/env python3
"""p250b: setup_embedded_fdt 四探针（对齐上游真实源码）"""
import sys

SRC = sys.argv[1]
s = open(SRC).read()

if "DALI_EMBFDT" in s:
    print("already patched")
    sys.exit(0)

_SLOT = [0]


def mark(where, tag, anchor, after=True):
    global s
    n = s.count(anchor)
    if n != 1:
        sys.exit("anchor missing/ambiguous: %s (%d)" % (tag, n))
    _SLOT[0] += 1
    slot = 20 + _SLOT[0] - 1
    val = 0x53455300 + slot
    blk = (
        "\t/* DALI_EMBFDT %s */\n"
        "\t*(volatile u32 *)__va(0xaec00000UL + 0x10000UL * %dUL + 0x100UL) = 0x%08xUL;\n"
        % (tag, slot, val)
    )
    i = s.find(anchor)
    j = i if after else i + len(anchor)
    s = s[:j] + blk + s[j:]


mark("enter", "E01", "\tvoid *dtb = __embedded_dtb_start;\n")
mark("sizecheck", "E02", "\tif (size <= 0) {\n")
mark("verify", "E03",
     "\tif (!early_init_dt_verify(dtb, __pa_symbol(__embedded_dtb_start))) {\n")
mark("scanchosen", "E04", "\tif (early_init_dt_scan_chosen(boot_command_line))\n")
mark("machine", "E05",
     "\tname = of_flat_dt_get_machine_name();\n\tif (name) {\n")

open(SRC, "w").write(s)
n = s.count("DALI_EMBFDT")
print("patched: %s EMBFDT(%d marks)" % (SRC, n))
if n < 5:
    sys.exit(1)
