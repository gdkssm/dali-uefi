#!/usr/bin/env python3
"""p227：早期阶梯标记（MMU 关，物理地址直写）。

写点：0x8BC20000 起、步长 0x20000、共 15 个副本（0x8bc20000~0x8bdc0000，
在 console 区 0xaec00000 之外、且已用 DEADBEEF 验证跨重启保留），
每个副本 8 字节：magic 'ALDS' + step(4B)。搜 hex 414c4453，紧跟 4 字节即最大 step。
另在 0x8BC00000 写单点 magic 'ALDE'（primary_entry 第一条指令之前），
只证明"跳进 primary_entry 了"，不会被任何阶梯副本覆盖。

步骤：
  S1 primary_entry 入口（早于 record_mmu_state）
  S2 __pi_create_init_idmap 之后
  S3 init_kernel_el 之后
  S4 __primary_switch 入口（第一条指令，早于 marks4 阶梯）
  S5 __cpu_setup 入口
  S6 __cpu_setup 尾部（mov_q INIT_SCTLR_EL1_MMU_ON 之前，即 TCR/MAIR 编程之后）
寄存器：只用 x9/x11/x12/x13，不动 x0/x19..x21（proc.S 里 x0 是返回值）。
"""
import re
import sys

BODY = (
    "\t/* DALI STEPMARK %d */\n"
    "\tmovz\tx9, #0x0\n"
    "\tmovk\tx9, #0x8bc2, lsl #16\n"
    "\tmovz\tw11, #0x4c41\n"
    "\tmovk\tw11, #0x5344, lsl #16\n"
    "\tmov\tw13, #%d\n"
    "\tmov\tx12, #15\n"
    "%d:\tstr\tw11, [x9]\n"
    "\tstr\tw13, [x9, #4]\n"
    "\tadd\tx9, x9, #0x20000\n"
    "\tsubs\tx12, x12, #1\n"
    "\tb.ne\t%db\n"
)


ENTRY = (
    "\t/* DALI ENTRY */\n"
    "\tmovz\tx9, #0x0\n"
    "\tmovk\tx9, #0x8bc0, lsl #16\n"
    "\tmovz\tw11, #0x4c41\n"
    "\tmovk\tw11, #0x4544, lsl #16\n"
    "\tstr\tw11, [x9]\n"
)

def asm(step):
    return BODY % (step, step, 770 + step, 770 + step)


def patch(path, anchors):
    s = open(path).read()
    if 'DALI STEPMARK' in s:
        print('%s already patched' % path)
        return
    for pat, step in anchors:
        m = re.search(pat, s, re.M)
        if not m:
            sys.exit('anchor not found in %s: %s' % (path, pat))
        s = s[: m.end()] + (ENTRY + asm(step) if step == 1 else asm(step)) + s[m.end():]
    open(path, 'w').write(s)
    print('%s patched: %s' % (path, '/'.join('S%d' % x for _, x in anchors)))


patch('arch/arm64/kernel/head.S', [
    (r"SYM_CODE_START\(primary_entry\)\n", 1),
    (r"^[ \t]*bl[ \t]+__pi_create_init_idmap\n", 2),
    (r"^[ \t]*bl[ \t]+init_kernel_el[^\n]*\n", 3),
    (r"SYM_FUNC_START_LOCAL\(__primary_switch\)\n", 4),
])

patch('arch/arm64/mm/proc.S', [
    (r"SYM_FUNC_START\(__cpu_setup\)\n", 5),
    (r"^[ \t]*mov_q[ \t]+x0, INIT_SCTLR_EL1_MMU_ON\n", 6),
])
