#!/usr/bin/env python3
"""p235：在 __primary_switch 的 `bl __enable_mmu` 之后（M=0，MMU 关）把运行期事实按“槽”写出。

p234 教训：payload 一个 32 字节块放在 0xaec01100 被 console 文本完全覆盖，只有
ALDS+step 这 8 字节能活下来。所以这里每个值单独占一个槽的开头 8 字节：
  [magic w11][value low32]  —— 结构跟 ALDS 打点一样，已实测能存活。

槽位（基址 0xaec00000，步长 0x20000）：
  槽 1..7，S26 已从 patch-mmoff 移除（否则会把 payload 覆盖成 ALDS）
  slot1  'PYD0' 运行时 PA（adr x9,. / MMU 关 ⇒ 物理地址）
  slot2  'PYD1' TTBR0_EL1 低 32 位（idmap pgd 的物理基址 + ASID 位）
  slot3  'PYD2' TTBR1_EL1 低 32 位（应为 reserved_pg_dir）
  slot4  'PYD3' TCR_EL1 低 32 位（T0SZ/TG0/T1SZ/TG1 参数）
  slot5  'PYD4' SCTLR_EL1 低 32 位（bit0=M，写 M=1 到底有没有生效）
  slot6  'PYD5' x0 低 32 位（__enable_mmu 传入/残留的 sctlr 参数）
  slot7  'PYD6' ID_AA64MMFR0_EL1 低 32 位（粒度支持）
"""
import sys

SLOTS = [
    ('PYD0', 'PA', 1),
    ('PYD1', 'TTBR0', 2),
    ('PYD2', 'TTBR1', 3),
    ('PYD3', 'TCR', 4),
    ('PYD4', 'SCTLR', 5),
    ('PYD5', 'X0', 6),
    ('PYD6', 'MMFR0', 7),
]

READ = {
    'PA': '\tadr\tx9, .\n',
    'TTBR0': '\tmrs\tx9, ttbr0_el1\n',
    'TTBR1': '\tmrs\tx9, ttbr1_el1\n',
    'TCR': '\tmrs\tx9, tcr_el1\n',
    'SCTLR': '\tmrs\tx9, sctlr_el1\n',
    'X0': '\tmov\tx9, x0\n',
    'MMFR0': '\tmrs\tx9, id_aa64mmfr0_el1\n',
}


def addr(off):
    """0xaec00000+off → movz/movk x12（每条 movz/movk 立即数必须 <= 0xffff）。"""
    v = 0xaec00000 + off
    out = ['\tmovz\tx12, #0x%x\n' % (v & 0xffff)]
    for sh in (16, 32, 48):
        h = (v >> sh) & 0xffff
        if h:
            out.append('\tmovk\tx12, #0x%x, lsl #%d\n' % (h, sh))
    return ''.join(out)


def probe(tag, off):
    """单点探针：写 8 字节 [magic][epoch]。tag 3 字符，结果 magic 为 'P'+tag。"""
    m = ('P' + tag).encode()
    w = int.from_bytes(m, 'little')
    lo, hi = w & 0xffff, (w >> 16) & 0xffff
    out = ['\t/* DALI PAYLOAD %s */\n' % tag]
    out.append('\tmrs\tx9, cntpct_el0\n')
    out.append(addr(off))
    out.append('\tmovz\tw11, #0x%x\n' % lo)
    if hi:
        out.append('\tmovk\tw11, #0x%x, lsl #16\n' % hi)
    out.append('\tstr\tw11, [x12]\n')
    out.append('\tstr\tw9, [x12, #4]\n')
    return ''.join(out)


def emit():
    out = probe('ENM', 0x3000)   # B: __enable_mmu 返回
    out += probe('ABM', 0x5000)  # C: __pi_early_map_kernel 返回
    for magic, reg, slot in SLOTS:
        w = int.from_bytes(magic.encode(), 'little')
        lo, hi = w & 0xffff, (w >> 16) & 0xffff
        out.append(READ[reg])
        out.append(addr(0x1000 + slot * 0x20000))
        out.append('\tmovz\tw11, #0x%x\n' % lo)
        if hi:
            out.append('\tmovk\tw11, #0x%x, lsl #16\n' % hi)
        out.append('\tstr\tw11, [x12]\n')
        out.append('\tstr\tw9, [x12, #4]\n')
    return ''.join(out)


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
        sys.exit('anchor ambiguous in __primary_switch (%d)' % body.count(a))
    body = body.replace(a, a + emit(), 1)

    # __primary_switched 入口探针
    g0 = s.find('SYM_CODE_START(__primary_switched)')
    if g0 < 0:
        sys.exit('anchor not found: __primary_switched')
    nl = s.find('\n', g0) + 1
    ms = probe('MSW', 0x7000)
    s = s[:nl] + ms + s[nl:]
    if f1 > nl:
        f1 += len(ms)
    s = s[:f0] + body + s[f1:]
    open(p, 'w').write(s)
    print('patched: %s PAYLOAD(%d slots)+3 probes' % (p, len(SLOTS)))


if __name__ == '__main__':
    main()
