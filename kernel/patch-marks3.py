#!/usr/bin/env python3
"""面包屑 v3：只在 primary_entry 内部打点，定位死在哪一步。

物理写点：console 区 0xaec20800 起，每个标记 8 字节（4 字符 + 4 空格）
  DDG11  之后 record_mmu_state
  DDG12  之后 preserve_boot_args
  DDG13  之后 __pi_create_init_idmap
  DDG14  之后 init_kernel_el
  DDG15  之后 __cpu_setup（即进 __primary_switch 前）
"""
import re, sys

PHYS = 0xaec20800
path = "arch/arm64/kernel/head.S"
s = open(path).read()


def mark(off, tag):
    tag = (tag + "    ")[:8]
    w0 = int.from_bytes(tag[:4].encode(), "little")
    w1 = int.from_bytes(tag[4:].encode(), "little")
    return (
        "\t/* DALI mark %s */\n"
        "\tmovz\tw9, #0x%x, lsl #16\n"
        "\tmovk\tw9, #0x%x, lsl #0\n"
        "\tadd\tx9, x9, #0x%x\n"
        "\tmovz\tw10, #0x%x\n"
        "\tmovk\tw10, #0x%x, lsl #16\n"
        "\tstr\tw10, [x9]\n"
        "\tmovz\tw10, #0x%x\n"
        "\tmovk\tw10, #0x%x, lsl #16\n"
        "\tstr\tw10, [x9, #4]\n"
    ) % (
        tag.strip(),
        (PHYS >> 16) & 0xFFFF,
        PHYS & 0xFFFF,
        off,
        w0 & 0xFFFF,
        (w0 >> 16) & 0xFFFF,
        w1 & 0xFFFF,
        (w1 >> 16) & 0xFFFF,
    )


INSERTS = [
    (r"[ \t]*bl[ \t]+record_mmu_state\n", mark(0x00, "DDG11")),
    (r"[ \t]*bl[ \t]+preserve_boot_args\n", mark(0x08, "DDG12")),
    (r"[ \t]*bl[ \t]+__pi_create_init_idmap\n", mark(0x10, "DDG13")),
    (r"[ \t]*bl[ \t]+init_kernel_el[^\n]*\n[ \t]*mov[ \t]+x20,[ \t]*x0\n", mark(0x18, "DDG14")),
    (r"[ \t]*bl[ \t]+__cpu_setup[^\n]*\n", mark(0x20, "DDG15")),
]

for pat, blot in INSERTS:
    s, n = re.subn(pat, lambda m, b=blot: m.group(0) + b, s, count=1)
    if n != 1:
        sys.exit("anchor not found: %s" % pat)

open(path, "w").write(s)
print("marks3 ok: %d inserts at 0x%x" % (len(INSERTS), PHYS))
