#!/usr/bin/env python3
"""p252: setup_embedded_fdt 五探针 + 调用点两侧探针（全部落在 2MB 环内）

dump 覆盖 PA 0xaec00000..0xaedf5c2c（console-ramoops 2MB）。
可用 slot 0..19；slot 14..19 在环尾，不会被 console 早期文本覆盖。
旧 p251 用 slot 20..24（0xaec140100 起）全部落在环外 -> 假阴性，作废。
"""
import sys

SRC = sys.argv[1]
s = open(SRC).read()

if "DALI_EMBFDT" in s:
    print("already patched")
    sys.exit(0)

_SLOT = [14]

def mark(where, tag, anchor, after=True):
    """after=True: 插在锚点行之前。after=False: 插在锚点行之后。"""
    global s
    n = s.count(anchor)
    if n != 1:
        sys.exit("anchor missing/ambiguous: %s (%d)" % (tag, n))
    slot = _SLOT[0]
    _SLOT[0] += 1
    if slot > 19:
        sys.exit("slot overflow")

    # p257: 探针区移到 dfdsoc_dump reserved 段 0xef800000（no-map，A 槽不碰）
    pa = 0xef810000 + (slot - 14) * 0x100
    val = 0x53455300 + slot
    blk = (
        "\t/* DALI_EMBFDT %s */\n"
        "\t*(volatile u32 *)__va(0x%08xUL) = 0x%08xUL;\n"
        % (tag, pa, val)
    )
    i = s.find(anchor)
    j = i if after else i + len(anchor)
    s = s[:j] + blk + s[j:]

# ---- DALI_FIXPAR: at s1e1w 地址转换探针（原 patch-fixpar.py，已合并进来，
#      必须在本脚本之前打，否则锚点会被本脚本的块切断） ----
PAR_ANCHORS = [
    ("\tsetup_machine_fdt(__fdt_pointer);\n", 0),
    ("\tcapture_bootloader_devinfo();\n", 1),
    ("\tsetup_embedded_fdt();\n", 2),
    ("\tjump_label_init();\n", 3),
]

def parprobe(n):
    off = n * 16
    return ("\t/* DALI_PARPROBE %d */\n"
            "\t{\n"
            "\t\tunsigned long dali_pv = 0xffffffffff22f000UL, dali_pp;\n"
            "\t\tasm volatile(\"at s1e1w, %%1\\n\\tisb\\n\\tmrs %%0, par_el1\"\n"
            "\t\t\t     : \"=r\"(dali_pp) : \"r\"(dali_pv) : \"memory\");\n"
            "\t\t*(volatile u32 *)(0xef820000UL + %d) = (u32)dali_pp;\n"
            "\t\t*(volatile u32 *)(0xaed801a4UL + %d) = (u32)(dali_pp >> 32);\n"
            "\t\t*(volatile u32 *)(0xaed801a8UL + %d) = 0x41504100UL + %dU;\n"
            "\t\t*(volatile u32 *)(0xaed801acUL + %d) = 0U;\n"
            "\t}\n" % (n, off, off, off, n, off))

for anchor, n in PAR_ANCHORS:
    if anchor not in s:
        print("!! PAR anchor missing: %r" % anchor)
        continue
    s = s.replace(anchor, parprobe(n) + anchor, 1)
    print("PARPROBE %d ok" % n)

# 调用点之后：E06 紧跟在 setup_embedded_fdt(); 之后（此时中间已夹 PARPROBE 2）
mark("call", "E06", "\tsetup_embedded_fdt();\n", after=False)

# 函数体内五探针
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
