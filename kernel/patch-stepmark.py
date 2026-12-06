#!/usr/bin/env python3
"""p226：在 primary_entry 更早阶段插阶梯标记（MMU 关，物理地址直写）。

写点：0xAEC01000 起、步长 0x20000、共 15 个副本（覆盖 console 环 2MB 的大部分），
每个副本 4 字节：magic 'DALS' | step，读到任意副本即可判定走到第几步。

步骤：
  S1 primary_entry 入口（早于 record_mmu_state）
  S2 __pi_create_init_idmap 之后
  S3 init_kernel_el 之后
  （S4 由 patch-marks4.py 在 __primary_switch 入口写）
寄存器：只用 x9/x11/x12/x13，不动 x0/x19..x21。
"""
import re
import sys

HEAD = 'arch/arm64/kernel/head.S'
s = open(HEAD).read()

if 'DALI STEPMARK' in s:
    print('already patched')
    sys.exit(0)

def asm(step):
    lbl = '%d' % (770 + step)
    return (
        "\t/* DALI STEPMARK %d */\n"
        "\tmovz\tx9, #0x1000\n"
        "\tmovk\tx9, #0xaec0, lsl #16\n"
        "\tmovz\tw11, #0x4c41\n"
        "\tmovk\tw11, #0x5344, lsl #16\n"
        "\tmov\tw13, #%d\n"
        "\tmov\tx12, #15\n"
        "%s:\tstr\tw11, [x9]\n"
        "\tstr\tw13, [x9, #4]\n"
        "\tadd\tx9, x9, #0x20000\n"
        "\tsubs\tx12, x12, #1\n"
        "\tb.ne\t%sb\n" % (step, step, lbl, lbl)
    )

anchors = [
    (r"SYM_CODE_START\(primary_entry\)\n", 1),
    (r"^[ \t]*bl[ \t]+__pi_create_init_idmap\n", 2),
    (r"^[ \t]*bl[ \t]+init_kernel_el[^\n]*\n", 3),
]

for pat, step in anchors:
    m = re.search(pat, s, re.M)
    if not m:
        sys.exit('anchor not found: %s' % pat)
    s = s[: m.end()] + asm(step) + s[m.end():]

open(HEAD, 'w').write(s)
print('stepmark patched: S1/S2/S3')
