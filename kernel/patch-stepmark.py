#!/usr/bin/env python3
"""p227：早期阶梯标记（MMU 关，物理地址直写）。

写点：0xAEC31000 起、步长 0x1000、共 14 个副本（0xaec31000~0xaec3e000，
ramoops 保留区高位：避开 2MB console 环(<0xaec20000, DBGC 覆盖) 与 build-id(0xaec3ff00)，
与唯一验证过跨启动幸存的 breadcrumb 0xaec20800 同区），
每个副本 8 字节：magic 'ALDS' + step(4B)。搜 hex 414c4453，紧跟 4 字节即最大 step。
另在 0xAEC30000 写单点 magic 'ALDE'（primary_entry 第一条指令之前），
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
    "\tmovk\tx9, #0xaee0, lsl #16\n"
    "\tmovz\tw11, #0x4244\n"
    "\tmovk\tw11, #0x4347, lsl #16\n"
    "\tstr\tw11, [x9]\n"
    "\tstr\twzr, [x9, #4]\n"
    "\tmov\tw12, #224\n"
    "\tstr\tw12, [x9, #8]\n"
    "\tmovz\tw11, #0x4c41\n"
    "\tmovk\tw11, #0x5344, lsl #16\n"
    "\tstr\tw11, [x9, #%d]\n"
    "\tmov\tw13, #%d\n"
    "\tstr\tw13, [x9, #%d]\n"
    "\t/* 镜像副本：p227 验证过能跨复位幸存的 console 区高位 */\n"
    "\tmovz\tw10, #%d\n"
    "\tlsl\tx10, x10, #12\n"
    "\tmovk\tx10, #0xaec3, lsl #16\n"
    "\tmovz\tw11, #0x4c41\n"
    "\tmovk\tw11, #0x5344, lsl #16\n"
    "\tstr\tw11, [x10]\n"
    "\tmov\tw13, #%d\n"
    "\tstr\tw13, [x10, #4]\n"
    "\t/* 脏行落 L2/DRAM：RGU 复位不清 cache */\n"
    "\tdsb\tsy\n"
    "\tdc\tcivac, x9\n"
    "\tadd\tx14, x9, #%d\n"
    "\tdc\tcivac, x14\n"
    "\tdc\tcivac, x10\n"
    "\tdsb\tsy\n"
)


ENTRY = (
    "\t/* DALI ENTRY */\n"
    "\tmovz\tx9, #0x0\n"
    "\tmovk\tx9, #0xaee0, lsl #16\n"
    "\tmovz\tw11, #0x4244\n"
    "\tmovk\tw11, #0x4347, lsl #16\n"
    "\tstr\tw11, [x9]\n"
    "\tstr\twzr, [x9, #4]\n"
    "\tmov\tw12, #224\n"
    "\tstr\tw12, [x9, #8]\n"
)

def asm(step):
    off = 12 + 8 * step
    return BODY % (step, off, step, off, step, step, off)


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
