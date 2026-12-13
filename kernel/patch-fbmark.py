#!/usr/bin/env python3
"""p232-fb：早期阶梯标记 → 直接画在屏幕上（MMU 关，物理地址直写帧缓冲）。
独立脚本：不受 patches=on 的 p 系列补丁集影响，单独用 fbmark=on 打开。

为什么换通道：0xAEE00000 写在 no-map 保留区，Android 侧 ioremap 全灭、
daliprobe 读不到，之前 6 步标记等于没打。

新通道：GOP 帧缓冲 0xFC990000（DT simple-framebuffer：1280x2772, stride 0x1400,
format a8r8g8b8）。MMU 关时物理地址直写即可，屏幕上肉眼可见。

每一步在 y=8..72 画一个 64x64 实心方块，x = 8 + step*72，颜色区分：
  S1 白 S2 红 S3 绿 S4 蓝 S5 黄 S6 品红
数几块就是走到第几步；一块都没有 = 连 primary_entry 都没进。

  S1 primary_entry 入口
  S2 __pi_create_init_idmap 之后
  S3 init_kernel_el 之后
  S4 __primary_switch 入口
  S5 __cpu_setup 入口
  S6 __cpu_setup 尾部（MMU 打开之前，最后一步）
寄存器：只用 x9/x11/x12/x13，不动 x0/x19..x21（proc.S 里 x0 是返回值）。
"""
import re
import sys

FB = 0xFC990000
STRIDE = 0x1400          # 1280 * 4
SIZE = 64                # 方块边长（像素）
ROW_ADV = STRIDE - SIZE * 4

# a8r8g8b8 字：0xAARRGGBB
COLORS = {
    1: 0xFFFFFFFF,       # 白
    2: 0xFFFF0000,       # 红
    3: 0xFF00FF00,       # 绿
    4: 0xFF0000FF,       # 蓝
    5: 0xFFFFFF00,       # 黄
    6: 0xFFFF00FF,       # 品红
}

BODY = (
    "\t/* DALI STEPMARK %(step)d */\n"
    "\tmovz\tx9, #%(a0)d\n"
    "\tmovk\tx9, #%(a1)d, lsl #16\n"
    "\tmovk\tx9, #%(a2)d, lsl #32\n"
    "\tmovz\tw11, #%(clo)d\n"
    "\tmovk\tw11, #%(chi)d, lsl #16\n"
    "\tmov\tx12, #%(n)d\n"
    "1:\tmov\tx13, #%(n)d\n"
    "2:\tstr\tw11, [x9], #4\n"
    "\tsubs\tx13, x13, #1\n"
    "\tb.ne\t2b\n"
    "%(rowadv_asm)s"
    "\tsubs\tx12, x12, #1\n"
    "\tb.ne\t1b\n"
)


def row_adv_asm():
    """add imm12 max 4095 → 拆成多段"""
    out, left = [], ROW_ADV
    while left > 0:
        n = min(left, 4095)
        out.append('\tadd\tx9, x9, #%d\n' % n)
        left -= n
    return ''.join(out)


def asm(step):
    x = 8 + step * 72
    addr = FB + 8 * STRIDE + x * 4
    c = COLORS[step]
    return BODY % {
        'step': step,
        'a0': addr & 0xFFFF,
        'a1': (addr >> 16) & 0xFFFF,
        'a2': (addr >> 32) & 0xFFFF,
        'clo': c & 0xFFFF,
        'chi': (c >> 16) & 0xFFFF,
        'n': SIZE,
        'rowadv_asm': row_adv_asm(),
    }


def patch(path, anchors):
    s = open(path).read()
    if 'DALI STEPMARK' in s:
        print('%s already patched' % path)
        return
    for pat, step in anchors:
        m = re.search(pat, s, re.M)
        if not m:
            sys.exit('anchor not found in %s: %s' % (path, pat))
        s = s[: m.end()] + asm(step) + s[m.end():]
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
