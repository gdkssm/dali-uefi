#!/usr/bin/env python3
"""p241：散点打标（MMU 关，物理地址直写）——判定"某段 DRAM 里到底有没有执行到"。

为什么不用 0xaec3xxxx：那一带不论 B 槽写没写，A 槽自己的 ramoops/console 都会动它，
单次读区分不了本次／上次／残留。散点法把问题换成：跨启动后随机物理页里是否
出现不可能自然出现的值。存活 = 被执行到过。

**Q1 的体积约束**（p240 的失败点）：
  primary_entry 在 .idmap.text，整段必须 ≤4KB 且不能有分支（除自身小循环）。
  p240 按页展开 24 组 movz/movk/str（+Q2 24 组）→
  ld.lld: error: ID map text too big or misaligned ×5 → vmlinux 链接失败。
  改法：idmap 段里只留一个 24 次小循环，页地址表放 .init.data（普通段），
  循环里用 `ldr x15, [x17], #8` 取下一页 —— 表项直接写绝对物理地址，
  不依赖 KIMAGE 换算。

写点：每页偏移 0x1000 处：magic 'ALSC' + 页序号 i + (i^0x5A5A)，共 12 字节
（24 页 = 288 字节）。只在 idmap 段用 x11/x13/x15/x16/x17，
proc.S 侧用 x11/x13/x14/x15，都不碰 x0/x1/x19..x21。

步骤：
  Q1 primary_entry 入口（MMU 关，物理直写）
  Q2 __cpu_setup 尾部（TCR/MAIR 已编程，开关 MMU 之前）
"""
import re
import sys

PAGES = [
    0x90000000, 0x91234000, 0x92468000, 0x938AB000,
    0x94CDE000, 0x96212000, 0x97566000, 0x989A9000,
    0x9A012000, 0x9B2B6000, 0x9C5AA000, 0x9D8FD000,
    0x9EC10000, 0x9FF43000, 0xA0017000, 0xA11A8000,
    0xA24EC000, 0xA3750000, 0xA4A73000, 0xA5D16000,
    0xB0100000, 0xB13F4000, 0xB2848000, 0xB3C6C000,
]

# Q1：唯一一处进 idmap 段的代码，约 24 条指令。
Q1 = (
    "\t/* DALI SCATTER Q1 */\n"
    "\tmovz\tx17, #(DALI_SCATTER_PAGES - 0x80000000) & 0xffff\n"
    "\tmovk\tx17, #((DALI_SCATTER_PAGES - 0x80000000) >> 16) & 0xffff, lsl #16\n"
    "\tadd\tx17, x28, x17\n"   # x28 = KIMAGE 物理基址
    "\tmov\tx16, #%d\n"
    "\tmovz\tw11, #0x4c41\n"
    "\tmovk\tw11, #0x4353, lsl #16\n"
    "\tmov\tw13, #0\n"                 # 页序号，从 0 递增
    "1:\tldr\tx15, [x17], #8\n"
    "\tstr\tw11, [x15, #0x1000]\n"
    "\tstr\tw13, [x15, #0x1004]\n"
    "\tadd\tw13, w13, #1\n"
    "\tsubs\tx16, x16, #1\n"
    "\tb.ne\t1b\n"
) % len(PAGES)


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


def asm_q2():
    return "\t/* DALI SCATTER Q2 */\n" + ''.join(
        page_block(i, pa) for i, pa in enumerate(PAGES))


TABLE = (
    "\n\t.pushsection .init.data, \"aw\"\n"
    "\t.align\t3\n"
    "DALI_SCATTER_PAGES:\n"
    + ''.join("\t.quad\t%#x\n" % pa for pa in PAGES)
    + "\t.popsection\n"
)


def patch(path, anchors):
    s = open(path).read()
    if 'DALI SCATTER' in s:
        print('%s already patched' % path)
        return
    for pat, body in anchors:
        m = re.search(pat, s, re.M)
        if not m:
            sys.exit('anchor not found in %s: %s' % (path, pat))
        s = s[: m.end()] + body + s[m.end():]
    open(path, 'w').write(s)
    print('%s patched' % path)


patch('arch/arm64/kernel/head.S', [
    (r"SYM_CODE_START\(primary_entry\)\n", Q1),
])
s = open('arch/arm64/kernel/head.S').read()
open('arch/arm64/kernel/head.S', 'w').write(s + TABLE)

patch('arch/arm64/mm/proc.S', [
    (r"^[ \t]*mov_q[ \t]+x0, INIT_SCTLR_EL1_MMU_ON\n", asm_q2()),
])
