#!/usr/bin/env python3
"""p232：stepmark 打进 __enable_mmu（MMU 关之前的最后一段）。

p231 实测 ALDS 最大 step=4 → __cpu_setup 已经正常返回（S4 在 __primary_switch 入口，
而 bl __cpu_setup 在它之前），mdscr 假说作废。真实源码里 __primary_switch 第一条就是
bl __enable_mmu，所以死点落在 __enable_mmu 内部或 MMU 刚打开处。

写点同 patch-stepmark.py：0x8BC20000 起、步长 0x20000、15 份，"ALDS"+step。
⚠ 只能在 MMU 关时打点：MMU 一开，0x8bc2xxxx 是物理地址而非内核 VA，str 会 fault。
   所以最后一个点放在 set_sctlr_el1 之前（S24），再往后要看 marks4 的 idmap 通道。

  S20 __enable_mmu 入口
  S21 粒度检查通过（b.gt __no_granule_support 之后）
  S22 msr ttbr0_el1 之后
  S23 load_ttbr1 之后
  S24 set_sctlr_el1 之前（此点写过 = 死在 mrs/msr sctlr_el1 或紧随的 isb）
"""
import sys

HEAD = 'arch/arm64/kernel/head.S'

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


ANCHORS = [
    ("SYM_FUNC_START(__enable_mmu)\n", 20, "after"),
    ("\tb.gt    __no_granule_support\n", 21, "after"),
    ("\tmsr\tttbr0_el1, x2\t\t\t// load TTBR0\n", 22, "after"),
    ("\tload_ttbr1 x1, x1, x3\n", 23, "after"),
    ("\tset_sctlr_el1\tx0\n", 24, "before"),
    ("\tset_sctlr_el1\tx0\n", 25, "after"),
]


def main():
    s = open(HEAD).read()
    if 'DALI STEPMARK 20' in s:
        print('already patched')
        return
    head = 'SYM_FUNC_START(__enable_mmu)\n'
    f0 = s.find(head)
    if f0 < 0:
        sys.exit('anchor not found: __enable_mmu')
    end = s.find('\nSYM_FUNC_END(__enable_mmu)', f0)
    if end < 0:
        sys.exit('anchor not found: __enable_mmu end')
    body = s[f0:end]
    for text, step, mode in ANCHORS:
        i = body.find(text)
        if i < 0:
            sys.exit('anchor not found in __enable_mmu: %r' % text)
        if mode == 'after':
            i += len(text)
        body = body[:i] + asm(step) + body[i:]
    s = s[:f0] + body + s[end:]
    open(HEAD, 'w').write(s)
    print('patched: __enable_mmu S' + '/S'.join(str(a[1]) for a in ANCHORS))


if __name__ == '__main__':
    main()
