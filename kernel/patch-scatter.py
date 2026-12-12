#!/usr/bin/env python3
"""p240：散点打标（MMU 关，物理地址直写）——判定"某段 DRAM 里到底有没有执行到"。

为什么不用 0xaec3xxxx：那一带不论 B 槽写没写，A 槽自己的 ramoops/console 都会动它，
单次读区分不了本次／上次／残留。散点法把问题换成：跨启动后随机物理页里是否
出现不可能自然出现的值。存活 = 被执行到过。

写点：每页在偏移 0x1000 处写 12 字节 magic 'ALSC'(0x43534C41) + i + (i^0x5A5A)。
页清单见 PAGES（24 页，覆盖 0x90000000~0xB3C6C000 之间互不相邻的地址）。
读写只用 x15/x11/x13，不动 x0/x1/x19..x21。

步骤：
  Q1 primary_entry 入口（MMU 关，物理直写）
  Q2 __cpu_setup 尾部（TCR/MAIR 已编程，开关 MMU 之前）
"""
import re
import sys

MAGIC = 0x43534C41  # 'ALSC'

PAGES = [
    0x90000000, 0x91234000, 0x92468000, 0x938AB000,
    0x94CDE000, 0x96212000, 0x97566000, 0x989A9000,
    0x9A012000, 0x9B2B6000, 0x9C5AA000, 0x9D8FD000,
    0x9EC10000, 0x9FF43000, 0xA0017000, 0xA11A8000,
    0xA24EC000, 0xA3750000, 0xA4A73000, 0xA5D16000,
    0xB0100000, 0xB13F4000, 0xB2848000, 0xB3C6C000,
]


def page_block(i, pa):
    return (
        "\tmovz\tx15, #%d\n"
        "\tmovk\tx15, #%d, lsl #16\n"
        "\tmovz\tw11, #0x4c41\n"
        "\tmovk\tw11, #0x4353, lsl #16\n"
        "\tmov\tw13, #%d\n"
        "\tmov\tw14, #%d\n"
        "\tstr\tw11, [x15, #0x1000]\n"
        "\tstr\tw13, [x15, #0x1004]\n"
        "\tstr\tw14, [x15, #0x1008]\n"
    ) % (pa & 0xFFFF, (pa >> 16) & 0xFFFF, i, i ^ 0x5A5A)


def asm(tag):
    return "\t/* DALI SCATTER %s */\n" % tag + ''.join(
        page_block(i, pa) for i, pa in enumerate(PAGES))


def patch(path, anchors):
    s = open(path).read()
    if 'DALI SCATTER' in s:
        print('%s already patched' % path)
        return
    for pat, tag in anchors:
        m = re.search(pat, s, re.M)
        if not m:
            sys.exit('anchor not found in %s: %s' % (path, pat))
        s = s[: m.end()] + asm(tag) + s[m.end():]
    open(path, 'w').write(s)
    print('%s patched: %s' % (path, '/'.join(t for _, t in anchors)))


patch('arch/arm64/kernel/head.S', [
    (r"SYM_CODE_START\(primary_entry\)\n", 'Q1'),
])

patch('arch/arm64/mm/proc.S', [
    (r"^[ \t]*mov_q[ \t]+x0, INIT_SCTLR_EL1_MMU_ON\n", 'Q2'),
])
