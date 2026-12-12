#!/usr/bin/env python3
"""p241：散点打标（MMU 关，物理地址直写）——判定"某段 DRAM 里到底有没有执行到"。

为什么不用 0xaec3xxxx：那一带不论 B 槽写没写，A 槽自己的 ramoops/console 都会动它，
单次读区分不了本次／上次／残留。散点法把问题换成：跨启动后随机物理页里是否
出现不可能自然出现的值。存活 = 被执行到过。

Q1 在 primary_entry（.idmap.text，整段必须 ≤4KB 且不能有分支），所以只放
14 条指令的小循环。页地址表在 .init.data，表项是绝对物理地址；循环里用
`ldr x15, [x17], #8` 取下一项。

**表物理地址**：循环用 x28(KIMAGE) + 表偏移。表偏移必须由脚本算好写死 ——
内联汇编里写 `#(DALI_SCATTER_PAGES - 0x80000000) & 0xffff` 这类表达式，clang 会报
"immediate must be an integer in range [0, 65535]"（p241 第一次构建的死因）。
所以这里先把 Q1 插成占位符，由 patch-scatter.sh 在构建后解析 head.o 里
DALI_SCATTER_PAGES 的地址、回填成字面量、再重新汇编。

调用顺序见 .github/scripts/patch-scatter.sh。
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

Q1_TMPL = (
    "\t/* DALI SCATTER Q1 */\n"
    "\tmovz\tx17, #%d\n"
    "\tmovk\tx17, #%d, lsl #16\n"
    "\tadd\tx17, x28, x17\n"       # x28 = KIMAGE 物理基址
    "\tmov\tx16, #%d\n"            # 页数
    "\tmovz\tw11, #0x4c41\n"       # 'AL'
    "\tmovk\tw11, #0x4353, lsl #16\n"  # 'SC' -> 0x43534C41 "ALSC"
    "\tmov\tw13, #0\n"             # 页序号
    "1:\tldr\tx15, [x17], #8\n"
    "\tstr\tw11, [x15, #0x1000]\n"
    "\tstr\tw13, [x15, #0x1004]\n"
    "\tadd\tw13, w13, #1\n"
    "\tsubs\tx16, x16, #1\n"
    "\tb.ne\t1b\n"
) % (0, 0, len(PAGES))

Q2_TMPL = ["\t/* DALI SCATTER Q2 */\n"]
for _i, _pa in enumerate(PAGES):
    Q2_TMPL.append(
        "\tmovz\tx15, #%d\n"
        "\tmovk\tx15, #%d, lsl #16\n"
        "\tmovz\tw11, #0x4c41\n"
        "\tmovk\tw11, #0x4353, lsl #16\n"
        "\tmov\tw13, #%d\n"
        "\tmov\tw14, #%d\n"
        "\tstr\tw11, [x15, #0x1000]\n"
        "\tstr\tw13, [x15, #0x1004]\n"
        "\tstr\tw14, [x15, #0x1008]\n"
        % (_pa & 0xFFFF, (_pa >> 16) & 0xFFFF, _i, _i ^ 0x5A5A))
Q2 = ''.join(Q2_TMPL)

TABLE = (
    "\n\t.pushsection .init.data, \"aw\"\n"
    "\t.align\t3\n"
    "\t.global\tDALI_SCATTER_PAGES\n"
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
    (r"SYM_CODE_START\(primary_entry\)\n", Q1_TMPL),
])
_s = open('arch/arm64/kernel/head.S').read()
open('arch/arm64/kernel/head.S', 'w').write(_s + TABLE)

patch('arch/arm64/mm/proc.S', [
    (r"^[ \t]*mov_q[ \t]+x0, INIT_SCTLR_EL1_MMU_ON\n", Q2),
])
