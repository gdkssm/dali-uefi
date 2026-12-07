#!/usr/bin/env python3
"""p233 对照：把 __enable_mmu 末尾的 set_sctlr_el1 换成 M=0 版本。

目的：区分"死在 msr sctlr_el1 / isb / ic iallu 本身"还是"死在 MMU 打开后的取指（idmap 问题）"。

  S25 = 宏五条指令全部执行完、仍未开 MMU  → MMU 一开取指就是死点（idmap）
  没有 S25                              → msr/isb/ic iallu 本身出事

M 位保持 0 时地址仍是物理地址，所以打点继续有效。
"""
import sys

HEAD = 'arch/arm64/kernel/head.S'

ORIG = '\tset_sctlr_el1\tx0\n'
NEW = ('\tbic\tx0, x0, #1\n'
       '\tmsr\tsctlr_el1, x0\n'
       '\tisb\n'
       '\tic\tiallu\n'
       '\tdsb\tnsh\n'
       '\tisb\n')

BODY = '''\t/* DALI STEPMARK %d */
\tmovz\tx9, #0x1000
\tmovk\tx9, #0xaec0, lsl #16
\tmovz\tw11, #0x4c41
\tmovk\tw11, #0x5344, lsl #16
\tmov\tw13, #%d
\tmov\tx12, #15
%d:\tstr\tw11, [x9]
\tstr\tw13, [x9, #4]
\tadd\tx9, x9, #0x20000
\tsubs\tx12, x12, #1
\tb.ne\t%db
'''


def asm(step):
    return BODY % (step, step, 870 + step, 870 + step)


def main():
    s = open(HEAD).read()
    if 'DALI STEPMARK 25' in s:
        print('skip: already patched')
        return
    if s.count(ORIG) != 1:
        sys.exit('anchor not found/ambiguous: set_sctlr_el1 x0 (%d)' % s.count(ORIG))
    s = s.replace(ORIG, NEW + asm(25))

    # S26：__enable_mmu 返回之后（此时仍是 M=0，物理地址打点有效）。只在 __primary_switch 体内替换
    a = '\tbl\t__enable_mmu\n'
    f0 = s.find('SYM_FUNC_START_LOCAL(__primary_switch)')
    f1 = s.find('SYM_FUNC_END(__primary_switch)')
    if f0 < 0 or f1 < f0:
        sys.exit('anchor not found: __primary_switch')
    body = s[f0:f1]
    if body.count(a) != 1:
        sys.exit('anchor not found/ambiguous in __primary_switch: bl __enable_mmu (%d)' % body.count(a))
    body = body.replace(a, a + asm(26))
    s = s[:f0] + body + s[f1:]

    open(HEAD, 'w').write(s)
    print('patched: __enable_mmu M=0 + S25/S26')


if __name__ == '__main__':
    main()
