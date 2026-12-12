#!/usr/bin/env python3
"""p230：把 stepmark 打到 __cpu_setup 内部，逐条指令边界定位。

现有 S5(__cpu_setup 入口) / S6(INIT_SCTLR 前) 只框住整个函数。
本脚本按真实 linux-7.3 proc.S 的指令边界再加 S11..S18：

  S11 dsb nsh 之后（tlbi 完成）
  S12 msr cpacr_el1, xzr 之后
  S13 msr mdscr_el1, x1 之后          ← 最可疑
  S14 reset_amuserenr_el0 之后
  S15 tcr_clear_errata_bits 之后
  S16 msr mair_el1 之前
  S17 msr tcr_el1 之后
  S18 .Lskip_indirection 之后（覆盖 PIE / TCR2 分支）

写点与 patch-stepmark.py 一致：0x8BC20000 起、步长 0x20000、15 份，"ALDS"+step。
只用 x9/x11/x12/x13（该函数内均为 scratch，x15/x16/x17 = tcr2/tcr/mair 不动）。
"""
import sys

PROC = 'arch/arm64/mm/proc.S'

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


def asm(step):
    off = 12 + 8 * step
    return BODY % (step, off, step, off, step, step, off)


# (anchor 文本, step, 'after'|'before')
ANCHORS = [
    ("\tdsb\tnsh\n", 11, "after"),
    ("\tmsr\tcpacr_el1, xzr\t\t\t// Reset cpacr_el1\n", 12, "after"),
    ("\tmsr\tmdscr_el1, x1\t\t\t// access to the DCC from EL0\n", 13, "after"),
    ("\treset_amuserenr_el0 x1\t\t\t// Disable AMU access from EL0\n", 14, "after"),
    ("\ttcr_clear_errata_bits tcr, x9, x5\n", 15, "after"),
    ("\tmsr\tmair_el1, mair\n", 16, "before"),
    ("\tmsr\ttcr_el1, tcr\n", 17, "after"),
    (".Lskip_indirection:\n", 18, "after"),
]


def main():
    s = open(PROC).read()
    if 'DALI STEPMARK 11' in s:
        print('already patched')
        return
    head = 'SYM_FUNC_START(__cpu_setup)\n'
    f0 = s.find(head)
    f1 = s.find('SYM_FUNC_END(__cpu_setup)')
    if f0 < 0 or f1 < 0 or f1 < f0:
        sys.exit('anchor not found: __cpu_setup body')
    body = s[f0:f1]
    for text, step, mode in ANCHORS:
        i = body.find(text)
        if i < 0:
            sys.exit('anchor not found in __cpu_setup: %r' % text)
        if mode == 'after':
            i += len(text)
        body = body[:i] + asm(step) + body[i:]
    s = s[:f0] + body + s[f1:]
    open(PROC, 'w').write(s)
    print('patched: __cpu_setup S' + '/S'.join(str(x[1]) for x in ANCHORS))


if __name__ == '__main__':
    main()
