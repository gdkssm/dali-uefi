#!/usr/bin/env python3
"""p244：三落点探针 + 7 槽运行期事实。

修正历史 bug：之前用「插入后再按旧索引切片」的方式，插入改变长度后索引错位，
连续炸了三次。现在改成一次性构建替换串，按行插入，从不复用插入前的索引。

落点：
  ENM  0xaec11000  __primary_switch 里 `bl __enable_mmu` 之后
  ABM  0xaec31000  `bl __pi_early_map_kernel` 之后
  MSW  0xaec51000  __primary_switched 入口
  7 个 PYD 槽沿用 0xaec01000 + slot*0x20000（slot 1..7）

每条探针写 8 字节 [magic4][cntpct_el0 低 32 位]。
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
    v = 0xaec00000 + off
    out = ['\tmovz\tx12, #0x%x\n' % (v & 0xffff)]
    for sh in (16, 32, 48):
        h = (v >> sh) & 0xffff
        if h:
            out.append('\tmovk\tx12, #0x%x, lsl #%d\n' % (h, sh))
    return ''.join(out)


def probe(tag, off):
    magic = int.from_bytes(('P' + tag).encode(), 'little')
    out = ['\t/* DALI PAYLOAD %s */\n' % tag]
    out.append('\tmrs\tx9, cntpct_el0\n')
    out.append(addr(off))
    out.append('\tmovz\tw11, #0x%x\n' % (magic & 0xffff))
    out.append('\tmovk\tw11, #0x%x, lsl #16\n' % (magic >> 16))
    out.append('\tstr\tw11, [x12]\n')
    out.append('\tstr\tw9, [x12, #4]\n')
    return ''.join(out)


def slots_code():
    out = ['\t/* DALI PAYLOAD SLOTS */\n']
    for magic, reg, slot in SLOTS:
        m = int.from_bytes(magic.encode(), 'little')
        out.append(READ[reg])
        out.append(addr(0x1000 + slot * 0x20000))
        out.append('\tmovz\tw11, #0x%x\n' % (m & 0xffff))
        out.append('\tmovk\tw11, #0x%x, lsl #16\n' % (m >> 16))
        out.append('\tstr\tw11, [x12]\n')
        out.append('\tstr\tw9, [x12, #4]\n')
    return ''.join(out)


def insert_after(lines, anchor_pred, payload, label):
    """在第一个满足 anchor_pred 的行后插入 payload；返回新行列表。"""
    for i, ln in enumerate(lines):
        if anchor_pred(ln):
            return lines[:i + 1] + [payload] + lines[i + 1:]
    sys.exit('anchor not found: %s' % label)


def main():
    p = 'arch/arm64/kernel/head.S'
    lines = open(p).read().split('\n')
    if any('DALI PAYLOAD' in ln for ln in lines):
        print('already patched: %s' % p)
        return

    # 限定在 __primary_switch 段内插入 ENM / ABM
    try:
        fs = next(i for i, ln in enumerate(lines) if 'SYM_FUNC_START_LOCAL(__primary_switch)' in ln)
        fe = next(i for i, ln in enumerate(lines) if 'SYM_FUNC_END(__primary_switch)' in ln)
    except StopIteration:
        sys.exit('anchor not found: __primary_switch bounds')

    seg = lines[fs:fe]
    def is_bl(ln, target):
        f = ln.split('//')[0].split()
        return len(f) >= 2 and f[0] == 'bl' and f[1] == target

    hits_e = [i for i, ln in enumerate(seg) if is_bl(ln, '__enable_mmu')]
    hits_m = [i for i, ln in enumerate(seg) if is_bl(ln, '__pi_early_map_kernel')]
    if len(hits_e) != 1:
        sys.exit('anchor ambiguous: bl __enable_mmu (%d)' % len(hits_e))
    if len(hits_m) != 1:
        sys.exit('anchor ambiguous: bl __pi_early_map_kernel (%d)' % len(hits_m))

    enm, abm = probe('ENM', 0x11000), probe('ABM', 0x31000)
    slots = slots_code()
    # 从后往前插，前面的行号不受影响
    plan = sorted([(hits_e[0], enm + slots), (hits_m[0], abm)], reverse=True)
    for idx, code in plan:
        seg = seg[:idx + 1] + code.split('\n')[:-1] + seg[idx + 1:]
    lines = lines[:fs] + seg + lines[fe:]

    # __primary_switched 入口（此时不再有任何旧索引复用）
    lines = insert_after(
        lines,
        lambda ln: '__primary_switched)' in ln and 'START' in ln,
        probe('MSW', 0x51000).rstrip('\n'),
        '__primary_switched',
    )

    # __primary_switched 内部四组探针
    for tag, off, pred in [
        ('ICT', 0x71000, lambda ln: ln.strip().startswith('init_cpu_task ')),
        ('VBR', 0x91000, lambda ln: ln.strip().startswith('msr\tvbar_el1')),
        ('KOV', 0xb1000, lambda ln: 'kimage_voffset, x5' in ln),
        ('BCM', 0xd1000, lambda ln: 'bl\tset_cpu_boot_mode_flag' in ln),
        ('FIN', 0xf1000, lambda ln: 'bl\tfinalise_el2' in ln),
    ]:
        lines = insert_after(lines, pred, probe(tag, off).rstrip('\n'), tag)

    open(p, 'w').write('\n'.join(lines))
    print('patched: %s PAYLOAD(%d slots)+3 probes' % (p, len(SLOTS)))


if __name__ == '__main__':
    main()
