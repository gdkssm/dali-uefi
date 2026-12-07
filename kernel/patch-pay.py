#!/usr/bin/env python3
"""p234：在 __enable_mmu 返回后（M=0，MMU 仍关）把运行期事实写成一份 payload。

写点固定 0xaec01000（slot 0），8 个 8 字节槽：
  +0  magic "PAYD"
  +8  本块代码的运行期 PA（adr 得到，MMU 关时 adr 就是物理地址）
  +16 TTBR0_EL1
  +24 TTBR1_EL1
  +32 TCR_EL1
  +40 SCTLR_EL1
  +48 ID_AA64MMFR0_EL1

用途：判断运行期 PA 与内核 idmap 假定的物理基址是否一致（MMU 开瞬间取指 fault 的最常见成因）。
"""
import sys

PAY = '''\t/* DALI PAYLOAD */
\tadr\tx9, .
\tmovz\tw11, #0x4150
\tmovk\tw11, #0x4459, lsl #16
\tmovz\tx12, #0x1100
\tmovk\tx12, #0xaec0, lsl #16
\tstr\tw11, [x12]
\tstr\tx9, [x12, #8]
\tmrs\tx9, ttbr0_el1
\tstr\tx9, [x12, #16]
\tmrs\tx9, ttbr1_el1
\tstr\tx9, [x12, #24]
\tmrs\tx9, tcr_el1
\tstr\tx9, [x12, #32]
\tmrs\tx9, sctlr_el1
\tstr\tx9, [x12, #40]
\tmrs\tx9, id_aa64mmfr0_el1
\tstr\tx9, [x12, #48]
'''


def main():
    p = 'arch/arm64/kernel/head.S'
    s = open(p).read()
    if 'DALI PAYLOAD' in s:
        print('already patched: %s' % p)
        return
    a = '\tbl\t__enable_mmu\n'
    f0 = s.find('SYM_FUNC_START_LOCAL(__primary_switch)')
    f1 = s.find('SYM_FUNC_END(__primary_switch)')
    if f0 < 0 or f1 < f0:
        sys.exit('anchor not found: __primary_switch')
    body = s[f0:f1]
    if body.count(a) != 1:
        sys.exit('anchor not found/ambiguous in __primary_switch: bl __enable_mmu (%d)' % body.count(a))
    # 插在 S26 打点之后：紧跟 `bl __enable_mmu` 后第一处即 S26 的注释块，直接追加在函数体开头之后更稳
    body = body.replace(a, a + PAY, 1)
    s = s[:f0] + body + s[f1:]
    open(p, 'w').write(s)
    print('patched: %s PAYLOAD' % p)


if __name__ == '__main__':
    main()
