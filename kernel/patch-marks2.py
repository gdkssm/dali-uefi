#!/usr/bin/env python3
"""最小面包屑 v2：只改 head.S，只在 MMU 开启前写物理地址，不碰页表/pi 映射。

写点：console 区尾部 0xaec20800 起，每 8 字节一个标记。
  DDG01  primary_entry       内核入口已执行
  DDG02  __primary_switch    MMU 开之前的分支已进入
  DDG03  __enable_mmu 前     (adrp reserved_pg_dir / bl __enable_mmu)
  DDG0NG __no_granule_support 粒度/VA 不支持（CPU_STUCK）
"""
import sys

PHYS = 0xaec20800


def mark(off, tag):
    b = (tag.encode() + b"\0" * 8)[:8]
    w0 = int.from_bytes(b[0:4], "little")
    w1 = int.from_bytes(b[4:8], "little")
    base_hi = PHYS >> 16
    base_lo = PHYS & 0xffff
    return (
        "\t/* DALI mark %s */\n"
        "\tmovz\tw9, #%d, lsl #16\n"
        "\tadd\tw9, w9, #0x%x\n"
        "\tmovz\tw10, #0x%x\n"
        "\tmovk\tw10, #0x%x, lsl #16\n"
        "\tstr\tw10, [x9]\n"
        "\tmovz\tw10, #0x%x\n"
        "\tmovk\tw10, #0x%x, lsl #16\n"
        "\tstr\tw10, [x9, #4]\n"
        "\tdc\tcivac, x9\n"
        % (tag, base_hi, base_lo + off, w0 & 0xffff, w0 >> 16, w1 & 0xffff, w1 >> 16)
    )


P = "arch/arm64/kernel/head.S"
s = open(P).read()
if "DALI mark DDG01" in s:
    print("already patched")
    sys.exit(0)

EDITS = [
    ("SYM_CODE_START(primary_entry)\n", mark(0x00, "DDG01"), "append"),
    ("SYM_FUNC_START_LOCAL(__primary_switch)\n", mark(0x08, "DDG02"), "append"),
    ("SYM_FUNC_START_LOCAL(__no_granule_support)\n", mark(0x18, "DDG0NG"), "append"),
    ("\tadrp\tx1, reserved_pg_dir\n\tadrp\tx2, __pi_init_idmap_pg_dir\n\tbl\t__enable_mmu\n",
     None, "before"),
]

for anchor, repl, mode in EDITS:
    n = s.count(anchor)
    if n != 1:
        sys.exit("FAILED: anchor %r hits %d" % (anchor.strip()[:40], n))
    if mode == "append":
        s = s.replace(anchor, anchor + repl, 1)
    else:
        s = s.replace(anchor, mark(0x10, "DDG03") + anchor, 1)

open(P, "w").write(s)
print("patched", P)
